"""Runs the Svara speech process and carries messages to and from it. Knows nothing about NVDA, so it can be tested alone."""
import json
import os
import struct
import subprocess
import threading

HEADER = struct.Struct("<cII")
READY, AUDIO, INDEX, DONE, ERROR, VOICE, GONE = b"R", b"A", b"I", b"D", b"E", b"V", b"X"


def ownEnvironment():
	"""Without the computer's own Python settings and packages, which could break the voice."""
	kept = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
	return {**kept, "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1"}


class SvaraProcess:
	"""on_message(kind, request, payload) runs on a reader thread. GONE arrives exactly once, when the process ends."""

	def __init__(self, python, root, voice, log_path, on_message):
		self._on_message, self._closing = on_message, False
		with open(log_path, "wb") as log:
			self._process = subprocess.Popen(
				[python, "-m", "svara_reader.server", "--voice", voice],
				cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
				creationflags=subprocess.CREATE_NO_WINDOW, env=ownEnvironment(),
			)
		threading.Thread(target=self._read, name="SvaraProcess", daemon=True).start()

	def send(self, message):
		"""False when the process is gone; GONE follows on the reader thread."""
		try:
			self._process.stdin.write(json.dumps(message).encode() + b"\n")
			self._process.stdin.flush()
			return True
		except (OSError, ValueError):
			return False

	def close(self):
		"""The process ends by itself once its input closes."""
		self._closing = True
		try:
			self._process.stdin.close()
		except OSError:
			pass

	def _read(self):
		out = self._process.stdout
		while len(header := out.read(HEADER.size)) == HEADER.size:
			kind, request, size = HEADER.unpack(header)
			payload = out.read(size)
			if len(payload) != size:
				break
			if not self._closing:
				self._on_message(kind, request, payload)
		if not self._closing:
			self._on_message(GONE, 0, b"")
