const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { test } = require('node:test');

const checker = path.resolve(__dirname, '../scripts/check-blueprint.mjs');
const oldSha = 'a'.repeat(40);
const newSha = 'b'.repeat(40);
const fixture = `jobs:\n  blueprint:\n    uses: ai-primitives-attestations/aph-blueprint-ci/.github/workflows/reusable-collection.yml@${oldSha}\n    with:\n      blueprint-ref: ${oldSha}\n      publish: false\n`;

function setup(t, content = fixture) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'blueprint-test-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const workflow = path.join(dir, 'workflow.yml');
  fs.writeFileSync(workflow, content);
  const gh = path.join(dir, 'gh');
  fs.writeFileSync(gh, `#!${process.execPath}
if (process.env.MOCK_FAIL) process.exit(1);
if (process.argv[2] === 'release') console.log(JSON.stringify({tagName:'v1.0.0',isDraft:false,isPrerelease:false}));
else console.log(JSON.stringify({sha:process.env.MOCK_SHA}));
`, { mode: 0o755 });
  const env = { ...process.env, PATH: `${dir}${path.delimiter}${process.env.PATH}`, MOCK_SHA: newSha };
  const run = (...args) => spawnSync(process.execPath, [checker, '--workflow', workflow, ...args], { encoding: 'utf8', env });
  return { workflow, run, env };
}

test('check warns without changing the workflow; update changes only both pins', (t) => {
  const { workflow, run } = setup(t);
  const check = run();
  assert.equal(check.status, 0, check.stderr);
  assert.match(check.stdout, /differs from latest release/);
  assert.equal(fs.readFileSync(workflow, 'utf8'), fixture);

  const update = run('--update');
  assert.equal(update.status, 0, update.stderr);
  assert.equal(fs.readFileSync(workflow, 'utf8'), fixture.replaceAll(oldSha, newSha));
  assert.match(run().stdout, /pinned to latest release/);
});

test('mismatched and duplicate pins fail without modifying the workflow', (t) => {
  for (const content of [
    fixture.replace(`blueprint-ref: ${oldSha}`, `blueprint-ref: ${newSha}`),
    `${fixture}      blueprint-ref: ${oldSha}\n`,
  ]) {
    const { workflow, run } = setup(t, content);
    const result = run('--update');
    assert.notEqual(result.status, 0);
    assert.equal(fs.readFileSync(workflow, 'utf8'), content);
  }
});

test('release lookup failures and invalid SHAs fail without updates', (t) => {
  const { workflow, run, env } = setup(t);
  env.MOCK_FAIL = '1';
  assert.notEqual(run('--update').status, 0);
  delete env.MOCK_FAIL;
  env.MOCK_SHA = 'not-a-commit';
  assert.notEqual(run('--update').status, 0);
  assert.equal(fs.readFileSync(workflow, 'utf8'), fixture);
});

test('incomplete TUF inputs and invalid floors fail without modifying the workflow', (t) => {
  const { workflow, run } = setup(t);
  for (const args of [
    ['--tuf-url', 'https://policy.invalid/'],
    ['--tuf-python', '/not/an/interpreter'],
    ['--tuf-url', 'https://policy.invalid/', '--tuf-root', 'root.json',
      '--tuf-root-sha256', '0'.repeat(64), '--tuf-min-policy-version', '0', '--tuf-cache', 'cache'],
  ]) {
    const result = run('--update', ...args);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /TUF mode requires|positive integer/);
    assert.equal(fs.readFileSync(workflow, 'utf8'), fixture);
  }
});
