"""Get the voice model from its private Hugging Face repository (about 1.6 GB). Run it again to continue or to check it.

    uv run -m svara_fast.download

It needs a token that can read the repository: HF_TOKEN in the environment or in a file named .env, see .env.example.
"""
import hashlib
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.parse
import urllib.request

REPO = "kenpath/svara-turbo-quants-onnx-int4"
# One exact version: the download holds code that runs, so a later change there must not arrive unnoticed.
REVISION = "9ec7735f247471331007e96d8eb968f11f7282c0"
SITE = "https://huggingface.co"
ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "models" / "svara-turbo-quants"
PIECE = 2**20


def find_token(environment=os.environ, folders=(ROOT, ROOT.parent)):
    """The token from the environment, or from .env in the project folder or the folder it is in."""
    found = environment.get("HF_TOKEN", "").strip()
    for folder in folders:
        if not found and (folder / ".env").is_file():
            for line in (folder / ".env").read_text("utf-8-sig").splitlines():
                name, _, value = line.partition("=")
                if name.strip() == "HF_TOKEN":
                    found = value.strip().strip("\"'")
    if not found:
        raise SystemExit("There is no token. Copy .env.example to .env and put your Hugging Face token in it.")
    return found if found.startswith("hf_") else f"hf_{found}"       # easily lost when copying


def ask(url, token, start=0):
    request = urllib.request.Request(url)
    request.add_unredirected_header("Authorization", f"Bearer {token}")      # not for the server that holds the big files
    if start:
        request.add_header("Range", f"bytes={start}-")
    try:
        return urllib.request.urlopen(request, timeout=60)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            raise SystemExit(f"Hugging Face refused ({e.code}). Can this token read {REPO}?") from None
        raise


def is_right(path, file):
    """Whether the file on disk is exactly the one in the repository."""
    if not path.is_file() or path.stat().st_size != file["size"]:
        return False
    large = "lfs" in file
    check = hashlib.sha256() if large else hashlib.sha1(f"blob {file['size']}\0".encode())
    with open(path, "rb") as f:
        while piece := f.read(PIECE):
            check.update(piece)
    return check.hexdigest() == (file["lfs"]["oid"] if large else file["oid"])


def fetch(file, token, target):
    path = (target / file["path"]).resolve()
    if not path.is_relative_to(target.resolve()):
        raise SystemExit(f"Refused a file outside the model folder: {file['path']}")
    if is_right(path, file):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    if is_right(part, file):
        part.replace(path)
        return True
    have = part.stat().st_size if part.exists() else 0
    if have >= file["size"]:
        have = 0
    with ask(f"{SITE}/{REPO}/resolve/{REVISION}/{urllib.parse.quote(file['path'])}", token, have) as source, \
            open(part, "ab" if have and source.status == 206 else "wb") as out:
        while piece := source.read(PIECE):
            out.write(piece)
    if not is_right(part, file):
        if part.stat().st_size >= file["size"]:
            part.unlink()
        raise SystemExit(f"{file['path']} did not arrive whole. Run this again to continue.")
    part.replace(path)
    return True


def main(target=TARGET):
    token = find_token()
    with ask(f"{SITE}/api/models/{REPO}/tree/{REVISION}?recursive=true", token) as answer:
        files = [f for f in json.load(answer) if f["type"] == "file" and not f["path"].startswith(".")]
    total = sum(f["size"] for f in files)
    print(f"{len(files)} files, {total / 1e9:.1f} GB, into {target}", flush=True)
    done = 0
    for file in files:
        new = fetch(file, token, target)
        done += file["size"]
        print(f"{100 * done // total:3}%  {file['path']}{'' if new else '  (already here)'}", flush=True)
    print("The model is complete and checked.")


if __name__ == "__main__":
    try:
        main()
    except (urllib.error.URLError, TimeoutError, ConnectionError, IncompleteRead) as e:
        sys.exit(f"The connection failed ({e}). Run this again to continue.")
