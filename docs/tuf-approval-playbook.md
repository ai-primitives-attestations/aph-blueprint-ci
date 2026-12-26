# TUF approval-policy experiment

This is a standalone qualification, not an added collection release gate.
It reuses immutable `all-primitives-v1.0.2` and `all-primitives-v1.0.3` releases
and does not change, publish or sign a GitHub release. The older release's
original workflow failed after publication; verifying its existing evidence
now does not turn that original run into a success.

## Reproduce

Use Python 3.12+, a GitHub CLI supporting `release verify`, `release
verify-asset` and the attestation identity flags, and network access to GitHub
and its attestation trust infrastructure. Run from this repository:

```sh
python3 -m venv out/tuf-venv
out/tuf-venv/bin/python -m pip install -r requirements-tuf.txt
out/tuf-venv/bin/python -m pip check
mkdir -p out/tuf-old out/tuf-new
gh release download all-primitives-v1.0.2 \
  --repo ai-primitives-attestations/aph-example-all-primitives --dir out/tuf-old
gh release download all-primitives-v1.0.3 \
  --repo ai-primitives-attestations/aph-example-all-primitives --dir out/tuf-new
out/tuf-venv/bin/python scripts/tuf-approval.py \
  --old-dir out/tuf-old --new-dir out/tuf-new --output out/tuf-approval
```

Use new download directories on subsequent runs, or reuse previously verified
downloads by running only the final command. The pinned release identities
and ZIP hashes are public experimental fixtures, not an independently
authenticated production policy. A failed command fails qualification;
unexpected rejection types or unexpected acceptance also fail it.

The read-only `TUF approval policy qualification` workflow runs the same
commands and retains a JSON report, a Markdown summary, the synthetic public
root/fingerprint, recovery floor and signed public metadata revisions. No
private signing key is saved. It requires no
additional GitHub App scope, signing credential or release write permission.

## What runs

First, verify both existing releases: native release attestation, all six
asset memberships, four provenance subjects with exact producer source and
reusable-workflow digest, signed SPDX predicate equality and ZIP composition.
This is a fixture prequalification, not a complete client installer.

Generate four ephemeral Ed25519 role keys. Provision a synthetic root and its
SHA-256 fingerprint separately from a loopback HTTP metadata service. Private
keys remain in memory and are not written to reports. Root fingerprint and
recovery-floor provisioning are simulated by the harness; they do not
demonstrate independent custody or an authenticated external delivery channel.

Two consumers, labelled server and client, have separate persistent metadata
caches. The publisher changes policy without changing either release:

1. Revision 1 approves only the old release and blueprint digest.
2. Revision 2 approves only the newer release and its blueprint digest.
3. Revision 3 withdraws all approval.
4. Root revision 2 rotates the targets key; policy revision 4 reapproves the
   newer release. The root key itself does not rotate.

Each approved record binds the release tag, source commit, reusable blueprint
commit and ZIP SHA-256. There is no unsigned "latest release" selection and no
semantic-version comparison: an exact allowlist withdraws older approval.
The harness compares those records to known experimental candidates; it is
not a general policy schema.

## Required observations

For each consumer:

- Old approval and updated approval accept the respective unchanged bytes.
- An authentic old release, unapproved blueprint pin and modified ZIP reject.
- Retained-state metadata rollback, tampered target and expired timestamp reject.
- Withdrawal rejects the newer release, even though its signatures remain valid.
- A fresh consumer and a consumer whose previously updated cache is made
  inaccessible accept stale, still-unexpired revision 1: **known gaps**.
- A deliberately refresh-skipping application can reuse its old downloaded
  policy before expiry: **known integration/revocation gap**, not behavior of
  a successfully refreshed TUF client.
- A separately provisioned current floor rejects stale policy after state loss,
  observes withdrawal and accepts the later reapproval. A stale floor still
  permits the old release: **known recovery-governance gap**.
- The rotated targets key succeeds; its retired predecessor rejects.
- Unavailable metadata rejects in strict online-refresh mode.
- An incorrect root fingerprint rejects before refresh; an unrelated but
  correctly fingerprinted root cannot verify the publisher.

An `accept-gap` is an expected experiment outcome, never a security success.
No immediate revocation, offline freshness or protected monotonic state is
claimed. Expiry checks require a trustworthy clock; this experiment supplies
already-expired metadata rather than waiting a day or changing the host clock.
Unavailable metadata is simulated by HTTP 404, not network isolation.

## Production client and recovery design

A real consumer should first obtain its root, policy floor and permitted
authority through independent authenticated provisioning. Refresh TUF;
reject invalid, expired or below-floor policy. Resolve only an approved
release and workflow digest, download bytes, check approved hashes, and
verify provenance, native release membership and composition before installing
or rewriting pins. The experiment prequalifies evidence once to isolate policy
outcomes; it does not implement that full per-install sequence.

Do not silently fall back to GitHub's latest release or stale approval when
refresh fails. An offline mode needs an explicit validity window and must not
claim current authorization. Withdrawal does not remove installed content.

Recovery requires a current, separately authenticated policy floor plus
protected state and clear authority for reapproval. Reusing a stale record is
not recovery. Root compromise, root-key rotation, signer thresholds and real
administrative separation remain future experiments.

## Decision

The initial local qualification produced 42 expected outcomes: eight accepted
operations, 26 enforced rejections and eight known acceptance gaps. Each of
the 21 scenarios ran once per consumer; these are not 42 independent controls.
The metadata service received 166 HTTP requests. The full run, including
existing GitHub evidence verification, took 113.651 seconds on one host; this
is an observation, not a benchmark.

The [hosted qualification](https://github.com/ai-primitives-attestations/aph-blueprint-ci/actions/runs/52002287068)
also passed all 42 expected outcomes, with the same counts and 166 loopback
HTTP requests. Evidence verification and scenarios took 69.151 seconds; the
whole job took 1 minute 24 seconds. It used Python-TUF 7.0.1 and GitHub CLI
2.106.0. The `tuf-approval-results` artifact contains the report, summary,
public root and signed metadata revisions; GitHub artifact retention is finite.
The hosted root fingerprint was
`60047ec727fff6c8e564733c927f784eec1f3d9d3ff95744e1f81e84a954c4c5`.
This is recorded evidence of a synthetic root, not a production trust anchor.

Syntax checks, workflow lint and the three existing ZIP SBOM tests passed.
No unexpected policy or cryptographic failure occurred in
the local or hosted qualification. The eight acceptance gaps remain unresolved
by design; a green experiment run is not a green production-security decision.

TUF adds authenticated approval distribution and stateful rollback detection
that immutable releases and provenance do not provide. The next integration
candidate is the blueprint updater's release selection, not an extra signature
on every collection job. The user subsequently selected an opt-in synthetic
integration: see the [updater playbook](tuf-updater-playbook.md) for the explicit
prototype responsibilities and remaining production-governance prerequisites.
