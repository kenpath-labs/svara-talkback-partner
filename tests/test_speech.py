"""The voice itself, with a pretend model."""
import importlib
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

import numpy as np

from svara_reader.audio import SR


class PretendEngine:
    """Makes five frames for any text. Each frame lasts 80 ms."""
    def __init__(self, threads=None, max_threads=None):
        self.threads, self.codec, self.fail_at, self.asked = threads or 3, self, None, []
        self.given = threads

    def voice(self, recording):
        self.asked.append("voice")
        return np.ones(4, np.float32), np.ones((2, 16), np.int64)

    def warm(self, *a):
        if self.fail_at == "warm":
            raise RuntimeError("warm")

    def reset(self):
        self.pushed = 0
        if self.fail_at == "reset":
            raise RuntimeError("codec")

    def push(self, frames):
        self.pushed += len(frames)
        if isinstance(self.fail_at, int) and self.pushed >= self.fail_at:
            raise RuntimeError("codec")
        return np.full(len(frames) * SR * 8 // 100, 0.5, np.float32)

    def frames(self, text, lang, xvec, codes, seed, on_frame):
        self.asked.append(text)
        for _ in range(5):
            on_frame(np.zeros(16, np.int64))


class Speech(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.bank = Path(folder.name)
        fast = types.SimpleNamespace(ROOT=self.bank, Engine=PretendEngine)
        package = types.ModuleType("svara_fast")
        package.engine = fast
        release = types.SimpleNamespace(auto_lang=lambda text: None)
        with mock.patch.dict(sys.modules, {"svara_fast": package, "svara_fast.engine": fast, "engine": release}):
            sys.modules.pop("svara_reader.speech", None)
            self.speech = importlib.import_module("svara_reader.speech")
        self.addCleanup(sys.modules.pop, "svara_reader.speech", None)
        self.enterContext(mock.patch.object(self.speech, "BANK", self.bank))
        self.real_voice = self.speech.Speaker._voice
        self.enterContext(mock.patch.object(self.speech.Speaker, "_voice", lambda *a: (None, None)))

    def say(self, speaker, text):
        """Fails instead of hanging when speech never ends."""
        out, problem = [], []

        def work():
            try:
                speaker.say(text, out.append, lambda: False)
            except Exception as e:  # noqa: BLE001
                problem.append(e)
        t = threading.Thread(target=work, daemon=True)
        t.start()
        t.join(10)
        self.assertFalse(t.is_alive(), "speech never ended")
        if problem:
            raise problem[0]
        return np.concatenate(out)

    def test_speaks(self):
        self.assertAlmostEqual(len(self.say(self.speech.Speaker("Meera"), "Hello")) / SR, 0.4, delta=0.01)

    def test_a_codec_error_is_reported_and_the_next_text_is_spoken(self):
        speaker = self.speech.Speaker("Meera")
        for fail_at in ("reset", 1, 5):           # before the start, the first frames, and the very last ones
            with self.subTest(fail_at=fail_at):
                speaker.engine.fail_at = fail_at
                with self.assertRaisesRegex(RuntimeError, "codec"):
                    self.say(speaker, f"Broken {fail_at}")
                speaker.engine.fail_at = None
                self.assertTrue(len(self.say(speaker, "Fine")))

    def test_short_phrases_are_remembered_with_their_capitals(self):
        speaker = self.speech.Speaker("Meera")
        for text in ("US", "US", "us"):
            self.say(speaker, text)
        self.assertEqual(len(speaker.engine.asked), 2)

    def test_the_old_voice_stays_when_a_new_one_cannot_be_prepared(self):
        speaker = self.speech.Speaker("Meera")
        speaker.engine.fail_at = "warm"
        with self.assertRaises(RuntimeError):
            speaker.set_voice("Other")
        self.assertEqual(speaker.name, "Meera")

    def test_a_damaged_bank_is_not_taken_for_a_loaded_voice(self):
        speaker = self.speech.Speaker("Meera")
        (self.bank / "Other.npz").write_bytes(b"damaged")
        for _ in range(2):
            with self.assertRaises(Exception):
                speaker.set_voice("Other")
            self.assertEqual(speaker.name, "Meera")

    def test_a_damaged_voice_file_is_made_again(self):
        speaker = self.speech.Speaker("Meera")
        saved = self.speech.saved_voice("Meera")
        self.real_voice(speaker, "Meera")
        whole = saved.read_bytes()
        for damaged in (b"", b"damaged", whole[:len(whole) // 2]):
            with self.subTest(size=len(damaged)):
                saved.write_bytes(damaged)
                self.assertEqual(self.real_voice(speaker, "Meera")[1].shape, (2, 16))
                self.assertEqual(saved.read_bytes()[:2], b"PK")
        self.assertEqual(speaker.engine.asked, ["voice"] * 4)
        self.real_voice(speaker, "Meera")
        self.assertEqual(len(speaker.engine.asked), 4)

    def test_speaks_from_a_disk_that_cannot_be_written(self):
        with mock.patch.object(Path, "write_text", side_effect=PermissionError):
            self.assertTrue(len(self.say(self.speech.Speaker("Meera"), "Hello")))

    def test_a_senseless_thread_count_is_not_used(self):
        self.speech.Speaker("Meera")
        saved = self.bank / "threads.json"
        good = saved.read_text()
        for bad in ('"three"', "0", "-2", "true", "9999"):
            with self.subTest(bad=bad):
                saved.write_text(good.replace(": 3", f": {bad}"))
                self.assertIsNone(self.speech.Speaker("Meera").engine.given)

    def test_a_damaged_thread_file_is_replaced(self):
        (self.bank / "threads.json").write_text('{"Intel')
        self.speech.Speaker("Meera")
        self.assertEqual(self.speech.Speaker("Meera").engine.given, 3)


if __name__ == "__main__":
    unittest.main()
