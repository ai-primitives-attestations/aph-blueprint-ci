# Convention-driven collections and vendored primitives

The public entry point remains `.github/workflows/reusable-collection.yml`.
Callers no longer have to provide a manifest:

```yaml
jobs:
  blueprint:
    uses: ai-primitives-attestations/aph-blueprint-ci/.github/workflows/reusable-collection.yml@FULL_COMMIT_SHA
    with:
      blueprint-ref: FULL_COMMIT_SHA
      bundle-version: 1.0.4
```

Pin a reviewed release commit. The version remains an optional shared override;
it is independent of discovery. Attestation/publication remain explicit opt-ins,
and their caller permissions are unchanged.

## Selection

- Discover all `*.collection.yml` files recursively under `collections/`.
- Override only the folder with `collections-folder: path/to/manifests`.
- Retain `collection-file: path/to/one.collection.yml` for an intentional single
  selection; it takes precedence over folder discovery.
- Fail on zero manifests, duplicate collection IDs, unsafe/symlink paths or
  more than 256 matrix entries. No "pick the first" or silent dropping occurs.
- Use validated manifest IDs, not filenames, for collection identity. A wrapper
  named `wrapper.collection.yml` may validly declare `id: wrapped-id`.

Discovery invokes the caller's installed, lockfile-pinned CLI directly and
validates the exact selected set. It does not depend on a caller npm script
that may hardcode another collection or version. The qualified CLI version is
`@ai-primitives-hub/cli` 0.2.3 with Node.js 24.
CLI `warning` results remain successful when every selected collection is
valid; warnings are retained in the validation report and logs.

## Isolated flow

One discovery/validation job precedes a matrix of collection workers. Every
worker independently builds, signs, gates, publishes and verifies its release.
Matrix fail-fast is disabled; one worker cannot mix or replace another's
evidence. Publication still depends on its own successful gate.

For one selected collection, artifact names remain `blueprint-validation`,
`blueprint-evidence`, `blueprint-attestation` and `blueprint-gate`.
For multiple collections, validation is shared and the other names gain
`-<collection-id>`, for example `blueprint-evidence-all-primitives`.
Every collection release still has its own six assets and distinct
`<id>-v<version>` tag. Already-published tags are not overwritten.

The actual producer is now
`.github/workflows/reusable-collection-worker.yml`. New attestation verification
must use that signer-workflow identity and the reviewed blueprint commit.
The entry workflow calls the worker with a same-repository relative reference,
so both execute from the same pinned commit. The optional TUF updater still
approves the public entry workflow and its full commit, including the worker
in that tree. This does not make their administration independent.
Old releases retain their original signer identity and must still be verified
using their original policy; do not rewrite old experiment evidence.

## Thin wrappers and submodules

Keep the wrapper manifest in `collections/` and reference the vendored item:

```yaml
id: vendored-fixture
name: Synthetic Vendored Fixture
description: Authored synthetic content packaged through a pinned submodule.
items:
  - path: vendor/synthetic-source/fixtures/vendor-source/skills/synthetic/SKILL.md
    kind: skill
```

Discovery and build checkouts initialize submodules recursively at the
parent's committed gitlinks. They never use `git submodule update --remote`;
a `branch` setting does not supersede the pin. Missing/inaccessible commits
fail checkout/build. Discovery rejects an uninitialized or mismatched
submodule checkout and tracked source changes before validating, because the
governed builder reads committed HEAD rather than local modifications.

No upstream setup script, hook, plugin or MCP server is executed by this
initialization. Standard parent dependency installation still executes its
normal npm lifecycle; review the collection's own CI/tooling separately.
Full recursive checkout may be expensive for large upstreams; custom sparse
checkout optimization is not part of this change.

The collection still supplies root license evidence. Referencing a submodule
does not grant redistribution rights or automatically bundle an upstream root
license. Include applicable license/NOTICE evidence within selected resources
or a bundled readme, and obtain the required legal/security decisions before
redistributing real third-party content. A successful signature or SBOM is not
that approval. Private cross-repository submodules may require separately
provisioned read credentials; this public synthetic qualification does not
demonstrate that credential flow.

## Reproduce focused qualification

With the example's declared CLI installed:

```sh
node --test tests/discover-collections.test.cjs
APH_CLI=/path/to/aph-example-all-primitives/node_modules/.bin/ai-primitives-hub \
  PYTHONDONTWRITEBYTECODE=1 \
  python3 -m unittest discover -s tests -p test_vendored_collection.py -v
```

Six Node tests cover conventions, nested manifests, overrides, no-match and
unsafe inputs, exact validation coverage, duplicate IDs, source mismatch and
matrix overflow. Three actual-CLI tests build synthetic local Git repositories:

1. Discover a native collection and a thin wrapper; package exact pinned skill,
   checklist and license bytes, excluding an unselected upstream file. Inventory
   identity comes from the manifest/build, and a mismatched build ID rejects.
2. Reject a mismatched submodule checkout before validation; a direct governed
   build still packages the original parent-pinned commit, not the newer checkout.
3. Reject a fresh checkout lacking its required submodule in discovery and build.

The initial implementation wrongly treated CLI `warning` as failure for
valid no-readme fixtures. The real test exposed it; the corrected implementation
retains warnings while requiring complete successful validation.

Hosted tests use the same declared CLI and only authored MIT synthetic data.
The two real example repositories were inspected read-only; their upstream
content was neither executed nor redistributed. Those repositories' existing
licenses and dependency versions are not qualified by this experiment.

## Public end-to-end qualification

Blueprint [v0.3.0](https://github.com/ai-primitives-attestations/aph-blueprint-ci/releases/tag/v0.3.0)
pins `74f61dde35a6a0f7a4870c3fb1c4badc7d2e6be1`.
The example caller omitted both selection inputs and used committed source
`c905495701bbd57b14ec00535392cbbd6e690791`. Its authored fixture
submodule also pins `74f61dde35a6a0f7a4870c3fb1c4badc7d2e6be1`.

| Evidence | Observed result |
| --- | --- |
| [Hosted discovery tests](https://github.com/ai-primitives-attestations/aph-blueprint-ci/actions/runs/52100999769) | Six Node tests and three actual CLI/Git tests passed. |
| [Two-collection preview](https://github.com/ai-primitives-attestations/aph-example-all-primitives/actions/runs/52101302944) | Relative nested workers resolved from the pinned blueprint; both isolated builds/gates and both archive verifiers passed. Attestation/publication were skipped as intended. |
| [Signed release run](https://github.com/ai-primitives-attestations/aph-example-all-primitives/actions/runs/52101516852) | Both workers passed signing, server gates, immutable publication and fresh-download client verification. |
| [all-primitives-v1.0.4](https://github.com/ai-primitives-attestations/aph-example-all-primitives/releases/tag/all-primitives-v1.0.4) | Six immutable release assets; 26 packaged files; substantive plugin packaging/helper test passed. |
| [vendored-fixture-v1.0.4](https://github.com/ai-primitives-attestations/aph-example-all-primitives/releases/tag/vendored-fixture-v1.0.4) | Six immutable release assets; seven packaged files; selected skill, checklist and MIT license matched the parent gitlink's Git objects byte-for-byte. |

The recorded artifact set contains one shared validation artifact and two each
of evidence, attestation and gate artifacts, with collection-ID suffixes.
Both retained server reports accepted their own four asset digests.
Each release's npm toolchain SBOM lists 135 packages, not primitive runtime
dependencies.

A separate local client freshly downloaded both releases and verified all six
native asset memberships, all four provenance subjects with the worker/source
pins above, signed SPDX predicate equality and exact SBOM-to-ZIP correspondence.
Modified ZIPs retaining their original asset filenames were rejected by both
provenance and native release verification. Local resource-check tests also
rejected altered skill bytes and an unselected vendored file.

The default maintenance checker recognized v0.3.0 and both matching caller pins.
No TUF authority was activated or changed; existing synthetic policy fixtures
remain historical qualifications, not approval of this new release.
The fixture and producer share administration, so this is not independent
upstream approval or an independent rebuild. Private-submodule credentials,
large-repository sparse checkout and real third-party redistribution approval
remain unqualified. Choose a new bundle version before another publishing
dispatch: these two immutable tags cannot be reused.
