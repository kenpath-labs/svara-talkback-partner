"""Streaming audio shaping: silence trimming, and speed and pitch changes that do not affect each other."""
import numpy as np

SR = 24000


class Trimmer:
    """Drops the silence before speech and shortens the silence after it."""

    def __init__(self, threshold=0.012, tail_ms=60, longest_ms=350):
        self.threshold, self.tail, self.longest = threshold, SR * tail_ms // 1000, SR * longest_ms // 1000
        self.started, self.quiet = False, np.zeros(0, np.float32)

    def push(self, x):
        loud = np.flatnonzero(np.abs(x) > self.threshold)
        if not len(loud):
            if self.started:
                self.quiet = np.concatenate([self.quiet, x])[: self.longest]
            return np.zeros(0, np.float32)
        first = 0 if self.started else max(0, loud[0] - SR // 200)
        self.started, end = True, loud[-1] + 1
        out = np.concatenate([self.quiet, x[first:end]])
        self.quiet = x[end:][: self.longest]
        return out

    def finish(self):
        return self.quiet[: self.tail]


class Shaper:
    """Changes speed (WSOLA time stretching) and pitch (stretching plus resampling) of a stream."""

    WINDOW, HOP, SEARCH = 960, 480, 240

    def __init__(self, speed=1.0, pitch=1.0):
        self.stretch, self.pitch = speed / pitch, pitch
        self.plain = abs(speed - 1) < 0.01 and abs(pitch - 1) < 0.01
        self.fade = np.hanning(self.WINDOW + 1)[: self.WINDOW].astype(np.float32)
        self.x = np.zeros(self.SEARCH, np.float32)     # room to search left of the first window
        self.at, self.follow = float(self.SEARCH), self.SEARCH
        self.overlap = np.zeros(self.HOP, np.float32)
        self.first, self.phase, self.last = True, 0.0, 0.0

    def push(self, x):
        if self.plain:
            return x
        self.x = np.concatenate([self.x, x])
        out = []
        while max(int(self.at) + self.SEARCH, self.follow) + self.WINDOW <= len(self.x):
            start = int(self.at)
            if not self.first:                          # line up with how the previous window would continue
                target = self.x[self.follow: self.follow + self.HOP]
                area = self.x[start - self.SEARCH: start + self.SEARCH + self.HOP]
                score = np.correlate(area, target, "valid")
                energy = np.convolve(area ** 2, np.ones(self.HOP, np.float32), "valid")
                start += int(np.argmax(score / np.sqrt(energy + 1e-6))) - self.SEARCH
            w = self.x[start: start + self.WINDOW] * self.fade
            if self.first:
                w[: self.HOP] = self.x[start: start + self.HOP]
            out.append(self.overlap + w[: self.HOP])
            self.overlap, self.follow, self.first = w[self.HOP:].copy(), start + self.HOP, False
            self.at += self.HOP * self.stretch
        drop = min(int(self.at) - self.SEARCH, self.follow)
        if drop > 0:
            self.x, self.at, self.follow = self.x[drop:], self.at - drop, self.follow - drop
        return self._resample(np.concatenate(out)) if out else np.zeros(0, np.float32)

    def finish(self):
        if self.plain:
            return np.zeros(0, np.float32)
        tail = self.push(np.zeros(self.WINDOW + 2 * self.SEARCH, np.float32))
        return np.concatenate([tail, self._resample(self.overlap)])

    def _resample(self, y):
        if abs(self.pitch - 1) < 0.01 or not len(y):
            return y
        source = np.concatenate([[self.last], y])
        t = np.arange(self.phase, len(y), self.pitch)
        self.phase, self.last = (t[-1] + self.pitch if len(t) else self.phase) - len(y), y[-1]
        return np.interp(t, np.arange(len(source)), source).astype(np.float32)
