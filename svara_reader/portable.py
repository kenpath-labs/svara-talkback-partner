"""Put a complete Svara TalkBack on a pendrive. It runs on any 64-bit Windows 10 or 11 computer with nothing to install.

    uv run -m svara_reader.portable D:/SvaraTalkBack                 # with the voices that may be given to others
    uv run -m svara_reader.portable D:/SvaraTalkBack --all-voices    # with every voice, for use inside the team only

Build the app first (svara_reader.build). Run this again after a change: settings made on the pendrive are kept.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

import markdown

from svara_fast.engine import FAST, RELEASE, ROOT
from svara_reader.build import APP, SHAREABLE, available, control_app, install
from svara_reader.speech import BANK, VOICES as RECORDINGS, saved_voice

# onnxruntime needs these from Microsoft's Visual C++ runtime, which a new computer may not have. One version for all.
WINDOWS_LIBRARIES = ["msvcp140.dll", "msvcp140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll"]
STAGE = ROOT / "outputs" / "portable"                         # put together here first, on the same disk as the models
PYTHON_EXTRAS = "__pycache__ tcl include libs Scripts test site-packages ensurepip idlelib lib2to3 tkinter turtledemo".split()
ENCODERS = ["e.onnx*", "s.onnx*"]                             # only for adding a voice
PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title><style>
body {{ font: 18px/1.5 "Segoe UI", sans-serif; max-width: 50em; margin: 2em auto; padding: 0 1em }}
table {{ border-collapse: collapse }} td, th {{ border: 1px solid #888; padding: .4em .7em; text-align: left }}
</style></head><body>
{body}
</body></html>
"""
FILES = {
    "1 Start Svara TalkBack.cmd": '@start "" "%~dp0Svara TalkBack Control.exe" start\n',
    "2 Stop Svara TalkBack.cmd": '@start "" "%~dp0Svara TalkBack Control.exe" stop\n',
    "3 Copy practice files to Downloads.cmd": """\
@set "FILES=%~dp0guide\\usecase\\files"
@powershell -NoProfile -Command "$to = Join-Path (New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path 'Practice'; $null = New-Item -ItemType Directory -Force $to; Get-ChildItem $env:FILES | Where-Object { -not (Test-Path -LiteralPath (Join-Path $to $_.Name)) } | Copy-Item -Destination $to -Recurse -ErrorAction Stop; explorer.exe $to"
@if errorlevel 1 pause
""",
    "READ ME FIRST.txt": """\
SVARA TALKBACK ON A PENDRIVE

Works on 64-bit Windows 10 and 11. Nothing to install, and no internet needed for the voice.

1. Close any other screen reader, such as JAWS, NVDA or Narrator.
2. Double-click "1 Start Svara TalkBack". A Windows voice speaks at first. Svara takes over when it has loaded,
   which takes longer the first time on each computer.
3. To practise, double-click "3 Copy practice files to Downloads", then open guide\\usecase\\README.html.
   Files already there are kept. For fresh ones, delete the Practice folder in Downloads first.
4. To turn it off, press Caps Lock+Q, then Enter. Or double-click "2 Stop Svara TalkBack".

Turn Svara TalkBack off before you take the pendrive out. The voice runs from it.

FASTER, WITHOUT THE PENDRIVE
Copy this whole Svara TalkBack folder to the computer, for example to the desktop, and start it from there.
It needs about 2 GB of space.

IF IT DOES NOT START
- "Windows protected your PC": choose More info, then Run anyway.
- Some office computers do not allow programs from a pendrive. Copy the folder to the computer, or ask its administrator.

All the keys: guide\\README.html
The voice model is private. Do not give this folder to other people without asking Kenpath.
""",
}


def mirror(source, target, *extra):
    """Copy what changed and remove what is gone. Much faster than copying a pendrive full of small files again."""
    done = subprocess.run(["robocopy", source, target, "/MIR", "/FFT", "/MT:8", "/R:2", "/W:2", "/NFL", "/NDL", "/NP", *extra],
                          capture_output=True, text=True, errors="replace")
    if done.returncode >= 8:                                  # below 8 robocopy means success
        raise SystemExit(f"Could not copy to {target}:\n{done.stdout}")


def left_out(voices):
    """File names that belong to the other voices: recordings, typed letters and saved details."""
    keep = {name for voice in voices for name in (f"{voice}.wav", f"{voice}.npz", saved_voice(voice).name)}
    return [path.name for path in (*RECORDINGS.glob("*.wav"), *BANK.glob("*.npz")) if path.name not in keep]


def copy_engine(engine, voices):
    leave_out = shutil.ignore_patterns("__pycache__", "threads.json", *ENCODERS, *left_out(voices))
    for folder in ("svara_fast", "svara_reader"):
        shutil.copytree(ROOT / folder, engine / folder, ignore=leave_out)
    for folder in (FAST, BANK, RELEASE / "code", RELEASE / "common"):      # linked: they are large and nothing here writes to them
        shutil.copytree(folder, engine / folder.relative_to(ROOT), ignore=leave_out, copy_function=os.link)


def copy_python(python):
    shutil.copytree(sys.base_prefix, python, ignore=shutil.ignore_patterns(*PYTHON_EXTRAS))
    needs = subprocess.run(["uv", "export", "--frozen", "--no-dev", "--no-emit-project"],
                           cwd=ROOT, check=True, capture_output=True, text=True, encoding="utf-8").stdout
    subprocess.run(["uv", "pip", "install", "--python", python / "python.exe", "--break-system-packages", "--no-deps", "-r", "-"],
                   input=needs, check=True, text=True, encoding="utf-8")
    for name in WINDOWS_LIBRARIES:
        shutil.copy2(Path(os.environ["SystemRoot"]) / "System32" / name, python)
    subprocess.run([python / "python.exe", "-m", "compileall", "-q", "-j", "4", "--invalidation-mode", "unchecked-hash", python.parent],
                   check=True)
    for compiled in python.parent.rglob("*.pyc"):             # dated like its source, so that mirror() sees no change
        made = (compiled.parent.parent / f"{compiled.name.partition('.')[0]}.py").stat()
        os.utime(compiled, ns=(made.st_atime_ns, made.st_mtime_ns))


def write_guide(guide):
    shutil.copytree(ROOT / "usecase", guide / "usecase", ignore=shutil.ignore_patterns("*.md"))
    for page in [ROOT / "README.md", *(ROOT / "usecase").glob("*.md")]:
        text = page.read_text(encoding="utf-8")
        body = markdown.markdown(text, extensions=["tables", "fenced_code", "toc", "sane_lists"]).replace(".md", ".html")
        title = text.partition("\n")[0].lstrip("# ")
        (guide / page.relative_to(ROOT)).with_suffix(".html").write_text(PAGE.format(title=title, body=body), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path, help="a new folder on the pendrive, or a Svara TalkBack made by this script")
    ap.add_argument("--all-voices", action="store_true", help="also the voices that may not be given to others")
    a = ap.parse_args()
    app = a.folder.absolute()
    voices = {name: label for name, label in available().items() if a.all_voices or name in SHAREABLE}
    if not voices:
        ap.error(f"no recording of a voice that may be shared ({', '.join(sorted(SHAREABLE))}). For use inside the team, add --all-voices")
    program, engine = app / "program", app / "engine"
    if app.exists() and any(app.iterdir()) and not all((app / name).exists() for name in FILES):
        ap.error(f"{app} already holds something else")
    if not (APP / "program" / "nvda.exe").exists():
        ap.error("build the app first: uv run -m svara_reader.build")
    if missing := [name for name in voices if not saved_voice(name).exists()]:
        ap.error(f"use these voices once in Svara TalkBack first: {', '.join(missing)}")
    app.mkdir(parents=True, exist_ok=True)
    for name, text in FILES.items():
        (app / name).write_text(text, encoding="utf-8", newline="\r\n")
    if STAGE.exists():
        shutil.rmtree(STAGE)
    copy_engine(STAGE / "engine", voices)
    copy_python(STAGE / "engine" / "python")
    write_guide(STAGE / "guide")
    for part in ("engine", "guide"):
        mirror(STAGE / part, app / part, "/XF", "threads.json")
    shutil.rmtree(STAGE)
    mirror(APP / "program", program, "/XD", "userConfig")
    (program / "userConfig").mkdir(exist_ok=True)
    drivers = program / "userConfig" / "addons" / "svaraReader" / "synthDrivers"
    install(program, os.path.relpath(engine / "python" / "python.exe", drivers), os.path.relpath(engine, drivers), voices)
    control_app(app, voices)
    print(f"Ready: {app}")


if __name__ == "__main__":
    main()
