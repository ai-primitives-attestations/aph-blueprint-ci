# Opt-in TUF blueprint updater

This is the user-approved **synthetic prototype**, not an independently
administered authority. The existing updater mode remains the default.
Collection CI and its qualified blueprint pin are not changed automatically.

## Trust and governance

| Responsibility | Prototype decision | Requirement before production |
| --- | --- | --- |
| Approval publisher | Synthetic Ed25519 role keys generated in memory by the qualification harness. | A designated approval authority with reviewed publication rights and independently controlled signing custody. |
| Bootstrap provisioner | Explicit root file and SHA-256 fingerprint passed to every invocation; fixtures simulate delivery. | Authenticate the fingerprint independently of the metadata download and updater distribution. A fingerprint downloaded beside its root is not independent trust. |
| Recovery authority | An explicit minimum targets-metadata revision supplied by the caller. | Deliver a current, monotonic floor through a protected channel; govern cache-loss recovery and reapproval. |
| Consumer state | Persistent cache bound to the exact metadata URL and original root fingerprint. | Protect state from rollback and local modification; run only one updater at a time per cache. |
| Outage and expiry | Mandatory refresh, no stale-policy or latest-release fallback. Recheck expiry after GitHub lookup and before writing. | Define availability, incident response and validity windows. No offline/current-approval guarantee is offered. |
| Withdrawal | A newly signed policy with `release: null` stops checks and updates. | Distribute timely withdrawal; separately address already-installed workflows. This does not disable a previously committed workflow. |

All roles still share the same host and administration in the experiment.
Separate role names and files are not evidence of independent trust. No new
policy repository or GitHub App scope is needed for loopback qualification.
An actual separately administered service/repository remains a future decision.

## Policy contract

The TUF target is `blueprint-approval.json`. Unknown fields, incorrect scope
or malformed identities fail closed:

```json
{
  "schemaVersion": 1,
  "repository": "ai-primitives-attestations/aph-blueprint-ci",
  "workflow": ".github/workflows/reusable-collection.yml",
  "release": {
    "tagName": "v0.2.4",
    "sha": "d0b159866afb98920166450cfacb6a6d75d45891"
  }
}
```

There is one approved release, not an unsigned latest-release lookup or
semantic-version ordering. An authority can intentionally approve an older
commit; authenticity does not imply freshness. The explicit floor applies to
the **targets metadata revision**, not the blueprint version.

The resolver verifies TUF metadata and target hashes, expiry and the floor,
then returns the approved tag and commit. The Node updater queries that exact
GitHub release, rejects drafts/prereleases or tag substitution, and requires
its resolved commit to equal the signed approval. It updates only the two
existing SHA pins, with the existing no-commit/no-push behavior.
This authenticates update selection; it is not an independent workflow
rebuild, a complete dependency attestation or a content-safety assessment.

## Reproduce qualification

Use Node.js 24+, Python 3.12+ and the GitHub CLI. From the blueprint repository:

```sh
python3 -m venv out/tuf-venv
out/tuf-venv/bin/python -m pip install -r requirements-tuf.txt
out/tuf-venv/bin/python -m pip check
node --test tests/check-blueprint.test.cjs
TUF_LIVE_GITHUB=1 out/tuf-venv/bin/python tests/test_tuf_updater.py \
  --report out/tuf-updater/report.json \
  --fixtures out/tuf-updater/provisioning
```

The tests run the actual Node updater and Python-TUF resolver against a
loopback HTTP service, on disposable workflow files. Most GitHub calls use
deterministic fixtures to exercise errors; one opt-in test queries the real
approved public blueprint release and updates a disposable copy of the full
example caller, fetched at committed revision
`74bdf0566f95c15286dc27ad9b9042c0ac36f7b0`. It restores the exact original
caller bytes after replacing only the two deliberately outdated pins.
Tests never update the collection's actual
workflow, create a release or publish a Sigstore record. Omit
`TUF_LIVE_GITHUB=1` to skip the live GitHub case.

The generated public root and policy fixtures can be served for a manual
simulation; their private keys are never saved. Start this in another terminal:

```sh
python3 -m http.server 8080 --bind 127.0.0.1 \
  --directory out/tuf-updater/provisioning/current
```

For this **synthetic demonstration only**, provision the generated root,
fingerprint from `out/tuf-updater/provisioning/root.sha256`, and floor `2`.
Then run against a disposable workflow copy:

```sh
node scripts/check-blueprint.mjs --workflow /path/to/disposable-workflow.yml \
  --tuf-url http://127.0.0.1:8080/ \
  --tuf-root out/tuf-updater/provisioning/root.json \
  --tuf-root-sha256 "$TUF_ROOT_SHA256" \
  --tuf-min-policy-version 2 --tuf-cache out/tuf-updater/manual-cache \
  --tuf-python out/tuf-venv/bin/python
```

Add `--update` to modify both pins locally. In the example collection, use
`npm run blueprint:check --` or `npm run blueprint:update --` with the same
flags. Install its optional Python dependencies from its `requirements-tuf.txt`.
The example carries identical scaffold copies of both updater scripts.

Check-only warns when current pins differ from approved policy and exits
successfully without changing them, matching the existing maintenance UX.
It is **not** an enforcement gate for execution of the existing workflow.
Invalid/withdrawn policy or GitHub lookup failure exits nonzero in either mode.
No TUF input may be silently omitted: URL, public root, fingerprint, floor and
cache are required together. The interpreter path is optional, defaulting to
`python3`. Metadata transport is HTTPS, with HTTP allowed only on literal
loopback addresses. Credentials, query strings and fragments in URLs are rejected
before spawning the resolver, so command errors do not echo credential-bearing URLs.

Fixtures expire after one day; roots expire after 30 days. Re-running qualification
generates a different root. Do not silently substitute its fingerprint into an
existing trust configuration: a new bootstrap requires explicit review and a
separate cache. No automated long-lived signing/key-management service is provided.

## Recovery and known gaps

- Keep caches persistent. Do not delete them as a retry for rollback or signature
  failures. A different authority/root requires explicit provisioning and its own cache.
- After state loss, obtain a current protected floor and trusted root independently,
  then refresh into a new cache. The prototype does not authenticate that delivery.
- A fresh cache with stale, unexpired revision 1 and a caller-supplied floor of 1
  accepts the old release and can **downgrade workflow pins**. The integration
  test deliberately confirms this unresolved governance gap.
- A current floor of 2 rejects that stale policy after cache loss. This depends on
  the floor being current, not merely signed or supplied explicitly.
- Expiry limits acceptance windows but does not guarantee immediate withdrawal.
  A policy can change after a successful refresh; no atomic approval/update service
  is demonstrated.
- Protected clocks, root compromise/recovery, threshold custody and prevention
  of malicious local cache edits remain unproven. Dependency installation is
  pinned by version, not independently verified by this TUF policy.

The practical result is an opt-in authenticated selection path, not a claim that
the default updater or production collection CI now has independent approval.

## Observed qualification

The [final hosted run](https://github.com/ai-primitives-attestations/aph-blueprint-ci/actions/runs/52014794482)
passed both jobs at blueprint source revision
`e07a6d7fd5c3bfa127fb8ef5d31bd422cc892df1`.

- Each updater copy passed 14 integration tests, with no errors, failures or
  skips. These are the same scenarios applied to two copies, not 28 independent
  assurance controls. Both exercised the real GitHub approved-release lookup
  and full committed collection caller on disposable files.
- Policy withdrawal, retained-state rollback, tampering, expiry, incorrect
  bootstrap, missing target, invalid scope, retired key and outage prevented
  updates. Policy rejection made no GitHub calls. Tag substitution, draft
  releases and GitHub lookup failures also left the workflow untouched.
- An approval that expired during a deliberately delayed GitHub lookup did
  not write pins. Check-only left differing pins unchanged; explicit update
  replaced only the two pins and restored the full caller's expected bytes.
- Each copy also confirmed the known stale-floor/fresh-cache downgrade gap.
  A passing test here means the gap was reproduced, not fixed.
- Four Node tests passed, preserving the legacy updater behavior and rejecting
  incomplete TUF inputs. Scaffold scripts and dependency pins matched byte-for-byte.
- The original policy qualification still produced 42 expected outcomes:
  eight accepts, 26 rejections and eight known acceptance gaps. Existing release
  evidence passed again. That job took 1 minute 17 seconds; the updater job
  took 54 seconds. These single-run timings are not performance benchmarks.

The `tuf-updater-results` artifact retains both JSON reports, test logs and
synthetic public provisioning fixtures; the `tuf-approval-results` artifact
retains the existing-release policy evidence. Artifact retention is finite.

The [normal collection CI run](https://github.com/ai-primitives-attestations/aph-example-all-primitives/actions/runs/52014374205)
passed validation, preview build, digest/composition gate, default update check
and plugin packaging at example revision
`74bdf0566f95c15286dc27ad9b9042c0ac36f7b0`. Attestation, publication and release
client jobs were intentionally skipped on that push. No new release, public
Sigstore record or live workflow-pin update was made.

No unexpected policy/cryptographic failure occurred during qualification.
Independent provisioning and governance, protected state, immediate withdrawal
and root-compromise recovery remain unverified prerequisites, not successful
claims. The existing npm dependency findings remain outside this change.
