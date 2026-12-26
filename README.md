# AI Primitives Hub Blueprint CI

This repository provides reusable GitHub Actions for a fail-closed AI
Primitives Hub collection pipeline. It replaces direct release logic in
collection repositories with a shared, reviewed, pinned workflow.

The default is validation and preview only. Publishing and GitHub attestation
are explicit opt-in inputs.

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
9. Optionally publish a draft/release only after the gate passes.

## Trust boundaries

- Collection repositories own source review and merge policy.
- The blueprint owner owns workflow and verifier review.
- GitHub Actions owns runner identity and attestation identity.
- Consumers verify independently with pinned tools and trust policy.
- Releasing public evidence can create immutable public transparency entries;
  attestation is opt-in.

No private key, secret, personal identity or personal data is required.
