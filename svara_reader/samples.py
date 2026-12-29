"""Make the short samples that Svara TalkBack Control plays when a voice is clicked.

    uv run -m svara_reader.samples              # every voice with a recording
    uv run -m svara_reader.samples Meera        # only these
"""
import sys

import numpy as np

from svara_reader.build import SAMPLES, available

LINES = "Hello, I am {}. I can read your screen for you.", "नमस्ते, आज का दिन बहुत अच्छा है।"


def main(names):
    import soundfile as sf
    from svara_reader.speech import SR, Speaker
    if not names:
        raise SystemExit("There are no voices: put a recording in svara_reader/voices first")
    SAMPLES.mkdir(parents=True, exist_ok=True)
    speaker = Speaker(names[0])
    for name in names:
        speaker.set_voice(name)
        parts = []
        for line in LINES:
            speaker.say(line.format(name), parts.append, lambda: False)
            parts.append(np.zeros(int(0.3 * SR), np.float32))
        wav = np.concatenate(parts)
        sf.write(SAMPLES / f"{name}.wav", wav, SR, subtype="PCM_16")
        print(f"{name}: {len(wav) / SR:.1f} s")


if __name__ == "__main__":
    main(sys.argv[1:] or list(available()))
