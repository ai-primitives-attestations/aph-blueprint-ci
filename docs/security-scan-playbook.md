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

Before scanning, the workflow attempts to verify the invoked executable
against the CLI package's declared entry point, then verifies the installed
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

The initial v0.4.0 qualification below verified package trees but did not yet
bind the invoked executable path to the CLI entry point. That additional check
is present in the subsequent implementation and is not retroactive.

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

## Runner trust and self-hosted adoption

This prototype uses GitHub-hosted runners and requires
`--deny-self-hosted-runners` in its server gate, client verification, release
instructions and synthetic TUF verifier. The flag rejects attestations signed
on self-hosted runners; it is a policy choice, not a prerequisite for creating
an attestation. A GitHub Actions job on a self-hosted runner can generate
attestations when the required GitHub, OIDC and service access is available.
See the [GitHub CLI reference](https://cli.github.com/manual/gh_attestation_verify)
and [GitHub's attestation guide](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations).

The flag concerns the attestation's signing job. Here the build and scan run
in a different job, so passing the flag does **not** by itself prove that the
build or scanner ran on a GitHub-hosted or otherwise trustworthy runner.
Likewise, a signed claim does not prove the runner image, isolation or absence
of compromise. The separate GitHub-hosted check on the *upstream scanner
package build* is a different policy from the collection's runner policy.

Internal adoption on self-hosted runners needs a deliberate, tested policy,
not simply deletion of this flag: retain independently trusted signer,
source and digest pins; restrict runner groups and workflow access; use
isolated, ephemeral runners and controlled, maintained images; and establish
independently verifiable runner/build evidence where required. Runner labels
or a predicate asserted by the same job are not independent proof. Test the
complete build, signing, server and client flow on the actual infrastructure,
including rejection cases, before claiming any particular assurance or SLSA
level. This prototype has not done that, and its runner selection is not yet
configurable.

On GitHub.com, public-repository attestations use the public Sigstore
transparency log; private-repository attestations use GitHub's Sigstore
instance without that public log. Runner ownership does not change this
distinction. See [GitHub's attestation overview](https://docs.github.com/en/actions/concepts/security/artifact-attestations).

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

### v0.4.0 qualification and observed failure

The [hosted tests](https://github.com/ai-primitives-attestations/aph-blueprint-ci/actions/runs/52159102517)
and [two-collection preview](https://github.com/ai-primitives-attestations/aph-example-all-primitives/actions/runs/52159126265)
passed. Both preview scans completed and reported verified scanner-build
evidence. The scanner was CLI 0.2.3 / security scanner 1.1.2; its four signed
APH packages identified source commit `85227640207c48494b980f98bab5b138b7c4a1f0`.

The [signed run](https://github.com/ai-primitives-attestations/aph-example-all-primitives/actions/runs/52165298732)
**failed overall** after both server gates and both immutable releases had
passed creation. The vendored release's hosted client passed, but the
all-primitives publisher received `no attestations found for release ...`
before the native release attestation appeared. The existing bounded retry
only recognized the older `no attestations for tag ...` wording, so its client
and the downstream plugin/vendored checks were skipped.

Both [all-primitives-v1.0.5](https://github.com/ai-primitives-attestations/aph-example-all-primitives/releases/tag/all-primitives-v1.0.5)
and [vendored-fixture-v1.0.5](https://github.com/ai-primitives-attestations/aph-example-all-primitives/releases/tag/vendored-fixture-v1.0.5)
have eleven immutable assets. Separate local fresh-download clients later
verified all native memberships, four provenance subjects, both signed
predicates, report/build-evidence bindings and ZIP composition. An altered
report failed both digest binding and native membership; altered scan
predicate and build evidence were rejected. These later successes do not
change the failed outcome of the original hosted run.

The retry helper now also recognizes the exact new message for the expected
tag/repository; unrelated errors still fail immediately and the wait remains
bounded.

### v0.4.1 hosted qualification

The [blueprint tests](https://github.com/ai-primitives-attestations/aph-blueprint-ci/actions/runs/52166198792)
and [two-collection preview](https://github.com/ai-primitives-attestations/aph-example-all-primitives/actions/runs/52170613431)
passed. Both preview scans were complete, with verified scanner build evidence
and executable-entry-point bindings.

The [signed run](https://github.com/ai-primitives-attestations/aph-example-all-primitives/actions/runs/52170822775)
passed both build, attestation, server gate, immutable publication and
fresh-download client paths, plus plugin and vendored-resource checks. Both
[all-primitives-v1.0.6](https://github.com/ai-primitives-attestations/aph-example-all-primitives/releases/tag/all-primitives-v1.0.6)
and [vendored-fixture-v1.0.6](https://github.com/ai-primitives-attestations/aph-example-all-primitives/releases/tag/vendored-fixture-v1.0.6)
have eleven assets and report complete scans and verified scanner builds.
Separate local fresh-download verification checked each native asset, four
provenance subjects, signed SBOM and scan predicates, ZIP inventory, scan
digests and the executable binding. This qualifies the hosted path only; no
self-hosted execution or SLSA level was verified.
