"""Installing the add-on, without the model and without NVDA."""
import importlib
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


class Install(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.program = Path(self.folder.name, "program")
        self.voices = Path(self.folder.name, "voices")
        self.voices.mkdir()
        self.program.mkdir()
        stand_in = types.SimpleNamespace(ROOT=ROOT)
        with mock.patch.dict(sys.modules, {"svara_fast.engine": stand_in}):
            sys.modules.pop("svara_reader.build", None)
            self.build = importlib.import_module("svara_reader.build")
        self.addCleanup(sys.modules.pop, "svara_reader.build", None)
        self.enterContext(mock.patch.object(self.build, "RECORDINGS", self.voices))

    def install(self):
        self.build.install(self.program, "python.exe", "root", self.build.available())

    def setup_file(self):
        return json.loads((self.program / "userConfig/addons/svaraReader/synthDrivers/_svara.json").read_text("utf-8"))

    def test_only_voices_with_a_recording_are_offered(self):
        self.enterContext(mock.patch.object(self.build, "VOICES", dict(One="One", Two="Two", Three="Three")))
        for name in ("Two", "Three"):
            (self.voices / f"{name}.wav").touch()
        self.install()
        self.assertEqual(list(self.setup_file()["voices"]), ["Two", "Three"])
        self.assertIn("voice = Two", (self.program / "userConfig/nvda.ini").read_text("utf-8"))

    def test_without_recordings_it_says_what_to_do(self):
        with self.assertRaisesRegex(SystemExit, "voices"):
            self.install()

    def test_settings_the_user_changed_are_kept(self):
        (self.voices / "Meera.wav").touch()
        self.install()
        ini = self.program / "userConfig/nvda.ini"
        ini.write_text("mine", encoding="utf-8")
        self.install()
        self.assertEqual(ini.read_text("utf-8"), "mine")


if __name__ == "__main__":
    unittest.main()
