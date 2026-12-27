#!/usr/bin/env python3
"""Verify and retain public scanner package and Git build-signature evidence."""

import base64
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import tempfile
import urllib.request


NAMES = ("cli", "core", "app", "infra")
SOURCE = "https://github.com/AmadeusITGroup/ai-primitives-hub"
WORKFLOW = ".github/workflows/packages-release.yml"
GITHUB_KEY = "968479A1AFF927E37D1A566BB5690EEEBB952194"
PROVENANCE_TYPE = "https://slsa.dev/provenance/v1"
WORKFLOW_IDENTITY = f"{SOURCE}/{WORKFLOW}@refs/heads/main"
OIDC_ISSUER = "https://token.actions.githubusercontent.com"


def command(args, cwd, env=None, timeout=180):
    return subprocess.run(
        args, cwd=cwd, env=env, text=True, capture_output=True, timeout=timeout, check=True
    ).stdout


def fetch(url, limit):
    with urllib.request.urlopen(url, timeout=30) as response:
        content = response.read(limit + 1)
    if len(content) > limit:
        raise ValueError("public evidence exceeds size limit")
    return content


def check_package(root, package, entry):
    version = entry["version"]
    if not re.fullmatch(r"[0-9A-Za-z.+-]+", version):
        raise ValueError("invalid scanner package version")
    name = f"@ai-primitives-hub/{package}"
    url = f"https://registry.npmjs.org/{name}/-/{package}-{version}.tgz"
    if entry["resolved"] != url or not entry["integrity"].startswith("sha512-"):
        raise ValueError("scanner package must use an exact public npm tarball and SHA-512")
    expected = base64.b64decode(entry["integrity"][len("sha512-"):], validate=True)
    content = fetch(url, 100 * 1024 * 1024)
    if hashlib.sha512(content).digest() != expected:
        raise ValueError("scanner tarball differs from lockfile integrity")
    package_root = root / "node_modules" / "@ai-primitives-hub" / package
    actual = set()
    for path in package_root.rglob("*"):
        relative = path.relative_to(package_root)
        if "node_modules" in relative.parts:
            continue
        if path.is_symlink():
            raise ValueError("symlink in installed scanner package")
        if path.is_file():
            actual.add(relative.as_posix())
    expected_files = set()
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as archive:
        members = archive.getmembers()
        if len(members) > 20000 or sum(item.size for item in members) > 100 * 1024 * 1024:
            raise ValueError("scanner package exceeds file limits")
        for item in members:
            path = PurePosixPath(item.name)
            if not item.isfile() or not item.name.startswith("package/") or ".." in path.parts:
                raise ValueError("unsupported scanner tarball entry")
            relative = item.name[len("package/"):]
            if not relative or relative in expected_files:
                raise ValueError("duplicate or empty scanner package entry")
            expected_files.add(relative)
            installed = package_root / relative
            if not installed.is_file() or installed.is_symlink():
                raise ValueError("scanner package file missing or symlinked")
            if installed.read_bytes() != archive.extractfile(item).read():
                raise ValueError("installed scanner package differs from signed tarball")
    if actual != expected_files:
        raise ValueError("installed scanner package has extra or missing files")
    return {"name": name, "version": version, "integrity": entry["integrity"]}


def verify_git(commit, directory):
    home = directory / "gnupg"
    home.mkdir(mode=0o700)
    env = {
        **os.environ, "GNUPGHOME": str(home), "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0",
    }
    key = fetch("https://github.com/web-flow.gpg", 1024 * 1024)
    key_file = directory / "github-web-flow.gpg"
    key_file.write_bytes(key)
    command(["gpg", "--batch", "--import", str(key_file)], directory, env)
    repository = directory / "source.git"
    command(["git", "init", "--bare", "--quiet", str(repository)], directory)
    command(["git", "-c", "credential.helper=", "--git-dir", str(repository), "fetch", "--quiet", "--no-tags",
             "--filter=blob:none", "--depth=1", SOURCE + ".git", commit], directory)
    verified = subprocess.run(
        ["git", "--git-dir", str(repository), "verify-commit", "--raw", commit],
        cwd=directory, env=env, capture_output=True, text=True, timeout=180, check=True,
    )
    if not any(line.startswith(f"[GNUPG:] VALIDSIG {GITHUB_KEY} ") for line in verified.stderr.splitlines()):
        raise ValueError("Git commit is not signed by the pinned GitHub signing key")
    raw = subprocess.run(
        ["git", "--git-dir", str(repository), "cat-file", "commit", commit],
        cwd=directory, capture_output=True, timeout=30, check=True,
    ).stdout
    signature = []
    reading = False
    for line in raw.splitlines(keepends=True):
        if line.startswith(b"gpgsig "):
            signature.append(line[len(b"gpgsig "):])
            reading = True
        elif reading and line.startswith(b" "):
            signature.append(line[1:])
        elif reading:
            break
    signed = b"".join(signature)
    if not signed.startswith(b"-----BEGIN PGP SIGNATURE-----"):
        raise ValueError("Git signature missing")
    return {
        "commit": commit,
        "url": f"{SOURCE}/commit/{commit}",
        "signature": signed.decode("ascii"),
        "signatureSha256": hashlib.sha256(signed).hexdigest(),
        "signingKeyFingerprint": GITHUB_KEY,
        "verification": "git verify-commit with pinned GitHub web-flow key",
    }


def collect(root, lockfile, executable=None):
    stage = "lockfile"
    try:
        lock = json.loads(lockfile.read_text(encoding="utf-8"))
        stage = "scanner executable"
        cli_root = root / "node_modules/@ai-primitives-hub/cli"
        manifest = json.loads((cli_root / "package.json").read_text(encoding="utf-8"))
        declared = manifest["bin"]
        if isinstance(declared, dict):
            declared = declared["ai-primitives-hub"]
        entrypoint = (cli_root / declared).resolve(strict=True)
        if not entrypoint.is_relative_to(cli_root.resolve(strict=True)):
            raise ValueError("scanner executable escapes its package")
        invoked = (executable or root / "node_modules/.bin/ai-primitives-hub").resolve(strict=True)
        if invoked != entrypoint:
            raise ValueError("invoked scanner differs from the package entry point")
        with tempfile.TemporaryDirectory(prefix="aph-scanner-provenance-") as name:
            temporary = Path(name)
            npm_env = {
                key: value for key, value in os.environ.items()
                if not key.lower().startswith("npm_config_") and key not in ("NPM_TOKEN", "NODE_AUTH_TOKEN")
            }
            npm_env.update({
                "NPM_CONFIG_USERCONFIG": str(temporary / "user.npmrc"),
                "NPM_CONFIG_GLOBALCONFIG": str(temporary / "global.npmrc"),
                "NPM_CONFIG_REGISTRY": "https://registry.npmjs.org/",
            })
            dependencies = {}
            packages = {"": {"name": "aph-scanner-evidence", "version": "1.0.0", "dependencies": dependencies}}
            checked = {}
            stage = "installed package bytes"
            for package in NAMES:
                name = f"@ai-primitives-hub/{package}"
                key = f"node_modules/{name}"
                entry = lock["packages"][key]
                checked[name] = check_package(root, package, entry)
                dependencies[name] = entry["version"]
                packages[key] = {field: entry[field] for field in ("version", "resolved", "integrity")}
                package_dir = temporary / key
                package_dir.mkdir(parents=True)
                (package_dir / "package.json").write_text(json.dumps({
                    "name": name, "version": entry["version"]
                }), encoding="utf-8")
            (temporary / "package.json").write_text(json.dumps({
                "name": "aph-scanner-evidence", "version": "1.0.0", "dependencies": dependencies
            }), encoding="utf-8")
            (temporary / "package-lock.json").write_text(json.dumps({
                "name": "aph-scanner-evidence", "version": "1.0.0", "lockfileVersion": 3, "packages": packages
            }), encoding="utf-8")
            stage = "npm registry and provenance signatures"
            npm_version = command(["npm", "--version"], temporary, npm_env).strip()
            npm_root = Path(command(["npm", "root", "-g"], temporary, npm_env).strip())
            sigstore = npm_root / "npm/node_modules/sigstore"
            if not sigstore.is_dir():
                raise ValueError("npm-bundled Sigstore verifier is unavailable")
            audit = json.loads(command(["npm", "audit", "signatures", "--json", "--include-attestations"], temporary, npm_env))
            if audit.get("invalid") or audit.get("missing"):
                raise ValueError("npm reported missing or invalid signatures")
            found = {item["name"]: item for item in audit["verified"] if item.get("name") in checked}
            if set(found) != set(checked):
                raise ValueError("missing scanner package provenance")
            commits = set()
            for name, item in found.items():
                if item["version"] != checked[name]["version"]:
                    raise ValueError("verified scanner package version differs from lockfile")
                candidates = [x["bundle"] for x in item["attestationBundles"] if x.get("predicateType") == PROVENANCE_TYPE]
                if len(candidates) != 1:
                    raise ValueError("expected exactly one build provenance bundle")
                bundle = candidates[0]
                verifier = (
                    "const fs=require('fs');const s=require(process.argv[1]);"
                    "s.verify(JSON.parse(fs.readFileSync(0,'utf8')),"
                    "{certificateIdentityURI:process.argv[2],certificateIssuer:process.argv[3]})"
                    ".catch(()=>process.exit(1));"
                )
                subprocess.run(
                    ["node", "-e", verifier, str(sigstore), WORKFLOW_IDENTITY, OIDC_ISSUER],
                    input=json.dumps(bundle), cwd=temporary, text=True, capture_output=True,
                    timeout=180, check=True,
                )
                statement = json.loads(base64.b64decode(bundle["dsseEnvelope"]["payload"], validate=True))
                if statement["predicateType"] != PROVENANCE_TYPE:
                    raise ValueError("unexpected build provenance predicate")
                expected_hash = base64.b64decode(checked[name]["integrity"][7:], validate=True).hex()
                subject = statement["subject"]
                expected_purl = f"pkg:npm/%40ai-primitives-hub/{name.split('/')[-1]}@{checked[name]['version']}"
                if len(subject) != 1 or subject[0]["name"] != expected_purl or subject[0]["digest"].get("sha512") != expected_hash:
                    raise ValueError("build provenance subject differs from scanner tarball")
                definition = statement["predicate"]["buildDefinition"]
                workflow = definition["externalParameters"]["workflow"]
                if (workflow["repository"] != SOURCE or workflow["path"] != WORKFLOW
                        or workflow["ref"] != "refs/heads/main"):
                    raise ValueError("unapproved scanner build workflow")
                if statement["predicate"]["runDetails"]["builder"]["id"] != "https://github.com/actions/runner/github-hosted":
                    raise ValueError("scanner build did not use expected hosted runner")
                dependency = definition["resolvedDependencies"][0]
                if dependency["uri"] != f"git+{SOURCE}@refs/heads/main":
                    raise ValueError("unexpected source dependency")
                commit = dependency["digest"]["gitCommit"]
                if not re.fullmatch(r"[0-9a-f]{40}", commit):
                    raise ValueError("invalid scanner source commit")
                certificate = base64.b64decode(bundle["verificationMaterial"]["certificate"]["rawBytes"], validate=True)
                certificate_text = subprocess.run(
                    ["openssl", "x509", "-inform", "DER", "-noout", "-text"],
                    input=certificate, cwd=temporary, capture_output=True, timeout=30, check=True,
                ).stdout.decode("utf-8")
                extension = re.search(
                    r"(?m)^\s*1\.3\.6\.1\.4\.1\.57264\.1\.3:\s*\n\s*([0-9a-f]{40})\s*$",
                    certificate_text,
                )
                if not extension or extension.group(1) != commit:
                    raise ValueError("certificate source digest differs from provenance")
                commits.add(commit)
                checked[name]["buildProvenance"] = bundle
            if len(commits) != 1:
                raise ValueError("scanner packages have different source commits")
            stage = "Git commit signature"
            git = verify_git(commits.pop(), temporary)
            return {
                "status": "verified",
                "npmVersion": npm_version,
                "npmVerification": "npm audit signatures --json --include-attestations",
                "buildIdentity": WORKFLOW_IDENTITY,
                "oidcIssuer": OIDC_ISSUER,
                "executable": {
                    "packagePath": entrypoint.relative_to(cli_root.resolve()).as_posix(),
                    "sha256": hashlib.sha256(entrypoint.read_bytes()).hexdigest(),
                },
                "packages": list(checked.values()),
                "git": git,
                "limitations": "Four APH package trees checked; other transitive dependencies are not covered by this evidence.",
            }
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError,
            subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        print(f"::warning::Scanner build evidence unavailable at {stage}: {type(error).__name__}.")
        return {"status": "unverified", "stage": stage, "errorType": type(error).__name__}
