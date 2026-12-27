const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { test } = require('node:test');

const script = path.resolve(__dirname, '../scripts/discover-collections.mjs');

function setup(t, files) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'collection-discovery-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  fs.mkdirSync(path.join(root, 'out'));
  fs.mkdirSync(path.join(root, 'node_modules/.bin'), { recursive: true });
  for (const file of files) {
    fs.mkdirSync(path.dirname(path.join(root, file)), { recursive: true });
    fs.writeFileSync(path.join(root, file), 'synthetic');
  }
  fs.writeFileSync(path.join(root, 'node_modules/.bin/ai-primitives-hub'), `#!${process.execPath}
const fs = require('node:fs');
const args = process.argv.slice(2);
const files = args.filter((value, index) => args[index - 1] === '--collection-file');
fs.writeFileSync('out/cli-args.json', JSON.stringify(args));
if (process.env.CLI_FAILURE) process.exit(1);
const ids = JSON.parse(process.env.COLLECTION_IDS || '{}');
const fileResults = files.map(file => ({file,ok:true,collection:{id:ids[file] || require('node:path').basename(file,'.collection.yml')}}));
fs.writeFileSync('out/validation.md', '# Synthetic validation');
console.log(process.env.CLI_RESULT || JSON.stringify({status:'ok',data:{ok:true,totalFiles:files.length,fileResults}}));
`, { mode: 0o755 });
  fs.writeFileSync(path.join(root, 'node_modules/.bin/git'), `#!${process.execPath}
if (process.argv[2] === 'submodule') process.stdout.write(process.env.SUBMODULE_STATUS || '');
else if (process.env.DIRTY_SOURCE) process.exit(1);
`, { mode: 0o755 });
  const env = { ...process.env, PATH: `${root}/node_modules/.bin${path.delimiter}${process.env.PATH}` };
  const run = (...args) => spawnSync(process.execPath, [script, ...args], { cwd: root, env, encoding: 'utf8' });
  return { root, env, run };
}

test('conventions discover all nested manifests with IDs from CLI validation', (t) => {
  const { root, env, run } = setup(t, ['collections/z.collection.yml', 'collections/nested/a.collection.yml']);
  env.COLLECTION_IDS = JSON.stringify({ 'collections/z.collection.yml': 'actual-id' });
  const result = run();
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(JSON.parse(result.stdout), { include: [
    { file: 'collections/nested/a.collection.yml', id: 'a', suffix: '-a' },
    { file: 'collections/z.collection.yml', id: 'actual-id', suffix: '-actual-id' },
  ] });
  const args = JSON.parse(fs.readFileSync(path.join(root, 'out/cli-args.json')));
  assert.equal(args.filter((arg) => arg === '--collection-file').length, 2);
});

test('folder override and explicit selector preserve singleton artifact names', (t) => {
  const { run } = setup(t, ['collections/a.collection.yml', 'alternate/b.collection.yml']);
  for (const args of [['--collections-folder', 'alternate'], ['--collection-file', 'alternate/b.collection.yml']]) {
    const result = run(...args);
    assert.equal(result.status, 0, result.stderr);
    assert.deepEqual(JSON.parse(result.stdout), { include: [
      { file: 'alternate/b.collection.yml', id: 'b', suffix: '' },
    ] });
  }
});

test('empty folders, outside paths and symlinks fail without a matrix', (t) => {
  const { root, run } = setup(t, ['collections/a.collection.yml']);
  fs.mkdirSync(path.join(root, 'empty'));
  fs.symlinkSync(path.join(root, 'collections'), path.join(root, 'link'));
  for (const args of [
    ['--collections-folder', 'empty'], ['--collections-folder', '../outside'],
    ['--collection-file', '/tmp/outside.collection.yml'], ['--collections-folder', 'link'],
  ]) {
    const result = run(...args);
    assert.notEqual(result.status, 0);
    assert.equal(result.stdout, '');
    assert.equal(fs.existsSync(path.join(root, 'out/collections.json')), false);
  }
});

test('invalid validation coverage, duplicate IDs and CLI failure fail closed', (t) => {
  const { root, env, run } = setup(t, ['collections/a.collection.yml', 'collections/b.collection.yml']);
  env.COLLECTION_IDS = '{"collections/a.collection.yml":"duplicate","collections/b.collection.yml":"duplicate"}';
  assert.match(run().stderr, /Duplicate discovered collection ID/);
  delete env.COLLECTION_IDS;
  env.CLI_RESULT = '{"status":"ok","data":{"ok":true,"totalFiles":1,"fileResults":[]}}';
  assert.match(run().stderr, /exact discovered manifest set/);
  delete env.CLI_RESULT;
  env.CLI_FAILURE = '1';
  assert.notEqual(run().status, 0);
  assert.equal(fs.existsSync(path.join(root, 'out/collections.json')), false);
});

test('uninitialized, mismatched and dirty submodules reject before validation', (t) => {
  const { root, env, run } = setup(t, ['collections/a.collection.yml']);
  for (const marker of ['-', '+', 'U']) {
    env.SUBMODULE_STATUS = `${marker}${'a'.repeat(40)} vendor/source\n`;
    assert.match(run().stderr, /committed gitlinks/);
  }
  env.SUBMODULE_STATUS = ` ${'a'.repeat(40)} vendor/source\n`;
  env.DIRTY_SOURCE = '1';
  assert.match(run().stderr, /must match committed HEAD/);
  assert.equal(fs.existsSync(path.join(root, 'out/cli-args.json')), false);
});

test('matrix overflow rejects rather than silently dropping collections', (t) => {
  const { run } = setup(t, Array.from({ length: 257 }, (_, i) => `collections/item-${i}.collection.yml`));
  assert.match(run().stderr, /matrix limit of 256/);
});
