"""Record what is said for each typed character, so typing never waits. Everything else is spoken live.

    uv run --with "onnx-asr[cpu,hub]" -m svara_reader.phrases Meera              # everything
    uv run --with "onnx-asr[cpu,hub]" -m svara_reader.phrases Meera "bee" "tab"  # redo some, with more tries

Each take is checked by a recognizer.
"""
import re
import sys

import numpy as np

from svara_reader import text
from svara_reader.speech import BANK, Speaker

SEEDS = (7, 1, 2, 3, 4)
MORE_SEEDS = tuple(range(5, 20))
SPELLINGS = {"aitch": "H", "are": "R"}   # said more clearly


def phrases():
    return list(dict.fromkeys(text.character(c) for c in [*text.LETTERS, *text.SYMBOLS, *"0123456789"]))


def squash(s):
    return re.sub(r"[^a-z]", "", " ".join(text.speakable(w) for w in re.sub(r"[-,.!?]", " ", s.lower()).split()))


def distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1] / max(len(a), 1)


def main(voice, redo=()):
    import onnx_asr
    asr = onnx_asr.load_model("onnx-community/whisper-small", quantization="int8")
    speaker, bank, doubtful = Speaker(voice), {}, []
    speaker.bank.clear()
    if redo:
        with np.load(BANK / f"{voice}.npz") as z:
            bank = {k: z[k] for k in z.files}
    for phrase in redo or phrases():
        takes = []
        for seed in MORE_SEEDS if redo else SEEDS:
            chunks = []
            speaker.memory.items.clear()
            speaker.say(SPELLINGS.get(phrase, phrase), chunks.append, lambda: False, seed=seed)
            wav = np.concatenate(chunks)
            quiet = np.zeros(7200, np.float32)
            heard = asr.recognize(np.concatenate([quiet, wav, quiet]), sample_rate=24000, language="en")
            error = min(distance(squash(p), squash(heard)) for p in (phrase, SPELLINGS.get(phrase, phrase)))
            takes.append((error, len(wav), heard, wav))
            if error == 0 and len(wav) < 24000 * (0.5 + 0.09 * len(phrase)):
                break
        error, _, heard, wav = min(takes, key=lambda t: (round(t[0], 1), t[1]))
        bank[phrase] = (wav * 32767).clip(-32768, 32767).astype(np.int16)
        if error > 0.34:
            doubtful.append(f"{phrase} -> {heard.strip()}")
        elif redo:
            print(f"  fixed: {phrase} ({len(wav) / 24000:.2f} s)")
    BANK.mkdir(parents=True, exist_ok=True)
    np.savez(BANK / f"{voice}.npz", **bank)
    seconds = sum(map(len, bank.values())) / 24000
    print(f"{voice}: {len(bank)} phrases, {seconds:.0f} s of audio, {len(doubtful)} not confirmed by the recognizer:")
    print("  " + "\n  ".join(doubtful))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
