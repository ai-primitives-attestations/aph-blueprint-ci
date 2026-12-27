#!/usr/bin/env node
import { execFileSync, spawnSync } from 'node:child_process';
import { appendFileSync, lstatSync, readdirSync, realpathSync, writeFileSync } from 'node:fs';
import { isAbsolute, relative, resolve, sep } from 'node:path';

const root = realpathSync(process.cwd());

function repositoryPath(value) {
  if (!value || isAbsolute(value) || value.split(/[\\/]/).includes('..') || /[\r\n]/.test(value)) {
    throw new Error('Collection paths must be relative paths inside the repository');
  }
  const path = resolve(root, value);
  const actual = realpathSync(path);
  if (actual !== root && !actual.startsWith(`${root}${sep}`)) {
    throw new Error('Collection path escapes the repository');
  }
  if (lstatSync(path).isSymbolicLink() || actual !== path) {
    throw new Error('Collection paths must not contain symlinks');
  }
  return path;
}

function discover(directory) {
  const files = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const path = resolve(directory, entry.name);
    if (entry.isSymbolicLink()) throw new Error('Collection discovery must not follow symlinks');
    if (entry.isDirectory()) files.push(...discover(path));
    else if (entry.isFile() && entry.name.endsWith('.collection.yml')) {
      files.push(relative(root, path).split(sep).join('/'));
    }
  }
  return files;
}

function main() {
  let folder = 'collections';
  let file = '';
  const args = process.argv.slice(2);
  for (let index = 0; index < args.length; index += 1) {
    if (args[index] === '--collections-folder' && args[index + 1]) folder = args[++index];
    else if (args[index] === '--collection-file' && args[index + 1]) file = args[++index];
    else throw new Error('Usage: discover-collections.mjs [--collections-folder PATH] [--collection-file PATH]');
  }
  let files;
  if (file) {
    if (!lstatSync(repositoryPath(file)).isFile()) throw new Error('Selected collection must be a regular file');
    files = [relative(root, repositoryPath(file)).split(sep).join('/')];
  } else {
    const directory = repositoryPath(folder);
    if (!lstatSync(directory).isDirectory()) throw new Error('Collections folder must be a directory');
    files = discover(directory).sort();
  }
  if (files.length === 0) throw new Error('No *.collection.yml manifests found in the collections folder');
  if (files.length > 256) throw new Error('Collection count exceeds the GitHub Actions matrix limit of 256');
  const submodules = execFileSync('git', ['submodule', 'status', '--recursive'], { encoding: 'utf8' });
  if (submodules.split('\n').some((line) => line && line[0] !== ' ')) {
    throw new Error('Submodules must be initialized at the committed gitlinks before validation');
  }
  const clean = spawnSync('git', ['diff', '--quiet', '--ignore-submodules=none', 'HEAD'], { stdio: 'inherit' });
  if (clean.error) throw clean.error;
  if (clean.status !== 0) throw new Error('Tracked collection source and submodules must match committed HEAD');
  const result = JSON.parse(execFileSync(resolve(root, 'node_modules/.bin/ai-primitives-hub'), [
    'collection', 'validate', ...files.flatMap((path) => ['--collection-file', path]),
    '--markdown-path', 'out/validation.md', '-o', 'json',
  ], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'inherit'] }));
  if (!['ok', 'warning'].includes(result.status) || result.data?.ok !== true || result.data.totalFiles !== files.length
    || !Array.isArray(result.data.fileResults) || result.data.fileResults.length !== files.length) {
    throw new Error('Collection validation did not cover the exact discovered manifest set');
  }
  const ids = new Set();
  const entries = files.map((path) => {
    const matches = result.data.fileResults.filter((item) => item.file === path);
    if (matches.length !== 1 || matches[0].ok !== true || typeof matches[0].collection?.id !== 'string' || !/^[a-z0-9-]+$/.test(matches[0].collection.id)) {
      throw new Error('Discovered manifest has no unique, validated collection identity');
    }
    const id = matches[0].collection.id;
    if (ids.has(id)) throw new Error(`Duplicate discovered collection ID: ${id}`);
    ids.add(id);
    return { file: path, id, suffix: files.length === 1 ? '' : `-${id}` };
  });
  const matrix = JSON.stringify({ include: entries });
  for (const warning of result.warnings ?? []) console.error(`Collection validation warning: ${warning}`);
  writeFileSync('out/collections.json', `${matrix}\n`);
  if (process.env.GITHUB_OUTPUT) appendFileSync(process.env.GITHUB_OUTPUT, `matrix=${matrix}\n`);
  if (process.env.GITHUB_STEP_SUMMARY) {
    appendFileSync(process.env.GITHUB_STEP_SUMMARY,
      `## Discovered collections\n\n${entries.map((entry) => `- ${entry.id}: ${entry.file}`).join('\n')}\n\n`
      + 'Every manifest was validated; each collection has an isolated build and verification flow.\n'
      + 'Submodules are consumed at committed gitlinks. Source licensing and security approval remain separate author responsibilities.\n');
  }
  console.log(matrix);
}

try {
  main();
} catch (error) {
  console.error(`Collection discovery failed: ${error.message}`);
  process.exitCode = 1;
}
