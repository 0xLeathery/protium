import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import convert_drafts


class RetiredConversionTests(unittest.TestCase):
    def test_converter_and_installer_refuse_publication(self):
        with patch.object(convert_drafts.subprocess, "run") as run, self.assertRaises(RuntimeError):
            convert_drafts.api(convert_drafts.CONVERT, item="x")
        run.assert_not_called()
        folder = Path(__file__).parent
        for cmd in ([sys.executable, "-IB", str(folder/"convert_drafts.py"), "--apply"],
                    ["/bin/bash", str(folder/"install-conversion-agent")]):
            result = subprocess.run(cmd, capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("retired" if "--apply" in cmd else "refused", result.stderr)
