"""Speech process for the screen reader. It talks over stdin and stdout, so nothing listens on the network.

In:  one JSON object per line. {"id", "items", "speed", "volume"} speaks; {"stop": id} drops every request up to
     that id; {"voice": name, "change": n} switches voice. End of input ends the process.
     items: {"text", "lang", "pitch", "spell"}, {"index": n} or {"pause": ms}.
Out: messages of <kind: 1 byte> <request id: uint32> <size: uint32> <payload>.
     R ready, A 16-bit 24 kHz mono audio, I index reached (uint32), D request finished, E error text,
     V the voice in use after change n of voice: the one before, if the change failed. n stands in for the request id.
"""
import argparse
import json
import queue
import struct
import sys
import threading
import traceback

import numpy as np

from svara_reader import text as words
from svara_reader.audio import SR, Shaper

WHOLE_CHARS = 80            # up to this long, text in several parts is made completely first. Longer would mean up to a minute of silence,
PHRASE = 3 * SR             # so it is played in parts of at least this many samples, each ending at a natural pause
IDLE = 20                   # seconds without speech before preparing another language: speech has to wait while that runs
QUIET, STEP, PAUSE = 0.012, SR // 100, 12      # a pause is this many steps of 10 ms below this loudness

SPARE = 0.1                 # seconds by which the end of a line should be made before it is needed
DELIVERY = 0.32             # seconds of speech that arrive at a time: the last of speech.CHUNKS, at 80 ms a frame


def longest(text):
    """Seconds a text can take to say. Rather too long than too short: too short leaves a gap before the last words."""
    return 0.6 + 0.08 * len(text) + 0.25 * sum(text.count(c) for c in ",.;:!?।॥")


def can_start(made, length, pace, delivery=DELIVERY):
    """Whether a line of `length` seconds, of which `made` are ready, can start now and play to its end without a gap."""
    if pace is None or pace <= 0:
        return False
    length = max(length, made + 0.5)         # it is not finished yet, so there is more to come
    next_part = delivery / pace <= made
    return next_part and (length - made + delivery) / pace + SPARE <= length


def last_pause(x):
    """The middle of the last pause in x, or 0 when there is none."""
    steps = len(x) // STEP
    quiet = np.abs(x[: steps * STEP]).reshape(steps, STEP).max(1) < QUIET
    end = steps
    while end >= PAUSE:
        if not quiet[end - 1]:
            end -= 1
            continue
        start = end
        while start and quiet[start - 1]:
            start -= 1
        if end - start >= PAUSE:
            return (start + end) // 2 * STEP
        end = start
    return 0


class Server:
    def __init__(self, source, sink):
        self.source, self.sink, self.jobs, self.stopped = source, sink, queue.Queue(), 0

    def send(self, kind, request=0, payload=b""):
        self.sink.write(kind + struct.pack("<II", request, len(payload)) + payload)
        self.sink.flush()

    def listen(self):
        for line in self.source:
            message = json.loads(line)
            if "stop" in message:
                self.stopped = max(self.stopped, message["stop"])
            else:
                self.jobs.put(message)
        self.stopped = 2**32
        self.jobs.put(None)

    def speak(self, speaker, job):
        from svara_reader.speech import LANGUAGES, Stopped
        request, volume, made, speed = job["id"], job.get("volume", 1.0), [], job.get("speed", 1.0)
        started = False

        def stopped():
            return request <= self.stopped

        def play():
            while made and not stopped():
                kind, content = made.pop(0)
                if kind == b"A":
                    content = (content * volume * 32767).clip(-32768, 32767).astype("<i2").tobytes()
                self.send(kind, request, content)

        def audio(x):
            nonlocal started
            if not len(x) or stopped():
                return
            if made and made[-1][0] == b"A":
                x = np.concatenate([made.pop()[1], x])
            made.append((b"A", x))
            if duration and not started:
                started = can_start(len(x) / SR, duration, (speaker.pace or 0) / speed, DELIVERY / speed)
            if started:
                play()
            elif not whole and len(x) >= PHRASE and (cut := last_pause(x)):
                made[-1] = (b"A", x[:cut])
                play()
                made.append((b"A", x[cut:]))

        def index(n):
            made.append((b"I", struct.pack("<I", n)))
            if started or not whole:
                play()

        if stopped():
            return
        items = words.phrases(job["items"], lambda t, lang: speaker.language(t, LANGUAGES.get((lang or "").split("_")[0])))
        whole = sum(len(item.get("text", "")) for item in items) <= WHOLE_CHARS
        texts = [item["text"] for item in items if "text" in item]
        # One line in one go is the common case. Between several, the model has to start anew, which is hard to foresee.
        duration = 0
        if len(texts) == 1 and not any(item.get("spell") or "pause" in item for item in items) \
                and len(texts[0]) <= words.LONGEST:
            duration = longest(texts[0]) / speed
        try:
            for item in items:
                if stopped():
                    return
                if "index" in item:
                    index(item["index"])
                elif "pause" in item:
                    audio(np.zeros(SR * min(item["pause"], 5000) // 1000, np.float32))
                else:
                    spoken = map(words.character, item["text"]) if item.get("spell") else \
                        words.pieces(item["text"])
                    for piece in spoken:
                        if stopped():
                            return
                        shaper = Shaper(speed, item.get("pitch", 1.0))
                        speaker.say(piece, lambda x, s=shaper: audio(s.push(x)), stopped,
                                    item.get("lang"), speed=speed)
                        audio(shaper.finish())
        except Stopped:
            return
        except Exception:
            play()            # what was made before the error is still worth hearing
            raise
        play()
        if not stopped():
            self.send(b"D", request)

    def run(self, voice, max_threads):
        threading.Thread(target=self.listen, daemon=True).start()
        from svara_reader.speech import Speaker
        speaker = Speaker(voice, max_threads)
        self.send(b"R")
        cold = True
        while True:
            try:
                job = self.jobs.get(timeout=IDLE if cold else None)
            except queue.Empty:
                cold = speaker.warm_next()
                continue
            if job is None:
                return
            try:
                if "voice" in job:
                    speaker.set_voice(job["voice"])
                    self.send(b"V", job.get("change", 0), speaker.name.encode())
                    cold = True
                else:
                    self.speak(speaker, job)
            except Exception as e:   # noqa: BLE001 - one bad request must not silence the screen reader
                where = traceback.extract_tb(e.__traceback__)[-1]
                # Type and place only: the message could quote what was on the screen.
                self.send(b"E", job.get("id", 0), f"{type(e).__name__} at {where.filename}:{where.lineno}".encode())
                if "voice" in job:
                    self.send(b"V", job.get("change", 0), speaker.name.encode())
                else:
                    self.send(b"D", job["id"])


def full_speed():
    """Windows slows down programs without a window to save power, which made speech about four times slower to make."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    class Throttling(ctypes.Structure):
        _fields_ = [("version", wintypes.ULONG), ("control", wintypes.ULONG), ("state", wintypes.ULONG)]
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    off = Throttling(1, 1, 0)          # ProcessPowerThrottling is 4. Without effect on versions of Windows that lack it
    kernel.SetProcessInformation(kernel.GetCurrentProcess(), 4, ctypes.byref(off), ctypes.sizeof(off))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--voice", default="Meera")
    ap.add_argument("--max-threads", type=int)
    a = ap.parse_args()
    full_speed()
    sink, sys.stdout = sys.stdout.buffer, sys.stderr       # stray prints must not corrupt the message stream
    Server(sys.stdin.buffer, sink).run(a.voice, a.max_threads)


if __name__ == "__main__":
    main()
