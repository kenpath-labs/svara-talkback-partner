# Voice recordings

One clean recording of 5 to 30 seconds for each voice, named like the voice: `Meera.wav`.

| Voice | Where the recording comes from | Licence |
| --- | --- | --- |
| Meera | [IndicTTS (IIT Madras), from SYSPIN/LIMMITS24](https://huggingface.co/datasets/SYSPIN/LIMMITS24_target_speaker_fewshot_samples) | CC BY 4.0, with credit |

`app/samples` and `models/svara-reader` hold speech and voice details made from this recording.

Add a voice only with the speaker's documented consent. A pendrive gets only the voices listed in `SHAREABLE` in
`svara_reader/build.py`, unless you ask for all of them.

After replacing a recording, make its samples and typed letters again. Otherwise typing keeps the old voice.
