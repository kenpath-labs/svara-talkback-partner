"""Svara voice for NVDA. Covered by the GNU General Public License, like NVDA itself.

The Windows voice can stand in while the speech process loads or restarts.
"""
from collections import OrderedDict
import json
import os
import queue
import struct
import threading

import config
import nvwave
import queueHandler
import ui
from logHandler import log
from NVDAState import WritePaths
from speech.commands import BreakCommand, CharacterModeCommand, IndexCommand, LangChangeCommand, PitchCommand
from synthDriverHandler import SynthDriver as BaseDriver, VoiceInfo, findAndSetNextSynth, synthDoneSpeaking, synthIndexReached

from ._svara_process import AUDIO, DONE, ERROR, GONE, INDEX, READY, VOICE, SvaraProcess

SETUP = os.path.join(os.path.dirname(__file__), "_svara.json")   # written by svara_reader/build.py
RESTARTS = 3
SR = 24000


def readSetup():
	"""python and root may be relative to this folder, so that Svara TalkBack keeps working under any drive letter."""
	with open(SETUP, encoding="utf-8") as f:
		setup = json.load(f)
	return {**setup, **{k: os.path.normpath(os.path.join(os.path.dirname(SETUP), setup[k])) for k in ("python", "root")}}


class SynthDriver(BaseDriver):
	name = "svara"
	description = "Svara"
	supportedSettings = (BaseDriver.VoiceSetting(), BaseDriver.RateSetting(), BaseDriver.PitchSetting(), BaseDriver.VolumeSetting())
	supportedCommands = {IndexCommand, CharacterModeCommand, LangChangeCommand, BreakCommand, PitchCommand}
	supportedNotifications = {synthIndexReached, synthDoneSpeaking}

	@classmethod
	def check(cls):
		return os.path.isfile(SETUP) and os.path.isfile(readSetup()["python"])

	def __init__(self):
		super().__init__()
		self._setup = readSetup()
		self._voice, self._rate, self._pitch, self._volume = next(iter(self._setup["voices"])), 50, 50, 100
		self._player = nvwave.WavePlayer(
			channels=1, samplesPerSec=SR, bitsPerSample=16, outputDevice=config.conf["audio"]["outputDevice"],
		)
		self._last = self._stopped = 0       # newest request sent, and newest request cancelled
		self._waiting = OrderedDict()        # requests not finished yet, kept so a crash loses no speech
		self._ready, self._ended, self._crashes = False, False, 0
		self._changes = 0
		self._backupBusy = False
		self._backup = self._makeBackup()
		self._messages = queue.Queue()
		self._start()
		threading.Thread(target=self._play, name="SvaraPlayer", daemon=True).start()

	def _makeBackup(self):
		try:
			from synthDrivers.oneCore import SynthDriver as WindowsVoice

			class Backup(WindowsVoice):
				def saveSettings(self):
					"""Its settings follow Svara's, so NVDA must not store them as a second synthesizer."""
			backup = Backup()
		except Exception:
			log.error("Svara: no Windows voice to stand in while loading", exc_info=True)
			return None
		synthIndexReached.register(self._onBackupIndex)
		synthDoneSpeaking.register(self._onBackupDone)
		return backup

	def _start(self):
		self._process = SvaraProcess(
			self._setup["python"], self._setup["root"], self._voice,
			os.path.join(WritePaths.configDir, "svara-process.log"), lambda *message: self._messages.put(message),
		)

	def terminate(self):
		self._ended = True
		synthIndexReached.unregister(self._onBackupIndex)
		synthDoneSpeaking.unregister(self._onBackupDone)
		self._process.close()
		self._messages.put((None, 0, b""))
		self._player.stop()
		if self._backup:
			self._backup.terminate()
		super().terminate()

	# Speaking (main thread)

	def speak(self, speechSequence):
		if self._backup and (not self._ready or self._backupBusy):
			self._backupBusy = True
			self._backup.speak(speechSequence)
			return
		self._last += 1
		self._waiting[self._last] = speechSequence
		self._player.open()
		self._process.send({
			"id": self._last, "items": self._items(speechSequence),
			"speed": 2 ** ((self._rate - 50) / 50) if self._rate < 50 else 3 ** ((self._rate - 50) / 50),
			"volume": self._volume / 100,
		})

	def _items(self, sequence):
		items, lang, spell, pitch = [], None, False, self._pitch
		for item in sequence:
			if isinstance(item, str):
				items.append({"text": item, "lang": lang, "spell": spell, "pitch": 2 ** ((pitch - 50) / 100)})
			elif isinstance(item, IndexCommand):
				items.append({"index": item.index})
			elif isinstance(item, BreakCommand):
				items.append({"pause": item.time})
			elif isinstance(item, CharacterModeCommand):
				spell = item.state
			elif isinstance(item, LangChangeCommand):
				lang = item.lang
			elif isinstance(item, PitchCommand):
				pitch = min(100, max(0, item.newValue))
		return items

	def cancel(self):
		self._stopped = self._last
		self._waiting.clear()
		self._process.send({"stop": self._stopped})
		self._player.stop()
		if self._backupBusy:
			self._backupBusy = False
			self._backup.cancel()

	def pause(self, switch):
		if self._backupBusy:
			self._backup.pause(switch)
		else:
			self._player.pause(switch)

	# Playing (own thread, because feeding the player blocks)

	def _play(self):
		while (message := self._messages.get())[0] is not None:
			try:
				self._handle(*message)
			except Exception:
				log.error("Svara: could not play speech", exc_info=True)

	def _handle(self, kind, request, payload):
		if kind == READY:
			self._ready = True
			log.info("Svara: voice ready")
		elif kind == GONE:
			self._ready = False
			queueHandler.queueFunction(queueHandler.eventQueue, self._recover)
		elif kind == ERROR:
			log.error(f"Svara: {payload.decode()}")
		elif kind == VOICE:
			queueHandler.queueFunction(queueHandler.eventQueue, self._voiceChanged, request, payload.decode())
		elif request <= self._stopped:
			return
		elif kind == AUDIO:
			self._player.feed(payload)
			if request <= self._stopped:       # cancelled while feeding, so this piece must not be heard
				self._player.stop()
		elif kind == INDEX:
			index = struct.unpack("<I", payload)[0]
			self._player.feed(b"", onDone=lambda: self._reached(request, index))
		elif kind == DONE:
			self._crashes = 0
			self._waiting.pop(request, None)
			if not self._waiting:
				self._player.sync()
			if not self._waiting and request > self._stopped:
				self._player.idle()
				synthDoneSpeaking.notify(synth=self)

	def _reached(self, request, index):
		if request > self._stopped:
			synthIndexReached.notify(synth=self, index=index)

	def _voiceChanged(self, change, name):
		"""The speech process says which voice it uses. When the wanted one could not be loaded, that is still the old one."""
		if self._ended or change != self._changes or name == self._voice:
			return
		wanted, self._voice = self._voice, name
		config.conf["speech"][self.name]["voice"] = name
		ui.message(f"{wanted} could not be loaded. The voice is still {name}")

	def _recover(self):
		"""The speech process ended by itself: say what was lost with the Windows voice and start again."""
		if self._ended:
			return
		self._crashes += 1
		log.error(f"Svara: the speech process stopped ({self._crashes} in a row)")
		lost = list(self._waiting.values())
		self._waiting.clear()
		self._stopped = self._last
		self._player.stop()
		if self._backup is None and self._crashes > RESTARTS:
			findAndSetNextSynth(self.name)
			return
		if self._crashes <= RESTARTS:
			self._start()
		for sequence in lost:
			self.speak(sequence)

	# The Windows voice reports as itself; NVDA only listens to the current synthesizer, so pass it on

	def _onBackupIndex(self, synth=None, index=None):
		if synth is self._backup and self._backupBusy:
			synthIndexReached.notify(synth=self, index=index)

	def _onBackupDone(self, synth=None):
		if synth is self._backup and self._backupBusy:
			self._backupBusy = False
			synthDoneSpeaking.notify(synth=self)

	# Settings

	def _getAvailableVoices(self):
		return OrderedDict((name, VoiceInfo(name, label, "en_IN")) for name, label in self._setup["voices"].items())

	def _get_availableLanguages(self):
		return set(self._setup["languages"])

	def _get_voice(self):
		return self._voice

	def _set_voice(self, value):
		if value not in self.availableVoices:
			raise ValueError(f"No such Svara voice: {value}")
		if value != self._voice:
			self._voice = value
			self._changes += 1
			self._process.send({"voice": value, "change": self._changes})

	def _get_rate(self):
		return self._rate

	def _set_rate(self, value):
		self._rate = value
		if self._backup:
			self._backup.rate = value

	def _get_pitch(self):
		return self._pitch

	def _set_pitch(self, value):
		self._pitch = value
		if self._backup:
			self._backup.pitch = value

	def _get_volume(self):
		return self._volume

	def _set_volume(self, value):
		self._volume = value
		if self._backup:
			self._backup.volume = value
