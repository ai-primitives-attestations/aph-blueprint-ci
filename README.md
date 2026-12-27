# AI Primitives Hub Blueprint CI

This repository contains an experimental reusable GitHub Actions pipeline for
AI Primitives Hub collections. It is not yet a production CI replacement.

The default is validation and preview only. Attestation and publishing are
explicit opt-in inputs. Public GitHub attestations can create permanent public
transparency records; their subject and workflow metadata are public.

The workflow requires Node.js 24 and a lockfile-pinned
`@ai-primitives-hub/cli` (qualified here at 0.2.3). It invokes the installed CLI
directly, so collection-specific npm scripts cannot override discovery.

## Workflow

The reusable workflow runs these stages:

1. Checkout the collection and exact blueprint ref.
2. Install pinned collection tooling.
3. Discover all conventional collection manifests and validate their schemas,
   item paths and primitive files.
4. Build a versioned bundle and deployment manifest.
5. Record exact SHA-256 inventory metadata.
6. Generate a packaged-file SPDX 2.3 SBOM and a separate npm toolchain SBOM.
7. Optionally attest the ZIP, deployment manifest and both SBOM documents;
   also attest the packaged-file SBOM as the ZIP's composition.
8. Download the artifacts and, when enabled, verify the attestations against
   the expected repository, source commit/ref and pinned reusable workflow.
9. Require the signed SBOM predicate to equal the released SBOM, verify its
   file list and checksums against the ZIP, and recheck the digest inventory.
10. On an explicit `workflow_dispatch` from `main`, stage a draft with all assets
    and publish only when attestation and the gate succeed. A separate job
    downloads the release and repeats verification.

Selection defaults to all `collections/**/*.collection.yml` manifests.
`collections-folder` overrides that convention; `collection-file` remains an
optional single selector. Each discovered collection has an isolated worker
and, for multiple collections, suffixed artifacts. Submodules are initialized
at committed gitlinks before validation/build. See the
[discovery playbook](docs/collection-discovery-playbook.md) for overrides,
licensing responsibilities, test reproduction and signer-identity changes.

## Optional informational security scan

Set `security-scan: true` on the reusable workflow to scan each built ZIP with
the caller's lockfile-pinned CLI. The scanner considers supported files
throughout that collection's ZIP, including nested skills/plugins and bundled
documentation, not other collections or the whole source repository. It
does not execute scripts, inspect binary behavior, or prove content safety.
Repository ignore files are disabled (`--ignore-trust none`).

Findings, including HIGH and CRITICAL, do not block publication. If the scanner
fails or reports incomplete coverage, the release still carries an explicit
failed/incomplete status; a placeholder is clearly labeled when a native
report is unavailable. This is not a clean scan. Storage failures or invalid,
tampered or unverifiable evidence still fail the existing integrity gate.
The [scan playbook](docs/security-scan-playbook.md) documents exact scope,
metadata, release assets, client verification and limitations.

The scan also records verified npm build provenance and the source Git
signature for the installed APH scanner packages when available. It compares
their installed bytes with locked tarballs and checks the expected build
identity and pinned GitHub signing key. An unavailable or unverified scanner
build is explicitly reported and remains nonblocking; this does not verify
every transitive dependency or make the scanner independently trusted.

With `immutable-release: true`, repository release immutability must already be
enabled by an administrator. The publisher verifies the resulting release is
immutable and verifies GitHub's native attestation after publication. The client
verifies all six base release assets (eleven with scanning enabled) and rejects
a modified ZIP using both the workflow provenance and the native release
attestation. Immutability affects
future releases, not existing mutable releases.
The workflow token cannot read the administration-only immutability settings
endpoint (the hosted probe returned HTTP 403). It therefore does not preflight
that setting. Misconfiguration is detected after publication and fails the
workflow, but cannot undo a release already published. Configure and verify
the setting administratively before dispatch; no administration credential is
passed to the workflow.
Native attestations can appear asynchronously after publication. The first
immutable test release was successfully published, but its immediate native
verification reported no attestation; a later check verified it. The helper
[`scripts/verify-release.sh`](scripts/verify-release.sh) waits up to 12 attempts
only for recognized missing-attestation responses. Signature, identity and
other errors fail immediately; continued absence fails after the bounded wait.

Publishing requires `attest: true`. Pull requests do not create attestations or
releases. The caller must grant `contents: write`, `attestations: write` and
`id-token: write` for the reusable workflow; individual jobs use narrower
permissions. Release notes and the client job summary provide verification
instructions.

## Practical FOSDEM 2026 lessons

These are selected applications of the talks, not claims that a conference
presentation proves the security of this workflow.

| Lesson | Decision for this prototype | Value and limits |
| --- | --- | --- |
| [SBOM lifecycle](https://archive.fosdem.org/2026/schedule/event/DVPCJC-the_day_in_a_life_of_a_sbom/) | Separate `bundle.spdx.json` from `toolchain.spdx.json`. | The former inventories ZIP files; the latter comes from `npm sbom --package-lock-only` and describes build dependencies. Neither observes runtime dependencies, installed state or dynamically fetched tools. |
| [Policy-as-code](https://archive.fosdem.org/2026/schedule/event/UGRZNA-conforma-supply-chain-policy-as-code/) | Enforce exact SBOM-to-ZIP equality and signed predicate equality in the existing gate. | Missing files, extra files and changed checksums fail. No Conforma deployment is needed for this small fixed policy. Consumer policy still needs independent administration. |
| [PURLs](https://archive.fosdem.org/2026/schedule/event/DRGX73-purl/) | Keep npm-generated package identifiers; do not invent an APH PURL type. | Build dependencies can be correlated with ecosystem tools. A path and content digest are sufficient for an authored primitive file here. |
| [SPDX 3.1 graph](https://archive.fosdem.org/2026/schedule/event/9Q9EEL-what_is_new_in_spdx_3_1_which_is_now_a_living_knowledge_graph/) | Use SPDX 2.3 for this test; defer graph modelling. | It works with npm and GitHub's SBOM attestation. A talk abstract is not proof of released schema/tool interoperability. No model or dataset dependency is inferred from Markdown. |
| [OSS Rebuild observability](https://archive.fosdem.org/2026/schedule/event/EP8AMW-oss-rebuild-observability/) | Defer eBPF, network interception and independent rebuild infrastructure. | The current same-build signature does not prove an independently reproduced build. Add instrumentation only for a concrete unexpected-network or reproducibility case. |
| Attestation usability | Put verification commands and scope limitations in release notes and job summaries. | Users can distinguish producer provenance, composition and GitHub's release membership guarantee without a new UI. |

The packaged-file SBOM generator deliberately makes no license conclusions,
using `NOASSERTION`; it is not a license scanner or vulnerability scanner.
SPDX's package verification code uses SHA-1 as required by that format; SHA-256
checksums and signed attestations provide the integrity checks here. Local
qualification validates generated documents against the official SPDX 2.3
JSON schema; CI enforces exact content correspondence, not a full SPDX
semantic/licensing audit.

GitHub's [immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases)
automatically get a release attestation covering the release tag, commit and
attached assets. This is distinct from Actions provenance and does not
automatically create an SBOM. Titles and release notes remain editable.
The pinned `actions/attest` action emits the versioned predicate type
`https://spdx.dev/Document/v2.3`. Requiring the unversioned URI failed the first
hosted test at the gate and skipped publication; the verifier must use the
actual versioned type.
GitHub's repository SBOM export describes the dependency graph, not arbitrary
ZIP contents. The old export endpoint is retired; both it and the documented
asynchronous generation endpoint returned HTTP 404 in the example repository
during this study. We therefore generate the two documents locally rather than
claiming a working automatic GitHub SBOM export.

Keep VEX, a graph database, multiple additional signing providers and richer
evaluation attestations out of this workflow until there is a concrete
consumer requirement. The existing npm audit reports eight moderate findings;
an SBOM exposes composition but does not remediate or waive them.

## Observed qualification results

The [earlier single-collection hosted run](https://github.com/ai-primitives-attestations/aph-example-all-primitives/actions/runs/51994035116)
passed validation, build, signing, server gate, publication, client verification
and plugin packaging checks with blueprint `v0.2.4`. Its
[synthetic release](https://github.com/ai-primitives-attestations/aph-example-all-primitives/releases/tag/all-primitives-v1.0.3)
is immutable and has a verified native GitHub release attestation.

- The bundle SBOM describes 26 packaged files; the npm toolchain document lists
  135 packages and no file inventory. Both downloaded documents passed the
  official SPDX 2.3 JSON schema in a separate local check.
- The server and client verified four provenance subjects and the ZIP's
  versioned SPDX attestation. They required its signed predicate to equal the
  released SBOM and checked the SBOM against the ZIP.
- The client verified all six assets against GitHub's native release
  attestation. A local modified ZIP with the original asset filename was
  rejected because its SHA-256 was absent from that attestation.
- The old `all-primitives-v1.0.0` release remained mutable. The intermediate
  `1.0.1` and `1.0.2` immutable test releases remain available; they were not
  overwritten or deleted.

Failed attempts are part of the evidence: the unversioned SPDX predicate
failed the gate before publication; the administration-only settings probe
failed before creating a release; immediate native-attestation checks failed
after successful publication; an initial helper wiring error also left the
publisher using an immediate check. A mock of the actual publisher shell then
verified the corrected bounded wait, followed by the successful hosted run.
No failed run should be described as successful merely because it published
an asset.

Local tests cover altered/missing SBOM file records, altered ZIP contents,
unsafe paths and symlinks, transient native-attestation availability, immediate
failure for other errors, and exhaustion of the bounded wait. These are
prototype checks, not evidence of independent administration, complete content
safety or regulatory compliance.

### Convention discovery and pinned-wrapper qualification

An earlier [two-collection signed run](https://github.com/ai-primitives-attestations/aph-example-all-primitives/actions/runs/52101516852)
passed with [blueprint v0.3.0](https://github.com/ai-primitives-attestations/aph-blueprint-ci/releases/tag/v0.3.0).
The caller supplied neither a manifest nor a folder override. Discovery found
both collections, and the nested workers built, attested, gated, published and
freshly verified each independently.

- [all-primitives-v1.0.4](https://github.com/ai-primitives-attestations/aph-example-all-primitives/releases/tag/all-primitives-v1.0.4):
  26 packaged files and a verified substantive plugin.
- [vendored-fixture-v1.0.4](https://github.com/ai-primitives-attestations/aph-example-all-primitives/releases/tag/vendored-fixture-v1.0.4):
  seven packaged files, with exact authored skill/checklist/MIT-license bytes
  from a pinned cross-repository submodule and no unselected upstream files.

Each release has six immutable assets and four verified provenance subjects.
Hosted and separate local fresh-download clients checked native release
membership, signed SBOM equality and ZIP composition; modified ZIPs were
rejected. The [discovery playbook](docs/collection-discovery-playbook.md#public-end-to-end-qualification)
records exact pins, hosted test/preview evidence, signer changes and limits.
The two real example wrappers remain unchanged and are not approved for
redistribution by this synthetic test. No TUF authority was enabled or modified.

The later [v0.4.1 signed run](https://github.com/ai-primitives-attestations/aph-example-all-primitives/actions/runs/52170822775)
also passed with informational scans and verified scanner-build evidence for
both collections. The [scan playbook](docs/security-scan-playbook.md) records
the preceding failed run, the follow-up verification and the limits of the
current GitHub-hosted runner policy.

## Standalone TUF approval-policy qualification

The [TUF playbook](docs/tuf-approval-playbook.md) qualifies authenticated
approval and withdrawal using two existing immutable collection releases.
It leaves the reusable collection workflow and updater unchanged. A separate
read-only workflow verifies existing release evidence and exercises synthetic
TUF metadata over loopback HTTP with separate server/client caches.

The experiment treats fresh/lost-cache stale-policy acceptance, cached approval
without refresh and stale recovery floors as known gaps, not security successes.
Synthetic root provisioning and recovery records do not demonstrate independent
administration. Its JSON report and job summary distinguish these gaps from
enforced rejection cases. No new public Sigstore record or release is created.
Local qualification produced 42 expected outcomes across two consumer caches:
eight accepts, 26 enforced rejections and eight known acceptance gaps. Both
existing releases passed native asset membership, provenance and signed
composition checks before the policy scenarios ran.
The [hosted qualification](https://github.com/ai-primitives-attestations/aph-blueprint-ci/actions/runs/52002287068)
reproduced those counts and retained the report, public root and signed metadata.
These results support TUF as an update-policy candidate, not a claim that
independent bootstrap, immediate revocation or recovery governance is solved.

## Checking for blueprint updates

The scaffold script [`scripts/check-blueprint.mjs`](scripts/check-blueprint.mjs)
uses the authenticated GitHub CLI to compare a collection workflow's two
blueprint SHA pins with the latest non-prerelease blueprint release:

```sh
node scripts/check-blueprint.mjs
node scripts/check-blueprint.mjs --update
```

By default the script checks `.github/workflows/collection-ci.yml`; pass
`--workflow PATH` for a different file. Check mode reports a difference without
changing files. `--update` changes only the two matching pins locally, does not
commit or push, and fails if the pins disagree or cannot be identified.
Review the release and resulting diff before committing. The current example
copies this script into its own repository; the script itself is not updated
by `--update`.

The release tag and repository are trusted inputs, not an independently
authenticated update authority. A newer release may not be compatible with
every caller; a differing SHA alone does not establish version ordering.

### Opt-in synthetic TUF selection

The [updater playbook](docs/tuf-updater-playbook.md) defines explicit authority,
bootstrap, cache and recovery responsibilities and documents the optional
TUF-backed selection path:

```sh
node scripts/check-blueprint.mjs \
  --tuf-url "$TUF_URL" --tuf-root "$TUF_ROOT" \
  --tuf-root-sha256 "$TUF_ROOT_SHA256" --tuf-min-policy-version "$TUF_POLICY_FLOOR" \
  --tuf-cache out/tuf-cache --tuf-python out/tuf-venv/bin/python
```

Install the optional Python dependencies from `requirements-tuf.txt` first.
Add `--update` for a local two-pin update. TUF mode refreshes mandatory signed
policy, checks its scope/floor/expiry and verifies the exact approved GitHub tag
against its signed commit. Failed policy or release verification never falls
back to latest and never writes the workflow. Check-only preserves the existing
warning-only behavior for differing pins; it is not an execution gate.

The existing mode remains unchanged unless all explicit TUF inputs are supplied.
The example collection carries the same scripts, but its CI remains on the
qualified blueprint pin. Synthetic same-host provisioning does not establish
independent administration; a stale recovery floor can still permit downgrade.
The [hosted integration qualification](https://github.com/ai-primitives-attestations/aph-blueprint-ci/actions/runs/52014794482)
passed 14 tests for each updater copy, four Node tests and the original
42-outcome policy qualification. Both copies updated a disposable full caller
using the actual approved public release. The downgrade gap was reproduced,
not fixed. [Normal collection CI](https://github.com/ai-primitives-attestations/aph-example-all-primitives/actions/runs/52014374205)
also passed without creating attestations or a release.

## Trust boundaries

- Collection repositories own source review and merge policy.
- The blueprint owner owns workflow and verifier review.
- GitHub Actions owns runner identity and attestation identity.
- The digest inventory is produced by the same build. The attestation verifies
  artifact bytes and signer identity; it does not independently
  authenticate the inventory.
- The signing job attests artifacts downloaded from a separate build job. It
  does not independently prove how those bytes were built or establish a SLSA
  level.
- The client job runs on GitHub Actions under the same administration as the
  server gate. Its expected identities come from workflow inputs; independent
  clients must obtain trusted pins separately.
- Content safety, freshness, rollback prevention and revocation are not
  established. Native immutable releases add tag/asset protection, not a
  minimum acceptable version or immutable release notes.
- Releasing public evidence can create immutable public transparency entries;
  attestation is opt-in.

No private key, secret, personal identity or personal data is required.
