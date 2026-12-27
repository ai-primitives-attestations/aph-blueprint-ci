# Informational collection security scans

## Enabling

Pass `security-scan: true` to the public reusable workflow. It defaults to
false, preserving existing callers and six-asset releases. Each selected
collection is scanned separately after its governed ZIP is built. The existing
SBOM ZIP safety checks reject traversal, symlinks, duplicate entries and
oversized archives before the same checked ZIP content is extracted to a
temporary directory. The scanner does not execute bundled content.

The CLI invocation is recorded in `security-scan-predicate.json`. It uses
`security scan`, `--ci`, `--ignore-trust none`, `--include-doc-files`,
`--allow-empty`, `--quiet`, and explicit JSON/Markdown report paths. It scans
supported files in the ZIP, including bundled documentation; it does not scan
source files excluded from that ZIP. Empty or unsupported-only content can
produce a complete scan of zero files; inspect the native report's coverage.

The scanner is static: scripts, binaries, runtime downloads, MCP behavior,
model output, external services and dependencies are not proven safe by it.
Reports can contain paths and excerpts from published content. Secret
redaction is not a substitute for reviewing material before public release.

## Findings and failure semantics

- A complete scan with HIGH/CRITICAL findings is still released. CLI exit 1 is
  accepted only with a complete report whose policy says it failed.
- A scanner crash, timeout, invalid/missing output or incomplete scan does not
  block the release. The predicate records `failed` or `incomplete`, the exit
  code when available, and a reason. Missing reports are explicitly marked
  placeholders, not scanner results. Never interpret these as clean scans.
- The pre-existing build, artifact integrity and attestation gates still apply.
  Failure to store or verify evidence is not silently treated as success.

## Evidence and verification

With scanning enabled, the evidence artifact and each release gain:

1. `security-scan.json` — the native JSON scanner report, or a labeled failure
   placeholder if none was available.
2. `security-scan.md` — the native readable report, or a labeled placeholder.
3. `security-scan-predicate.json` — status, command, CLI/Node/scanner versions,
   lockfile digest, timestamps, ZIP digest and both report digests.
4. `scanner-build-evidence.json` — npm-verified signed build provenance for
   the four APH scanner packages, their lockfile integrity, and the detached
   Git commit signature and verification result.
5. `security-scan.sigstore.json` — an in-toto attestation whose subject is the
   ZIP and whose custom predicate is exactly the predicate file.

The normal provenance and SPDX attestations remain separate. The gate and
fresh-download client verify the custom attestation's signer/source pins,
compare its signed predicate to the released predicate, and recompute the ZIP,
report and scanner-build-evidence digests. Native immutable-release verification
also covers all eleven assets. Release notes contain commands for independent
clients. Verifying these digests does not itself re-run the upstream signature
checks; independently validate the embedded evidence when needed.

## Scanner build and Git signatures

Before scanning, the workflow attempts to verify the installed
`@ai-primitives-hub/{cli,core,app,infra}` package trees against their
SHA-512-locked public npm tarballs. In an isolated temporary npm project
containing only those four package identities, `npm audit signatures --json
--include-attestations` verifies their npm registry and Sigstore signatures.
The signed SLSA build statements must match each package digest, the expected
APH repository and release workflow, GitHub-hosted runner and one shared
source commit. The npm-bundled Sigstore verifier separately checks the exact
workflow certificate identity and GitHub Actions OIDC issuer; the signed
certificate source-digest extension must match the statement.

The workflow fetches that public commit and uses `git verify-commit` with the
GitHub web-flow signing key, pinned to fingerprint
`968479A1AFF927E37D1A566BB5690EEEBB952194`. The public detached Git signature,
its digest and the signed npm provenance bundles are retained in the scanner
build evidence. The commit payload, which contains author identity fields, is
not copied into release assets. Consumers may fetch the public commit and
independently verify it with their own trusted key policy.

The evidence's `verified` status describes these specific checks, not all
dependencies, an independent rebuild, or a scanner safety certification.
The toolchain SBOM and lockfile digest describe additional dependencies; they
do not establish their provenance. The source commit and release workflow
share upstream administration. The pinned web-flow key is a trust decision,
not independent proof of author review. Other legitimate signing keys,
registries, package layouts or missing verification tools currently yield
`unverified`, not an invented success. Network or verification failures are
visible in the evidence and do not block release.

The scan runs in the build job; a separate workflow job signs the resulting
predicate. This is a signed claim by the same workflow administration, not
independent proof of scanner execution, content safety, or a SLSA level.
Independent consumers must obtain expected source/workflow pins and scanner
policy from trusted channels, and must review status, coverage and findings.

## Qualification

Run focused tests against the example's declared CLI:

```sh
APH_CLI=/path/to/example/node_modules/.bin/ai-primitives-hub \
  PYTHONDONTWRITEBYTECODE=1 \
  python3 -m unittest discover -s tests -p test_security_scan.py -v
```

Tests exercise a real nested skill with a HIGH finding, a complete scan whose
policy fails, missing/incomplete scanners and altered reports. Separate tests
compare installed package bytes to the signed tarball, verify the real
scanner provenance and Git signature, and reject a wrong workflow identity.
The hosted workflow runs the same tests. Hosted signed-release verification
must be qualified separately before treating it as demonstrated.
