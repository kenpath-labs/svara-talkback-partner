"""Silence trimming, and speed and pitch changes."""
import unittest

import numpy as np

from svara_reader.audio import SR, Shaper, Trimmer


def tone(seconds, hertz=200):
    return (0.5 * np.sin(2 * np.pi * hertz * np.arange(int(seconds * SR)) / SR)).astype(np.float32)


def shaped(x, size=2000, **how):
    shaper = Shaper(**how)
    return np.concatenate([*(shaper.push(x[i: i + size]) for i in range(0, len(x), size)), shaper.finish()])


def pitch(x):
    x = x[SR // 4: -SR // 4]
    return np.argmax(np.abs(np.fft.rfft(x * np.hanning(len(x))))) * SR / len(x)


class Trim(unittest.TestCase):
    def test_silence_around_speech_goes(self):
        trim, quiet = Trimmer(), np.zeros(SR, np.float32)
        out = np.concatenate([trim.push(quiet), trim.push(tone(1)), trim.push(quiet), trim.finish()])
        self.assertAlmostEqual(len(out) / SR, 1.06, delta=0.02)

    def test_pause_between_words_stays(self):
        trim, pause = Trimmer(), np.zeros(SR // 5, np.float32)
        out = np.concatenate([trim.push(tone(0.5)), trim.push(pause), trim.push(tone(0.5)), trim.finish()])
        self.assertAlmostEqual(len(out) / SR, 1.2, delta=0.02)

    def test_only_silence_gives_nothing(self):
        trim = Trimmer()
        self.assertEqual(len(trim.push(np.zeros(SR, np.float32))) + len(trim.finish()), 0)


class Shape(unittest.TestCase):
    def test_unchanged_at_normal_speed_and_pitch(self):
        x = tone(1)
        np.testing.assert_array_equal(shaped(x), x)

    def test_speed_changes_length_and_not_pitch(self):
        for speed in (0.5, 1.5, 3.0):
            with self.subTest(speed=speed):
                out = shaped(tone(4), speed=speed)
                self.assertAlmostEqual(len(out) / SR, 4 / speed, delta=0.15)
                self.assertAlmostEqual(pitch(out), 200, delta=6)

    def test_pitch_changes_pitch_and_not_length(self):
        out = shaped(tone(3), pitch=1.4)
        self.assertAlmostEqual(len(out) / SR, 3, delta=0.15)
        self.assertAlmostEqual(pitch(out), 280, delta=8)


if __name__ == "__main__":
    unittest.main()
