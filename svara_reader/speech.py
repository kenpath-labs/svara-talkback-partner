"""Svara as a screen reader voice: starts fast, stops at once, and remembers short phrases."""
from collections import OrderedDict, deque
import hashlib
import json
import os
from pathlib import Path
import platform
import queue
import threading
import time
import zipfile

import numpy as np

from svara_fast import engine
from svara_reader import text as words
from svara_reader.audio import SR, Trimmer

import engine as release  # noqa: E402  (importable once svara_fast.engine has added the release code to the path)

VOICES = Path(__file__).resolve().parent / "voices"
BANK = engine.ROOT / "models" / "svara-reader"
CHUNKS = (2, 2, 2, 4)            # frames per codec call: two frames keep ahead of playback from the start
HOLD = 4800                      # samples ready before the first sound (200 ms): with 80 ms most short phrases stuttered
SECONDS_PER_CHAR, MODEL_SPEED = 0.065, 1.2     # typical speech length, and seconds of speech made per second
SEED = 7                         # fixed, so the same words always sound the same
REMEMBER_CHARS, REMEMBER_BYTES = 48, 96 * 2**20
LANGUAGES = dict(en="english", hi="hindi", kn="kannada", ta="tamil", te="telugu", ml="malayalam", bn="bengali",
                 mr="marathi", gu="gujarati", pa="punjabi", ne="nepali", ur="urdu", sa="sanskrit", kok="konkani")


def saved_voice(name):
    """Where the worked out details of a voice are kept. A new recording gets a new file."""
    recording = (VOICES / f"{Path(name).name}.wav").read_bytes()
    return BANK / f"voice-{hashlib.sha256(recording).hexdigest()[:16]}.npz"


class Stopped(Exception):
    pass


class Memory:
    """Recently spoken short phrases, in RAM only: screen content must never reach the disk."""

    def __init__(self):
        self.items, self.size = OrderedDict(), 0

    def get(self, key):
        if key in self.items:
            self.items.move_to_end(key)
        return self.items.get(key)

    def put(self, key, pcm):
        if key in self.items:
            return
        self.items[key], self.size = pcm, self.size + pcm.nbytes
        while self.size > REMEMBER_BYTES:
            self.size -= self.items.popitem(last=False)[1].nbytes


def prepared_engine(max_threads):
    """The engine, with the thread count timed only the first time on each kind of processor."""
    saved = BANK / "threads.json"
    try:
        known = {k: n for k, n in dict(json.loads(saved.read_text())).items() if type(n) is int and 0 < n <= 64}
    except (OSError, ValueError, TypeError):      # none yet, or cut short when a pendrive was pulled out
        known = {}
    key = f"{platform.processor()}, {os.cpu_count()} threads, limit {max_threads}"
    made = engine.Engine(max_threads=max_threads, threads=known.get(key))
    if key not in known:
        try:
            BANK.mkdir(parents=True, exist_ok=True)
            new = saved.with_suffix(".new")
            new.write_text(json.dumps({**known, key: made.threads}, indent=1))
            new.replace(saved)
        except OSError:                           # a read-only or full disk: it is timed again next time
            pass
    return made


class Speaker:
    def __init__(self, voice, max_threads=None):
        self.engine = prepared_engine(max_threads)
        self.memory, self.bank, self.voices = Memory(), {}, {}
        self.paces, self.pace_now = deque(maxlen=3), None
        self.set_voice(voice)

    @property
    def pace(self):
        """Seconds of speech made per second: the slowest of now and the last few times. None when not known yet."""
        return min([*self.paces, *([self.pace_now] if self.pace_now else [])]) if self.paces else None

    def set_voice(self, name):
        if name not in self.voices:
            voice = self._voice(name)
            saved = BANK / f"{name}.npz"
            if saved.exists():
                with np.load(saved) as z:
                    self.bank.update({(name, None, k): z[k] for k in z.files})
            self.voices[name] = voice
        self.engine.warm(*self.voices[name], None)
        self.name = name                       # only now: if anything above fails, the old voice stays in use
        self.cold = ["hindi", "kannada", "tamil", "telugu", "malayalam", "bengali", "marathi"]

    def _voice(self, name):
        """What the model needs to know about a voice, worked out once per recording."""
        saved = saved_voice(name)
        try:
            with np.load(saved) as z:
                return z["xvec"], z["codes"]
        except (OSError, ValueError, EOFError, KeyError, zipfile.BadZipFile):      # none yet, or damaged
            xvec, codes = self.engine.voice((VOICES / f"{Path(name).name}.wav").read_bytes())
        BANK.mkdir(parents=True, exist_ok=True)
        new = saved.with_suffix(".new.npz")
        np.savez(new, xvec=xvec, codes=codes)
        new.replace(saved)
        return xvec, codes

    def warm_next(self):
        """Prepare one more language while nothing is being spoken. False when all are ready."""
        if self.cold:
            self.engine.warm(*self.voices[self.name], self.cold.pop(0))
        return bool(self.cold)

    def language(self, text, requested):
        """The script decides; `requested` settles which language a shared script is in."""
        found = release.auto_lang(text)
        if found == "hindi" and requested in ("marathi", "nepali", "konkani", "sanskrit"):
            return requested
        return found

    def say(self, text, emit, stopped, requested=None, seed=SEED, speed=1.0):
        """Speak one piece of text, passing float32 audio to emit(). Raises Stopped soon after stopped() turns true.

        `speed` is how fast it will be played: above the model's own speed, more is prepared first to avoid stutter.
        """
        lang = self.language(text, requested)
        key = (self.name, lang, text)
        pcm = self.bank.get((self.name, lang, text.lower())) if seed == SEED else None
        if pcm is None and seed == SEED:
            pcm = self.memory.get(key)
        if pcm is not None:
            emit(pcm.astype(np.float32) / 32768)
            return
        hold = max(HOLD, SECONDS_PER_CHAR * len(text) * (1 - MODEL_SPEED / speed) * SR)
        trim, kept, held = Trimmer(), [], []

        def send(x, last=False):
            kept.append(x)
            held.append(x)
            if last or len(kept) > len(held) or sum(map(len, held)) >= hold:
                emit(np.concatenate(held))
                held.clear()
        self._generate(words.finished(text), lang, lambda x: send(trim.push(x)), stopped, seed)
        send(trim.finish(), last=True)
        if len(text) <= REMEMBER_CHARS and seed == SEED:
            self.memory.put(key, (np.concatenate(kept) * 32767).clip(-32768, 32767).astype(np.int16))

    def _generate(self, text, lang, on_audio, stopped, seed):
        frames, failure = queue.Queue(), []
        limit = 14 + int(2.0 * len(text))        # the model's own cap is 40 frames looser: too long for one word
        count = 0

        class Enough(Exception):
            pass

        self.pace_now = None

        def decode():
            codec, buffered, calls = self.engine.codec, [], 0
            began, made = 0, 0
            while True:
                f = frames.get()
                if stopped():
                    if f is None:
                        return
                    continue
                if f is not None:
                    buffered.append(f)
                if buffered and (f is None or len(buffered) == CHUNKS[min(calls, len(CHUNKS) - 1)]):
                    try:
                        x = codec.push(np.stack(buffered))
                        if calls:              # the time before the first sound says nothing about the pace
                            made += len(x) / SR
                            self.pace_now = made / max(time.perf_counter() - began, 1e-6)
                        else:
                            began = time.perf_counter()
                        on_audio(x)
                    except Exception as e:   # noqa: BLE001 - reported to the caller below
                        failure.append(e)
                        return
                    buffered, calls = [], calls + 1
                if f is None:
                    return

        def on_frame(f):
            nonlocal count
            if stopped():
                raise Stopped
            frames.put(f)
            count += 1
            if count >= limit or failure:
                raise Enough
        self.engine.codec.reset()              # here, so that a failure is reported like any other
        worker = threading.Thread(target=decode, daemon=True)
        worker.start()
        try:
            self.engine.frames(text, lang, *self.voices[self.name], seed=seed, on_frame=on_frame)
        except Enough:
            pass
        finally:
            frames.put(None)
            worker.join()
        if failure:
            raise failure[0]
        if stopped():
            raise Stopped
        if self.pace_now and count > 8:        # shorter than this is too little to judge by
            self.paces.append(self.pace_now)
