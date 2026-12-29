"""Faster Svara Turbo engine: compact 4-bit graphs, bounded RAM, and threads tuned to the machine it runs on.

    uv run -m svara_fast.engine --text "नमस्ते, आप कैसे हैं?" --out hello.wav
"""
import argparse
import os
from pathlib import Path
import sys
import time

import numpy as np
import onnxruntime as ort
import psutil

ROOT = Path(__file__).resolve().parent.parent
RELEASE = ROOT / "models" / "svara-turbo-quants" / "onnx"
FAST = ROOT / "models" / "svara-fast"
sys.path.insert(0, str(RELEASE / "code"))
import engine as release  # noqa: E402
import walk  # noqa: E402

CPU = ["CPUExecutionProvider"]


def options(threads):
    so = ort.SessionOptions()
    so.intra_op_num_threads, so.inter_op_num_threads = threads, 1
    # Spin only inside a run, so idle pools never take cores from each other or from other programs.
    so.add_session_config_entry("session.force_spinning_stop", "1")
    return so


class StepGraph:
    """Runs a graph from svara_fast.graph with a KV cache that the graph updates in place."""

    def __init__(self, path, threads, cap):
        self.path, self.cap, self.n = str(path), 0, 0
        self.open(threads)
        meta = {i.name: i.shape for i in self.s.get_inputs()}
        self.has_head = "head" in meta
        self.kv_names = [n.removeprefix("past_key_values.") for n in meta if n.startswith("past_key_values")]
        self.kv_shape = (meta[f"past_key_values.{self.kv_names[0]}"][1], 128)
        self.grow(cap)

    def open(self, threads):
        self.s = None
        self.s = ort.InferenceSession(self.path, options(threads), providers=CPU)
        self.threads = threads

    def grow(self, cap):
        old, used = getattr(self, "kvnp", None), self.cap
        self.kvnp = {k: np.zeros((1, self.kv_shape[0], cap, self.kv_shape[1]), np.float32) for k in self.kv_names}
        for k in self.kv_names if used else ():
            self.kvnp[k][:, :, :used] = old[k]
        self.kv = {k: ort.OrtValue.ortvalue_from_numpy(v) for k, v in self.kvnp.items()}
        self.cap = cap

    def save(self, n):
        return {k: v[:, :, :n].copy() for k, v in self.kvnp.items()}

    def load(self, snap, n):
        for k, v in snap.items():
            self.kvnp[k][:, :, :n] = v
        self.n = n

    def step(self, emb, head=None):
        """emb [1, T, H] -> (logits [V], hidden [1, H]) of the last position."""
        T = emb.shape[1]
        if self.n + T > self.cap:
            self.grow(max(self.n + T, self.cap + 256))
        b = self.s.io_binding()
        b.bind_cpu_input("inputs_embeds", np.ascontiguousarray(emb, np.float32))
        b.bind_cpu_input("attention_mask", np.ones((1, self.n + T), np.int64))
        if self.has_head:
            b.bind_cpu_input("head", np.array(head, np.int64))
        b.bind_output("logits", "cpu")
        b.bind_output("last_hidden", "cpu")
        for k in self.kv_names:
            b.bind_ortvalue_input(f"past_key_values.{k}", self.kv[k])
            b.bind_ortvalue_output(f"present.{k}", self.kv[k])
        self.s.run_with_iobinding(b)
        self.n += T
        logits, hidden = b.get_outputs()[:2]
        return logits.numpy()[0], hidden.numpy()


class Engine(release.Engine):
    """Same voices, prompts, sampling and streaming as the released engine; only the graphs and threads differ.

    talker, predictor: graph paths. threads: LM threads, or None to time a few counts and keep the best.
    max_threads: upper limit for LM + codec threads. Default: all physical cores but one."""

    def __init__(self, talker=FAST / "talker.onnx", predictor=FAST / "predictor.onnx", threads=None, codec_threads=None,
                 max_threads=None, cap=640):
        cores = psutil.cpu_count(logical=False) or os.cpu_count() or 2
        budget = max(1, max_threads or cores - 1)
        # Four cores with hyperthreading: one codec thread held the voice back, so use all 8 logical processors, 4 + 4.
        # Measured on an i3-1125G4 with Windows on Best performance: as fast as 2 + 2 or up to 20% faster, also with other
        # programs running. In the Balanced power mode 2 + 2 was faster.
        split = not max_threads and cores == 4 and os.cpu_count() == 8
        self.codec_threads = codec_threads or (4 if split else 2 if budget >= 5 else 1)
        lm_max = 4 if split else max(1, budget - self.codec_threads)
        # The voice encoders run once per voice, so voice() opens them on demand; keep them out of the base class.
        hidden = {"e.onnx", "s.onnx"}
        opened = walk.os.path.exists
        walk.os.path.exists = lambda p: os.path.basename(p) not in hidden and opened(p)
        try:
            walk.Engine.__init__(self, str(FAST), threads=lm_max, common=str(RELEASE / "common"))
        finally:
            walk.os.path.exists = opened
        self.encoder_threads = lm_max
        self.talker = StepGraph(talker, threads or lm_max, cap)
        self.predictor = StepGraph(predictor, threads or lm_max, 17)
        self.s_text = release._TextTable(str(RELEASE / "common" / "text_table.npz"))
        self.codec = release.StreamCodec(str(FAST / "codec.onnx"), self.codec_threads)
        self.prefix_cache, self._pcache, self._voices = True, {}, {}
        self.tuning = {} if threads else self.tune(lm_max)
        self.threads = self.talker.threads

    def voice(self, audio_bytes, name=None):
        common = RELEASE / "common"
        self.s_enc = ort.InferenceSession(str(common / "e.onnx"), options(self.encoder_threads), providers=CPU)
        self.s_spk = ort.InferenceSession(str(common / "s.onnx"), options(self.encoder_threads), providers=CPU)
        try:
            return super().voice(audio_bytes, name)
        finally:
            self.s_enc = self.s_spk = None

    def frame_ms(self, frames=8):
        """Fastest LM time per frame. Other programs only ever add time, so the minimum ignores their spikes."""
        rng, times = walk._Rng(0), []
        self.talker.n = 64
        for _ in range(frames + 1):
            t = time.perf_counter()
            _, h = self.talker.step(np.zeros((1, 1, 1024), np.float32))
            self.predict_sub(h, 0, rng, 50, 0.9)
            times.append(time.perf_counter() - t)
        self.talker.n = 0
        return 1000 * min(times[1:])

    def tune(self, most):
        """Fewest threads within 5% of the fastest, timed with the codec working alongside as it does while streaming."""
        from threading import Event, Thread
        done = Event()

        def codec_load():
            while not done.is_set():
                self.codec.push(np.zeros((8, 16), np.int64))
        worker = Thread(target=codec_load, daemon=True)
        worker.start()
        ms = {}
        try:
            for t in sorted({most, max(1, most * 3 // 4), max(1, most // 2)}, reverse=True):
                self.talker.open(t)
                self.predictor.open(t)
                ms[t] = round(self.frame_ms(), 1)
        finally:
            done.set()
            worker.join()
            self.codec.reset()
        best = min(t for t, v in ms.items() if v <= 1.05 * min(ms.values()))
        if best != self.talker.threads:
            self.talker.open(best)
            self.predictor.open(best)
        return ms

    def predict_sub(self, h, c0, rng, top_k, temp, force=None):
        """The released predictor's sampler (Gumbel top-k with the same random numbers), one step at a time."""
        u = np.full((15, 50), 0.5) if top_k == 1 else rng.r.random((15, 50))
        gumbel = -np.log(-np.log(np.clip(u.astype(np.float32), 1e-20, 1 - 1e-7)))
        x = np.concatenate([h[:, None], self.c0_tab[c0][None, None]], 1)
        self.predictor.n = 0
        codes, logits = [], []
        for i in range(15):
            lg, _ = self.predictor.step(x, head=i)
            logits.append(lg)
            top = np.argpartition(-lg, 50)[:50]
            top = top[np.argsort(-lg[top], kind="stable")]
            code = int(top[np.argmax(lg[top] / temp + gumbel[i])]) if force is None else int(force[i])
            codes.append(code)
            if i < 14:
                x = self.sub_tab[i][code][None, None]
        return codes, logits


def main():
    import soundfile as sf
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--text", required=True)
    ap.add_argument("--ref", type=Path, default=RELEASE.parent / "reference.wav", help="5-30 s of one clean voice")
    ap.add_argument("--lang", default="auto")
    ap.add_argument("--out", default="out.wav")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--max-threads", type=int, help="most cores to use (default: all physical cores but one)")
    a = ap.parse_args()
    eng = Engine(max_threads=a.max_threads)
    lang = release.auto_lang(a.text) if a.lang == "auto" else a.lang.lower()
    xv, codes = eng.voice(a.ref.read_bytes())
    eng.warm(xv, codes, lang)
    wav, st = eng.stream(a.text, xv, codes, lang=lang, seed=a.seed)
    sf.write(a.out, wav, release.SR)
    print(f"{a.out}: {st['audio_s']} s of audio in {st['wall_s']} s = {st['x_realtime']}x real time, first audio "
          f"{st['first_audio_ms']} ms, threads {eng.threads} + {eng.codec_threads} codec")


if __name__ == "__main__":
    main()
