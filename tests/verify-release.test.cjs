const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { test } = require('node:test');

const script = path.resolve(__dirname, '../scripts/verify-release.sh');

function run(t, mode) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'release-verify-test-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  fs.writeFileSync(path.join(dir, 'gh'), `#!${process.execPath}
const fs = require('node:fs');
const file = process.env.COUNT;
const count = fs.existsSync(file) ? Number(fs.readFileSync(file, 'utf8')) + 1 : 1;
fs.writeFileSync(file, String(count));
if (process.env.MODE === 'permanent') { console.error('signature verification failed'); process.exit(1); }
if (process.env.MODE === 'pending' || count === 1) { console.error('no attestations for tag test'); process.exit(1); }
console.log('{"verified":true}');
`, { mode: 0o755 });
  fs.writeFileSync(path.join(dir, 'sleep'), '#!/bin/sh\nexit 0\n', { mode: 0o755 });
  const count = path.join(dir, 'count');
  const result = spawnSync('bash', [script, 'test', 'example/repo'], {
    encoding: 'utf8',
    env: { ...process.env, PATH: `${dir}:${process.env.PATH}`, COUNT: count, MODE: mode },
  });
  return { result, attempts: Number(fs.readFileSync(count, 'utf8')) };
}

test('waits for pending native attestation and then verifies', (t) => {
  const { result, attempts } = run(t, 'transient');
  assert.equal(result.status, 0, result.stderr);
  assert.equal(attempts, 2);
  assert.match(result.stdout, /verified/);
});

test('permanent verification errors are not retried', (t) => {
  const { result, attempts } = run(t, 'permanent');
  assert.notEqual(result.status, 0);
  assert.equal(attempts, 1);
});

test('pending attestation fails after a bounded number of attempts', (t) => {
  const { result, attempts } = run(t, 'pending');
  assert.notEqual(result.status, 0);
  assert.equal(attempts, 12);
});
