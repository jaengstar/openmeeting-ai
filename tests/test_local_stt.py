from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from server import local_whisper


class OfflineTests(unittest.TestCase):
    def test_reject_incomplete_model_before_library_fallback(self):
        with TemporaryDirectory() as folder:
            with self.assertRaisesRegex(FileNotFoundError, "tokenizer.json"):
                local_whisper(Path(folder))
