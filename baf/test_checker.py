"""Verify that the isolated checker can grade client-owned private files."""

import os
import stat
import tempfile
import unittest
from pathlib import Path

from run import verify_code


@unittest.skipUnless(os.name == "posix", "POSIX file modes are required")
class CodeChecker(unittest.TestCase):
    def test_reads_private_artifacts_without_changing_original_modes(self):
        check = "from billing import compute_total\nassert compute_total([2, 9]) == 11\n"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            module = path / "billing.py"
            module.write_text("def compute_total(xs): return sum(xs)\n", encoding="utf-8")
            module.chmod(0o600)
            self.assertEqual(verify_code(path, check), (True, "ok"))
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(module.stat().st_mode), 0o600)
            module.write_text("def compute_total(xs): return -1\n", encoding="utf-8")
            self.assertEqual(verify_code(path, check), (False, "Generated code failed isolated hidden cases"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
