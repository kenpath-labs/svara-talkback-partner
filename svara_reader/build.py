"""Assemble the Svara TalkBack app: a portable NVDA with the Svara voice, its commands and its settings.

    uv run -m svara_reader.build path/to/nvda_2026.3.3.exe
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

from svara_fast.engine import ROOT

APP = ROOT / "SvaraTalkBack"
ADDON = ROOT / "nvda_addon"
RECORDINGS = ROOT / "svara_reader" / "voices"        # who may have them: see its README
SAMPLES = ROOT / "app" / "samples"                   # made by svara_reader/samples.py
NVDA_SHA256 = "30825468ff67afa161c7be0ba28560faa5a93a16a99f7e374a0f966612aeeb8e"      # 2026.3.3, from its GitHub release
# Meera is the Hindi female speaker of IndicTTS (IIT Madras), from SYSPIN/LIMMITS24_target_speaker_fewshot_samples, CC BY 4.0.
VOICES = dict(Meera="Meera, Indian, calm")
SHAREABLE = {"Meera"}               # may be given to others: see svara_reader/voices/README.md
LANGUAGES = "en_IN en hi_IN kn_IN ta_IN te_IN ml_IN bn_IN mr_IN gu_IN pa_IN ne_NP ur_PK sa_IN kok_IN".split()

SETTINGS = """\
[general]
	language = en
	showWelcomeDialogAtStartup = False
[update]
	autoCheck = False
	startupNotification = False
	askedAllowUsageStats = True
	allowUsageStats = False
[keyboard]
	NVDAModifierKeys = 7
[speech]
	synth = svara
    [[svara]]
        voice = {voice}
        rate = 50
        pitch = 50
        volume = 100
"""
JAWS_KEYS = """\
[globalCommands.GlobalCommands]
    showGui = kb:nvda+j
    toggleVirtualBufferPassThrough = kb:nvda+z
"""


def shortcut(path, target, folder, arguments):
    quote = "'{}'".format
    text = [str(p).replace("'", "''") for p in (path, target, folder, arguments)]
    subprocess.run(["powershell", "-NoProfile", "-Command", (
        f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({quote(text[0])});"
        f"$s.TargetPath = {quote(text[1])}; $s.WorkingDirectory = {quote(text[2])}; $s.Arguments = {quote(text[3])}; $s.Description = 'Svara TalkBack'; $s.Save()")],
        check=True)


def available():
    """The voices that have a recording. Without one a voice cannot be used, so it is not offered."""
    return {name: label for name, label in VOICES.items() if (RECORDINGS / f"{name}.wav").exists()}


def control_app(folder, voices):
    """Compile Svara TalkBack Control, the window with Start, Stop and the voices, into `folder`."""
    subprocess.run([ROOT / "app" / "build.cmd", folder / "Svara TalkBack Control.exe"], check=True)
    samples = folder / "app" / "samples"
    if samples.exists():
        shutil.rmtree(samples)            # must not fail quietly: it can hold voices that may not go along
    samples.mkdir(parents=True)
    for name in voices:
        if (SAMPLES / f"{name}.wav").exists():
            shutil.copy2(SAMPLES / f"{name}.wav", samples)


def install(program, python, root, voices):
    """Put the add-on and first settings into the NVDA in `program`. The voice runs with `python` from the folder `root`."""
    if not voices:
        raise SystemExit(f"There are no voices. Put a recording such as Meera.wav in {RECORDINGS} first: see its README")
    config = program / "userConfig"
    addon = config / "addons" / "svaraReader"
    if addon.exists():
        shutil.rmtree(addon)
    shutil.copytree(ADDON, addon, ignore=shutil.ignore_patterns("__pycache__"))
    setup = dict(python=str(python), root=str(root), voices=voices, languages=LANGUAGES)
    (addon / "synthDrivers" / "_svara.json").write_text(json.dumps(setup, indent=1), encoding="utf-8")
    for name, text in (("nvda.ini", SETTINGS.format(voice=next(iter(voices)))), ("gestures.ini", JAWS_KEYS)):
        if not (config / name).exists():              # keep what the user has changed
            (config / name).write_text(text, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("nvda", type=Path, nargs="?", help="NVDA installer; only needed the first time")
    a = ap.parse_args()
    program = APP / "program"
    if not (program / "nvda.exe").exists():
        if a.nvda is None:
            ap.error("give the NVDA 2026.3.3 installer the first time")
        if hashlib.sha256(a.nvda.read_bytes()).hexdigest() != NVDA_SHA256:
            ap.error("this is not the official NVDA 2026.3.3 installer")
        subprocess.run([a.nvda.resolve(), "--minimal", "--create-portable-silent", f"--portable-path={program}"], check=True, timeout=300)
    install(program, ROOT / ".venv" / "Scripts" / "python.exe", ROOT, available())
    control_app(APP, available())
    shortcut(APP / "Svara TalkBack.lnk", APP / "Svara TalkBack Control.exe", APP, "start")
    print(f"Ready: {APP / 'Svara TalkBack.lnk'}")


if __name__ == "__main__":
    main()
