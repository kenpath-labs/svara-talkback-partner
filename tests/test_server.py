"""The speech process, with a pretend voice in place of the model, so these run without the model files."""
import io
import json
from pathlib import Path
import queue
import struct
import sys
import tempfile
import textwrap
import types
import unittest
from unittest import mock

import numpy as np

from svara_reader import server
from svara_reader.audio import SR

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "nvda_addon" / "synthDrivers"))
import _svara_process as process  # noqa: E402  (knows nothing about NVDA, so it can be tested alone)


class Stopped(Exception):
    pass


class PretendSpeaker:
    """Every letter lasts 10 ms."""
    name = "Meera"
    pace = None

    def __init__(self):
        self.said = []

    def set_voice(self, name):
        if name == "Missing":
            raise FileNotFoundError
        self.name = name

    def language(self, text, requested):
        return requested

    def say(self, text, emit, stopped, requested=None, speed=1.0):
        if text == "broken":
            raise ValueError("private words from the screen")
        self.said.append(text)
        emit(np.full(len(text) * SR // 100, 0.5, np.float32))


def messages(data):
    out, at = [], 0
    while at < len(data):
        kind, request, size = struct.unpack_from("<cII", data, at)
        out.append((kind, request, data[at + 9: at + 9 + size]))
        at += 9 + size
    return out


def run(*jobs):
    """Everything the process answers to `jobs`."""
    sink, speaker = io.BytesIO(), PretendSpeaker()
    stand_in = types.SimpleNamespace(LANGUAGES={"en": "english"}, Stopped=Stopped, Speaker=lambda *a: speaker)
    source = [json.dumps(j).encode() for j in jobs]
    s = server.Server(source, sink)
    s.listen = lambda: [s.jobs.put(json.loads(line)) for line in source] and s.jobs.put(None)
    with mock.patch.dict(sys.modules, {"svara_reader.speech": stand_in}):
        s.run("Meera", None)
    return messages(sink.getvalue()), speaker


class Speaking(unittest.TestCase):
    def test_audio_then_done(self):
        got, _ = run({"id": 1, "items": [{"text": "Hello there"}]})
        self.assertEqual([k for k, *_ in got], [b"R", b"A", b"D"])
        self.assertEqual(len(got[1][2]), len("Hello there") * SR // 100 * 2)

    def test_volume(self):
        got, _ = run({"id": 1, "items": [{"text": "Hello"}], "volume": 0.5})
        self.assertAlmostEqual(np.frombuffer(got[1][2], "<i2").max(), 0.25 * 32767, delta=2)

    def test_marks_come_in_order_with_the_audio(self):
        got, _ = run({"id": 4, "items": [{"text": "One"}, {"index": 7}, {"text": "Two"}]})
        self.assertEqual([k for k, *_ in got], [b"R", b"A", b"I", b"A", b"D"])
        self.assertEqual(struct.unpack("<I", got[2][2])[0], 7)

    def test_spelling(self):
        _, speaker = run({"id": 1, "items": [{"text": "ab", "spell": True}]})
        self.assertEqual(speaker.said, ["ay", "bee"])

    def test_an_error_is_reported_without_the_text_and_the_next_request_is_spoken(self):
        got, _ = run({"id": 1, "items": [{"text": "broken"}]}, {"id": 2, "items": [{"text": "fine"}]})
        self.assertEqual([(k, r) for k, r, _ in got], [(b"R", 0), (b"E", 1), (b"D", 1), (b"A", 2), (b"D", 2)])
        self.assertIn(b"ValueError", got[1][2])
        self.assertNotIn(b"private", got[1][2])

    def test_a_voice_that_cannot_load_leaves_the_old_one(self):
        got, speaker = run({"voice": "Missing"})
        self.assertEqual([k for k, *_ in got], [b"R", b"E", b"V"])
        self.assertEqual(got[-1], (b"V", 0, b"Meera"))
        got, speaker = run({"voice": "Other", "change": 3})
        self.assertEqual(got, [(b"R", 0, b""), (b"V", 3, b"Other")])

    def test_a_stopped_request_says_nothing(self):
        sink = io.BytesIO()
        s = server.Server([], sink)
        s.stopped = 1
        with mock.patch.dict(sys.modules, {"svara_reader.speech": types.SimpleNamespace(LANGUAGES={}, Stopped=Stopped)}):
            s.speak(PretendSpeaker(), {"id": 1, "items": [{"text": "Hello"}]})
        self.assertEqual(sink.getvalue(), b"")

    def test_stop_during_spelling_skips_the_remaining_letters(self):
        s = server.Server([], io.BytesIO())
        speaker = PretendSpeaker()

        def cancel(*args, **kwargs):
            s.stopped = 1

        speaker.say = mock.Mock(side_effect=cancel)
        with mock.patch.dict(sys.modules, {"svara_reader.speech": types.SimpleNamespace(LANGUAGES={}, Stopped=Stopped)}):
            s.speak(speaker, {"id": 1, "items": [{"text": "abc", "spell": True}]})
        speaker.say.assert_called_once()
        self.assertEqual(s.sink.getvalue(), b"")


class StartingSooner(unittest.TestCase):
    def gap(self, length, pace, guess, speed=1.0):
        """Seconds of silence inside a line that arrives in the real parts, and how much was made when it started."""
        made, clock, heard_until, begun, silence = 0, 0, 0, None, 0
        for frames in (2, 2, 2, *[4] * 200):
            part = min(frames * 0.08 / speed, length - made)
            made, clock = made + part, clock + part / pace
            complete = made >= length - 1e-9
            if begun is None:
                if complete or server.can_start(made, guess, pace, server.DELIVERY / speed):
                    begun, heard_until = made, clock + made
            else:
                silence += max(0, clock - heard_until)
                heard_until = max(heard_until, clock) + part
            if complete:
                return round(silence, 6), begun

    def test_no_gap_when_the_length_is_guessed_right_or_too_long(self):
        for pace in (0.4, 0.6, 0.8, 1.2):
            for length in (0.8, 1.5, 3.0, 6.0):
                for guess in (length, length * 1.4):
                    for speed in (0.5, 1.0, 2.0):
                        with self.subTest(pace=pace, length=length, guess=guess, speed=speed):
                            self.assertEqual(self.gap(length, pace, guess, speed)[0], 0)

    def test_starts_well_before_the_end_and_later_on_a_slower_computer(self):
        self.assertLess(self.gap(3.0, 0.8, 3.0)[1], 1.5)
        self.assertGreater(self.gap(3.0, 0.4, 3.0)[1], 1.8)

    def test_sentence_endings_allow_time_for_a_pause(self):
        for ending in "!?॥":
            self.assertEqual(server.longest("Hello" + ending), server.longest("Hello."))

    def test_waits_for_everything_when_the_pace_is_not_known(self):
        self.assertFalse(server.can_start(5, 6, None))

    def test_a_line_is_sent_in_parts_and_complete(self):
        class InParts(PretendSpeaker):
            pace = 0.8

            def say(self, text, emit, stopped, requested=None, speed=1.0):
                for _ in range(10):
                    emit(np.full(SR // 5, 0.5, np.float32))
        for pace, parts in ((0.8, 2), (None, 1)):
            with self.subTest(pace=pace), mock.patch.object(InParts, "pace", pace), \
                    mock.patch(f"{__name__}.PretendSpeaker", InParts):
                got, _ = run({"id": 1, "items": [{"text": "Please send the report"}, {"index": 3}]})
                sound = [data for kind, _, data in got if kind == b"A"]
                if parts == 1:
                    self.assertEqual(len(sound), 1)
                else:
                    self.assertGreater(len(sound), 1)
                self.assertEqual(sum(map(len, sound)), 2 * SR * 2)
                self.assertEqual([k for k, *_ in got][-2:], [b"I", b"D"])


class LastPause(unittest.TestCase):
    def test_finds_the_last_pause(self):
        loud, quiet = np.full(SR, 0.5, np.float32), np.zeros(SR // 5, np.float32)
        cut = server.last_pause(np.concatenate([loud, quiet, loud, quiet, loud]))
        self.assertAlmostEqual(cut, 2 * SR + SR // 5 + SR // 10, delta=SR // 50)

    def test_no_pause(self):
        self.assertEqual(server.last_pause(np.full(SR, 0.5, np.float32)), 0)


class Process(unittest.TestCase):
    def test_messages_arrive_and_the_end_is_noticed_once(self):
        with tempfile.TemporaryDirectory() as folder:
            package = Path(folder, "svara_reader")
            package.mkdir()
            (package / "__init__.py").touch()
            (package / "server.py").write_text(textwrap.dedent("""
                import struct, sys
                sys.stdout.buffer.write(struct.pack("<cII", b"R", 0, 0)); sys.stdout.buffer.flush()
                line = sys.stdin.buffer.readline()
                sys.stdout.buffer.write(struct.pack("<cII", b"A", 5, len(line)) + line)
                sys.stdout.buffer.write(struct.pack("<cII", b"A", 5, 4) + b"x")
            """))
            got = queue.Queue()
            p = process.SvaraProcess(sys.executable, folder, "Meera", str(Path(folder, "log")), lambda *m: got.put(m))
            self.assertEqual(got.get(timeout=20)[0], process.READY)
            self.assertTrue(p.send({"id": 5}))
            self.assertEqual(got.get(timeout=20), (process.AUDIO, 5, b'{"id": 5}\n'))
            self.assertEqual(got.get(timeout=20), (process.GONE, 0, b""))
            p._process.wait(20)
            self.assertTrue(got.empty())
            p.close()
            p._process.stdout.close()


if __name__ == "__main__":
    unittest.main()
