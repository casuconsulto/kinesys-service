"""Bacchus-nauer drift check (slice 1, spec section 5/10).

The kinesys vocabulary is declared once in pipeline/declaration.json
(byte-identical copy of declarations/kinesys.json in the
bacchus-nauer repo; that repo is the authored home, this copy is the
consuming record). Generated artifacts landed here:

  pipeline/_bacchus_tables.py       python tables (parser/server/builder)
  pipeline/dsl/_bacchus_tables.py   same bytes, vendored with the dsl
  pipeline/cheat-sheet.md           generated cheat sheet
  pipeline/llm-prompt.txt           generated llm prompt (builder system prompt)
  pipeline/llm-help.json            generated dsl_help topic lookup
  pipeline/dsl/.github/copilot-instructions.md  generated (vendored)

This test always checks the hash stamps agree (declaration bytes ->
DECLARATION_HASH -> artifact stamps), and, when a bacchus binary is
available (BACCHUS_BIN env, `bacchus` on PATH, or /tmp/bacchus),
regenerates from the declaration and diffs every landed artifact
byte for byte. Regenerate with:

    bacchus generate pipeline/declaration.json <outdir>

then copy tables.py/cheat-sheet.md/llm-prompt.txt/llm-help.json/
copilot-instructions.md
to the homes above and re-run scripts/sync-dsl.mjs for the vendored
copies (canonical dsl first: _bacchus_tables.py and
.github/copilot-instructions.md live there too).

Run from ~/workspace/kinesys-service/pipeline:
    python -m unittest test_bacchus_drift -v
"""
import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest

import _bacchus_tables as tables

HERE = os.path.dirname(os.path.abspath(__file__))
DECLARATION = os.path.join(HERE, "declaration.json")

# generated artifact name -> landed paths (relative to pipeline/)
LANDED = {
    "tables.py": ["_bacchus_tables.py",
                  os.path.join("dsl", "_bacchus_tables.py")],
    "cheat-sheet.md": ["cheat-sheet.md"],
    "llm-prompt.txt": ["llm-prompt.txt"],
    "llm-help.json": ["llm-help.json"],
    "copilot-instructions.md": [
        os.path.join("dsl", ".github", "copilot-instructions.md")],
}


def _read(rel):
    with open(os.path.join(HERE, rel), "rb") as fh:
        return fh.read()


class TestBacchusDrift(unittest.TestCase):
    def test_declaration_hash_matches_tables(self):
        digest = hashlib.sha256(_read("declaration.json")).hexdigest()
        self.assertEqual(digest[:16], tables.DECLARATION_HASH,
                         "pipeline/declaration.json changed without "
                         "regenerating the tables")

    def test_tables_copies_byte_identical(self):
        self.assertEqual(_read("_bacchus_tables.py"),
                         _read(os.path.join("dsl", "_bacchus_tables.py")),
                         "pipeline and vendored-dsl tables diverged")

    def test_artifact_stamps_carry_declaration_hash(self):
        for artifact, paths in LANDED.items():
            for rel in paths:
                self.assertIn(tables.DECLARATION_HASH.encode(),
                              _read(rel),
                              f"{rel} ({artifact}) lacks the "
                              f"declaration hash stamp")

    def test_regen_diff_when_bacchus_available(self):
        binary = (os.environ.get("BACCHUS_BIN")
                  or shutil.which("bacchus")
                  or ("/tmp/bacchus"
                      if os.access("/tmp/bacchus", os.X_OK) else None))
        if not binary:
            self.skipTest("no bacchus binary (set BACCHUS_BIN); "
                          "hash checks above still ran")
        with tempfile.TemporaryDirectory() as outdir:
            subprocess.run([binary, "generate", DECLARATION, outdir],
                           check=True, capture_output=True, text=True)
            for artifact, paths in LANDED.items():
                with open(os.path.join(outdir, artifact), "rb") as fh:
                    generated = fh.read()
                for rel in paths:
                    self.assertEqual(
                        _read(rel), generated,
                        f"{rel} drifted from {artifact} generated "
                        f"from pipeline/declaration.json")


if __name__ == "__main__":
    unittest.main()
