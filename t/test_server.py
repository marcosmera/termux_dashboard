import os
import tempfile
import unittest
from unittest.mock import patch

import server


class DiskStatsTests(unittest.TestCase):
    def test_reports_filesystem_for_configured_path(self):
        with tempfile.TemporaryDirectory() as path:
            result = server.disk(path)
        self.assertEqual(result["path"], path)
        self.assertGreater(result["total"], 0)
        self.assertGreaterEqual(result["free"], 0)
        self.assertEqual(result["used"], result["total"] - result["free"])

    def test_falls_back_to_home_directory(self):
        with patch.dict(os.environ, {"HOME": "."}):
            result = server.disk()
        self.assertEqual(result["path"], ".")
        self.assertGreater(result["total"], 0)

    def test_missing_path_returns_zero_values_without_raising(self):
        result = server.disk("/path/that/does/not/exist")
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["free"], 0)
        self.assertEqual(result["used"], 0)


if __name__ == "__main__":
    unittest.main()
