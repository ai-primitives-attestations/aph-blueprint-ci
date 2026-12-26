# AI Primitives Hub Blueprint CI

This repository contains an experimental reusable GitHub Actions pipeline for
AI Primitives Hub collections. It is not yet a production CI replacement.

The default is validation and preview only. Publishing and GitHub attestation
are explicit opt-in inputs.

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
6. Repeat verification from downloaded build artifacts.
7. Upload evidence.
8. Optionally attest the bundle and manifest.
9. Experimental publication is not currently functional: the publish job
   does not download the gate report it requires.

## Trust boundaries

- Collection repositories own source review and merge policy.
- The blueprint owner owns workflow and verifier review.
- GitHub Actions owns runner identity and attestation identity.
- The digest gate compares artifacts against evidence from the same build; it
  does not authenticate that evidence or implement independent client checks.
- Optional attestation is not enforced by the gate or publication, and has not
  been validated end to end.
- Releasing public evidence can create immutable public transparency entries;
  attestation is opt-in.

No private key, secret, personal identity or personal data is required.
