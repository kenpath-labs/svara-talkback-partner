"""Make the graphs in models/svara-fast that Svara TalkBack uses, from the released model.

    uv run -m svara_fast.convert quick       # a minute: the released weights as they are, in faster graphs

Smaller and faster still, best from the released int8 build (GPTQ, calibrated on speech). This is slow:

    uv run -m svara_fast.convert reference   # lossless 8-bit compact graphs, the quality baseline
    uv run -m svara_fast.convert codec       # write the codec with 8-bit MatMul weights
    uv run -m svara_fast.convert calibrate   # speak the calibration sentences and record layer inputs
    uv run -m svara_fast.convert quantize    # make 4-bit candidates with one scale per 64 and per 128 weights
    uv run -m svara_fast.convert install 64 128   # use this talker and predictor candidate
"""
from concurrent.futures import ThreadPoolExecutor
import io
import logging
import sys
import time

import numpy as np
import onnxruntime as ort
import soundfile as sf

from svara_fast import engine, graph, nbits
from svara_fast.calibration_text import LINES

WORK = engine.ROOT / "models" / "svara-work"
KINDS = tuple(graph.KINDS)
BLOCKS = (64, 128)


def load():
    released = [p for build in ("int8", "int4") if (p := graph.RELEASE / build / "talker.onnx").exists()]
    if not released:
        raise SystemExit("There is no model yet: uv run -m svara_fast.download")
    talker, predictor = graph.Release(released[0]), graph.Release(graph.RELEASE / "common" / "predictor.onnx")
    return talker, *graph.talker_weights(talker), *graph.predictor_weights(predictor)


def reference(folder=WORK, mark="8"):
    tpl, tw, th, pw, ph, pn = load()
    graph.build(tpl, folder / f"talker{mark}.onnx", 28, tw, [th])
    graph.build(tpl, folder / f"predictor{mark}.onnx", graph.PREDICTOR_LAYERS, pw, ph, pn)


def quick():
    reference(engine.FAST, "")
    codec()


def shifted(wav_bytes, speed):
    """The reference voice at another pitch and pace, to calibrate on more than one voice."""
    wav, sr = sf.read(io.BytesIO(wav_bytes), dtype="float32", always_2d=True)
    buf = io.BytesIO()
    sf.write(buf, wav, int(sr * speed), format="WAV")
    return buf.getvalue()


def calibrate():
    eng = engine.Engine(WORK / "talker8.onnx", WORK / "predictor8.onnx", threads=4, codec_threads=1, cap=1024)
    ref = (engine.RELEASE.parent / "reference.wav").read_bytes()
    voices = [eng.voice(shifted(ref, s)) for s in (1.0, 0.84, 1.2)]
    runs, t0 = {}, time.time()
    for i, (lang, text) in enumerate(LINES):
        seq, first, xv, rc = [], [], *voices[i % len(voices)]
        step, predict = eng.talker.step, eng.predict_sub

        def record_step(emb):
            seq.append((eng.talker.n, emb[0].astype(np.float32)))
            return step(emb)

        def record_predict(h, c0, *a, **k):
            first.append(h[0].copy())
            return predict(h, c0, *a, **k)
        eng._pcache.clear()
        eng.talker.step, eng.predict_sub = record_step, record_predict
        frames = eng.frames(text, lang, xv, rc, seed=i)
        eng.talker.step, eng.predict_sub = step, predict
        runs[f"emb{i}"] = np.concatenate([e for _, e in seq]).astype(np.float16)
        runs[f"h{i}"], runs[f"frames{i}"] = np.stack(first), frames
        print(f"{i + 1}/{len(LINES)} {lang} {len(frames)} frames, {time.time() - t0:.0f} s", flush=True)
    np.savez(WORK / "calibration.npz", **runs)


def predictor_inputs(runs, eng_tables):
    c0_tab, sub_tab = eng_tables
    out = []
    for i in range(len(LINES)):
        for h, f in zip(runs[f"h{i}"], runs[f"frames{i}"]):
            out.append(np.concatenate([h[None], c0_tab[f[0]][None], np.stack([sub_tab[g][f[g + 1]] for g in range(14)])]))
    return out


def hessians(tpl, layers, weights, heads, norms, sequences, group):
    """Sum of x^T x for the input of every weight in the layers of `group`."""
    names = {(l, k): n.input[0] for n in tpl.model.graph.node if n.op_type == "MatMulNBits"
             for l in group for k in KINDS if f"layers.{l}/{graph.KINDS[k]}/" in n.name}
    path = WORK / "probe.onnx"
    graph.build(tpl, path, layers, weights, heads, norms, extra_outputs=list(names.values()))
    s = ort.InferenceSession(str(path), engine.options(5), providers=engine.CPU)
    empty = {i.name: np.zeros((1, 8, 0, 128), np.float32) for i in s.get_inputs() if i.name.startswith("past")}
    seen = {key: [] for key in names}
    for x in sequences:
        feed = {"inputs_embeds": x[None].astype(np.float32), "attention_mask": np.ones((1, len(x)), np.int64), **empty}
        if len(heads) > 1:
            feed["head"] = np.array(0, np.int64)
        for key, v in zip(names, s.run(list(names.values()), feed)):
            seen[key].append(v.reshape(-1, v.shape[-1]))
    H = {}
    for key in names:
        X = np.concatenate(seen.pop(key))
        H[key] = X.T @ X
    return H


def quantize():
    tpl, tw, th, pw, ph, pn = load()
    runs = np.load(WORK / "calibration.npz")
    tab = np.load(graph.RELEASE / "common" / "tab.npz")
    t0 = time.time()

    def convert(name, layers, weights, heads, norms, sequences, per_pass):
        out = {b: {} for b in BLOCKS}
        for a in range(0, layers, per_pass):
            H = hessians(tpl, layers, weights, heads, norms, sequences, range(a, min(a + per_pass, layers)))

            def one(key):
                W, h = graph.floats(weights[key]), H.pop(key)
                return key, [(*nbits.gptq(W, h, 4, b), 4, b) for b in BLOCKS]
            with ThreadPoolExecutor(3) as pool:
                for key, packed in pool.map(one, list(H)):
                    for b, p in zip(BLOCKS, packed):
                        out[b][key] = p
            print(f"{name}: {min(a + per_pass, layers)} of {layers} layers, {time.time() - t0:.0f} s", flush=True)
        for b in BLOCKS:
            graph.build(tpl, WORK / f"{name}4_{b}.onnx", layers, out[b], heads, norms)
    frames = predictor_inputs(runs, (tab["c0"], tab["sub"]))
    pick = np.random.default_rng(0).permutation(len(frames))[:1000]
    convert("predictor", graph.PREDICTOR_LAYERS, pw, ph, pn, [frames[i] for i in pick], 2)
    convert("talker", 28, tw, [th], None, [runs[f"emb{i}"] for i in range(len(LINES))], 3)
    for p in WORK.glob("probe.onnx*"):
        p.unlink()


def codec():
    import onnx
    from onnxruntime.quantization.matmul_nbits_quantizer import MatMulNBitsQuantizer
    q = MatMulNBitsQuantizer(onnx.load(engine.RELEASE / "common" / "codec.onnx"), bits=8, block_size=32,
                             is_symmetric=True, accuracy_level=4, op_types_to_quantize=("MatMul",))
    logging.disable(logging.INFO)            # it reports every node it leaves alone
    q.process()
    graph.save(q.model.model, engine.FAST / "codec.onnx")


def install(talker_block, predictor_block):
    engine.FAST.mkdir(parents=True, exist_ok=True)
    for name, block in (("talker", talker_block), ("predictor", predictor_block)):
        # Rewritten, not copied: the graph file stores the name of its .data file.
        graph.save(graph.onnx.load(WORK / f"{name}4_{block}.onnx"), engine.FAST / f"{name}.onnx")


if __name__ == "__main__":
    {"quick": quick, "reference": reference, "calibrate": calibrate, "quantize": quantize, "codec": codec,
     "install": install}[sys.argv[1]](*sys.argv[2:])
