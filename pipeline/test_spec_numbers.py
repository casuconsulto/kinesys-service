"""Stale spec numbers pin (bacchus-nauer section 12.1).

The dsl spec's CLI section claimed 61 tests against 127 actual, and
module docstrings still called the language v0.2 after v0.3 shipped.
This test makes the spec's test count a checked fact: it must equal
the real dsl suite size, so adding tests without updating the spec
fails here instead of misleading the next audit.

Run from ~/workspace/kinesys-service/pipeline:
    python -m unittest test_spec_numbers -v
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = os.path.join(HERE, "dsl", "dsl-spec-2026-12-04.md")


class TestSpecNumbers(unittest.TestCase):
    def test_spec_test_count_matches_suite(self):
        with open(SPEC, encoding="utf-8") as fh:
            text = fh.read()
        m = re.search(r"python3 -m unittest dsl\.tests\.test_dsl -v` "
                      r"\((\d+) tests", text)
        self.assertIsNotNone(m, "spec CLI section lost its test count")
        actual = unittest.TestLoader().loadTestsFromName(
            "dsl.tests.test_dsl").countTestCases()
        self.assertEqual(int(m.group(1)), actual,
                         "spec test count is stale -- update "
                         "dsl-spec-2026-12-04.md in canonical and "
                         "re-run scripts/sync-dsl.mjs")

    def test_module_docstrings_name_current_version(self):
        # spec title is the version of record (v0.3); no dsl module
        # docstring may claim an older version as current. Historical
        # feature comments (v0.2: ...) are not docstring first lines.
        with open(SPEC, encoding="utf-8") as fh:
            title = fh.readline()
        m = re.search(r"spec (v\d+\.\d+)", title)
        self.assertIsNotNone(m)
        current = m.group(1)
        dsl_dir = os.path.join(HERE, "dsl")
        for name in sorted(os.listdir(dsl_dir)):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(dsl_dir, name),
                      encoding="utf-8") as fh:
                first = fh.readline()
            for claimed in re.findall(r"\(v\d+\.\d+\)", first):
                self.assertEqual(
                    claimed, f"({current})",
                    f"dsl/{name} docstring claims {claimed}, "
                    f"spec is {current}")


if __name__ == "__main__":
    unittest.main()
