#!/usr/bin/env node
// sync-dsl.mjs — vendored DSL copy enforcement (bacchus-nauer §12.1).
//
// pipeline/dsl/ is a vendored copy of the canonical kinesys DSL at
// ~/workspace/suno/lyric-video/dsl/ (that tree is NOT a git repo, so
// this repo's copy + manifest are the versioned record). Never
// hand-edit pipeline/dsl/: edit canonical, then run this script,
// which copies canonical -> pipeline/dsl/ and rewrites the hash
// manifest pipeline/dsl-vendored.sha256 as one deliberate act.
// Commit the copy and the manifest together.
//
//   node scripts/sync-dsl.mjs            sync canonical -> vendored
//   node scripts/sync-dsl.mjs --check    verify, change nothing
//
// --check verifies the vendored copy against the manifest (always),
// and canonical against the manifest too when canonical is present
// on this machine. Exit 1 with the diverging paths when anything
// disagrees. pipeline/test_vendored_dsl.py asserts the same
// vendored-vs-manifest half inside the test suite, so drift fails
// tests even where canonical is absent (e.g. the EC2 box).
//
// Canonical path override: KINESYS_DSL_CANONICAL=/path/to/dsl
// Excluded from the copy/manifest: __pycache__/, *.pyc, and vscode/
// (the editor extension lives only in canonical; it was never
// vendored).

import { createHash } from "node:crypto";
import {
  copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync,
  rmSync, statSync, writeFileSync,
} from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { homedir } from "node:os";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const VENDORED = join(ROOT, "pipeline", "dsl");
const MANIFEST = join(ROOT, "pipeline", "dsl-vendored.sha256");
const CANONICAL = process.env.KINESYS_DSL_CANONICAL
  ? resolve(process.env.KINESYS_DSL_CANONICAL)
  : join(homedir(), "workspace", "suno", "lyric-video", "dsl");

const EXCLUDED_DIRS = new Set(["__pycache__", "vscode"]);

function listFiles(dir, base = dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (!EXCLUDED_DIRS.has(entry.name)) {
        listFiles(join(dir, entry.name), base, out);
      }
    } else if (entry.isFile() && !entry.name.endsWith(".pyc")) {
      out.push(relative(base, join(dir, entry.name)));
    }
  }
  return out.sort();
}

function hashFile(path) {
  return createHash("sha256").update(readFileSync(path)).digest("hex");
}

function hashTree(dir) {
  const map = new Map();
  for (const rel of listFiles(dir)) map.set(rel, hashFile(join(dir, rel)));
  return map;
}

function readManifest() {
  const map = new Map();
  for (const line of readFileSync(MANIFEST, "utf8").split("\n")) {
    if (!line || line.startsWith("#")) continue;
    const m = line.match(/^([0-9a-f]{64})  (.+)$/);
    if (!m) throw new Error(`bad manifest line: ${line}`);
    map.set(m[2], m[1]);
  }
  return map;
}

function writeManifest(map) {
  const lines = [
    "# pipeline/dsl/ vendored-copy manifest (bacchus-nauer §12.1).",
    "# canonical: ~/workspace/suno/lyric-video/dsl/ (unversioned).",
    "# regenerate only via scripts/sync-dsl.mjs; commit copy +",
    "# manifest together. format: <sha256>  <path under pipeline/dsl/>",
    ...[...map.entries()].sort().map(([rel, h]) => `${h}  ${rel}`),
    "",
  ];
  writeFileSync(MANIFEST, lines.join("\n"));
}

// Returns a list of human-readable divergences of `dir` vs `expected`.
function divergences(label, dir, expected) {
  const actual = hashTree(dir);
  const out = [];
  for (const [rel, h] of expected) {
    if (!actual.has(rel)) out.push(`${label}: missing ${rel}`);
    else if (actual.get(rel) !== h) out.push(`${label}: differs ${rel}`);
  }
  for (const rel of actual.keys()) {
    if (!expected.has(rel)) out.push(`${label}: extra ${rel}`);
  }
  return out;
}

const check = process.argv.includes("--check");

if (check) {
  const manifest = readManifest();
  let problems = divergences("vendored", VENDORED, manifest);
  if (existsSync(CANONICAL)) {
    problems = problems.concat(divergences("canonical", CANONICAL, manifest));
  } else {
    console.log(`canonical not present at ${CANONICAL} — ` +
      "checked vendored vs manifest only");
  }
  if (problems.length) {
    console.error("dsl vendored copy out of sync:");
    for (const p of problems) console.error(`  ${p}`);
    console.error("edit canonical, then: node scripts/sync-dsl.mjs");
    process.exit(1);
  }
  console.log(`dsl vendored copy in sync (${manifest.size} files)`);
} else {
  if (!existsSync(CANONICAL) || !statSync(CANONICAL).isDirectory()) {
    console.error(`canonical dsl not found at ${CANONICAL} — ` +
      "set KINESYS_DSL_CANONICAL");
    process.exit(1);
  }
  const canonical = hashTree(CANONICAL);
  // copy every canonical file over, then delete vendored extras
  for (const rel of canonical.keys()) {
    const dest = join(VENDORED, rel);
    mkdirSync(dirname(dest), { recursive: true });
    copyFileSync(join(CANONICAL, rel), dest);
  }
  for (const rel of listFiles(VENDORED)) {
    if (!canonical.has(rel)) rmSync(join(VENDORED, rel));
  }
  writeManifest(canonical);
  const problems = divergences("vendored", VENDORED, canonical);
  if (problems.length) {
    console.error("sync left divergences:");
    for (const p of problems) console.error(`  ${p}`);
    process.exit(1);
  }
  console.log(`synced ${canonical.size} files canonical -> pipeline/dsl/ ` +
    "and rewrote pipeline/dsl-vendored.sha256");
}
