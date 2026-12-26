# AI Primitives Hub Blueprint CI

This repository contains an experimental reusable GitHub Actions pipeline for
AI Primitives Hub collections. It is not yet a production CI replacement.

The default is validation and preview only. Attestation and publishing are
explicit opt-in inputs. Public GitHub attestations can create permanent public
transparency records; their subject and workflow metadata are public.

The workflow requires Node.js 24 and a lockfile-pinned
`@ai-primitives-hub/cli`. The caller's `validate` and `build` npm scripts must
run `ai-primitives-hub collection validate` and `ai-primitives-hub bundle
build`, respectively.

## Workflow

The reusable workflow runs these stages:

1. Checkout the collection and exact blueprint ref.
2. Install pinned collection tooling.
3. Validate collection schemas, item paths and primitive files.
4. Build a versioned bundle and deployment manifest.
5. Record exact SHA-256 inventory metadata.
6. Optionally attest the ZIP and deployment manifest.
7. Download the artifacts and, when enabled, verify both attestations against
   the expected repository, source commit/ref and pinned reusable workflow.
8. Recheck the same-build digest inventory and upload the gate report.
9. On an explicit `workflow_dispatch` from `main`, publish only when
   attestation and the gate succeed. A separate job downloads the release and
   verifies both subjects again; it also checks that a modified ZIP is rejected.

Publishing requires `attest: true`. Pull requests do not create attestations or
releases. The caller must grant `contents: write`, `attestations: write` and
`id-token: write` for the reusable workflow; individual jobs use narrower
permissions. Release notes and the client job summary provide verification
instructions.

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

## Trust boundaries

- Collection repositories own source review and merge policy.
- The blueprint owner owns workflow and verifier review.
- GitHub Actions owns runner identity and attestation identity.
- The digest inventory is produced by the same build. The attestation verifies
  the two artifact bytes and signer identity; it does not independently
  authenticate the inventory.
- The signing job attests artifacts downloaded from a separate build job. It
  does not independently prove how those bytes were built or establish a SLSA
  level.
- The client job runs on GitHub Actions under the same administration as the
  server gate. Its expected identities come from workflow inputs; independent
  clients must obtain trusted pins separately.
- Content safety, freshness, rollback prevention, revocation and release-tag
  protection are not established by this prototype.
- Releasing public evidence can create immutable public transparency entries;
  attestation is opt-in.

No private key, secret, personal identity or personal data is required.
