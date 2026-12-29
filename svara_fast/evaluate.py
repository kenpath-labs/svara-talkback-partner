"""How far the 4-bit graphs drift from the released 8-bit weights, on sentences not used for calibration.

    uv run -m svara_fast.evaluate reference   # speak the test sentences with the 8-bit weights
    uv run -m svara_fast.evaluate fast        # replay them through the 4-bit graphs and compare
"""
import json
import sys

import numpy as np

from svara_fast import engine
from svara_fast.convert import WORK

import bench  # noqa: E402  (importable once svara_fast.engine has added the release code to the path)

TEST = [x for x in bench.LINES if x[0] in ("en_short", "hi_short", "kn_long", "hi_long")]


def probs(logits, temperature):
    """The sampler's distribution: top-50 of the reference scores at its temperature."""
    x = logits.astype(np.float64) / temperature
    return np.exp(x - np.logaddexp.reduce(x, -1, keepdims=True))


def divergence(ref, new, temperature):
    """Jensen-Shannon divergence over the reference's top 50 choices, and how often the top choice agrees."""
    top = np.argsort(-ref, -1)[:, :50]
    p, q = (probs(np.take_along_axis(x, top, -1), temperature) for x in (ref, new))
    m = (p + q) / 2
    kl = lambda a: (a * np.log(np.maximum(a, 1e-30) / m)).sum(-1)  # noqa: E731
    return float(((kl(p) + kl(q)) / 2).mean()), float((ref.argmax(-1) == new.argmax(-1)).mean())


def replay(eng, frames, voice):
    """Teacher-forced talker and predictor scores for fixed frames."""
    c0, sub = {}, {}
    for cid, lang, text in TEST:
        logs, original = [], eng.predict_sub

        def keep(*a, **k):
            codes, logits = original(*a, **k)
            logs.append(np.stack(logits))
            return codes, logits
        eng.predict_sub = keep
        ev = {}
        eng._pcache.clear()
        eng.frames(text, lang, *voice, events=ev, force=frames[cid])
        eng.predict_sub = original
        c0[cid], sub[cid] = np.stack(ev["c0_logits"]), np.concatenate(logs)
    return c0, sub


def main(which):
    ref_clip = (engine.RELEASE.parent / "reference.wav").read_bytes()
    path = WORK / "evaluation.npz"
    if which == "reference":
        eng = engine.Engine(WORK / "talker8.onnx", WORK / "predictor8.onnx", threads=4, codec_threads=1)
        voice = eng.voice(ref_clip)
        frames = {c: eng.frames(t, lang, *voice, seed=7) for c, lang, t in TEST}
        c0, sub = replay(eng, frames, voice)
        np.savez(path, **{f"frames_{c}": f for c, f in frames.items()}, **{f"c0_{c}": v for c, v in c0.items()},
                 **{f"sub_{c}": v for c, v in sub.items()})
        return
    eng = engine.Engine(*sys.argv[2:4], threads=4, codec_threads=1) if len(sys.argv) > 3 else engine.Engine(threads=4, codec_threads=1)
    ref = np.load(path)
    voice = eng.voice(ref_clip)
    c0, sub = replay(eng, {c: ref[f"frames_{c}"] for c, *_ in TEST}, voice)
    out = {}
    eos = eng.ids.codec_eos
    for name, new, temperature in (("talker", c0, 0.8), ("predictor", sub, 0.9)):
        key = {"talker": "c0", "predictor": "sub"}[name]
        a, b = (np.concatenate([x[c] for c, *_ in TEST]) for x in ({c: ref[f"{key}_{c}"] for c, *_ in TEST}, new))
        js, top1 = divergence(a, b, temperature)
        out[name] = dict(js_divergence=round(js, 5), same_top_choice=round(top1, 3))
    ends = [(int(ref[f"c0_{c}"][-1].argmax() == eos), int(c0[c][-1].argmax() == eos)) for c, *_ in TEST]
    out["ends_at_the_right_frame"] = dict(reference=sum(a for a, _ in ends), fast=sum(b for _, b in ends), of=len(ends))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
