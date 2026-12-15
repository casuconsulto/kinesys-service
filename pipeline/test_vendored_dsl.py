"""Vendored DSL copy enforcement (bacchus-nauer section 12.1).

pipeline/dsl/ is a vendored copy of the canonical kinesys DSL at
~/workspace/suno/lyric-video/dsl/ (unversioned). The contract is
pipeline/dsl-vendored.sha256: this test fails when the vendored copy
diverges from the manifest (hand-edited, partially synced, extra or
missing file), and -- when canonical is present on this machine --
when canonical has been edited without re-running the sync.
Regenerate copy + manifest together with:

    node scripts/sync-dsl.mjs          (from the repo root)

Run from ~/workspace/kinesys-service/pipeline:
    python -m unittest test_vendored_dsl -v
"""
import hashlib
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
VENDORED = os.path.join(HERE, "dsl")
MANIFEST = os.path.join(HERE, "dsl-vendored.sha256")
CANONICAL = os.environ.get(
    "KINESYS_DSL_CANONICAL",
    os.path.expanduser("~/workspace/suno/lyric-video/dsl"))

EXCLUDED_DIRS = {"__pycache__", "vscode"}


def _hash_tree(root):
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
        for name in filenames:
            if name.endswith(".pyc"):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root)
            with open(path, "rb") as fh:
                out[rel] = hashlib.sha256(fh.read()).hexdigest()
    return out


def _manifest():
    out = {}
    with open(MANIFEST, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            digest, _, rel = line.partition("  ")
            out[rel] = digest
    return out


class TestVendoredDsl(unittest.TestCase):
    def test_vendored_matches_manifest(self):
        self.assertEqual(_hash_tree(VENDORED), _manifest(),
                         "pipeline/dsl/ diverged from "
                         "pipeline/dsl-vendored.sha256 -- edit "
                         "canonical and run scripts/sync-dsl.mjs, "
                         "never hand-edit the vendored copy")

    def test_canonical_matches_manifest_when_present(self):
        if not os.path.isdir(CANONICAL):
            self.skipTest(f"canonical dsl not present at {CANONICAL}")
        self.assertEqual(_hash_tree(CANONICAL), _manifest(),
                         "canonical dsl edited without syncing -- "
                         "run scripts/sync-dsl.mjs and commit copy + "
                         "manifest together")


if __name__ == "__main__":
    unittest.main()
