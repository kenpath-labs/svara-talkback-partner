"""Svara TalkBack's own commands and name. Covered by the GNU General Public License, like NVDA itself."""
from ctypes import WINFUNCTYPE, c_long, c_wchar_p
import json
from pathlib import Path
import time

import api
import buildVersion
from comtypes import COMError
import config
import controlTypes
import core
import eventHandler
import globalPluginHandler
import gui
import NVDAHelper
import speech
from speech import sayAll
from speech.commands import BaseCallbackCommand, CharacterModeCommand
import synthDriverHandler
import textInfos
import ui
import winUser
import wx
from logHandler import log
from NVDAObjects import NVDAObject
from NVDAObjects.IAccessible import IAccessible
from NVDAObjects.IAccessible.chromium import ChromeVBuf, Document
from NVDAObjects.IAccessible.ia2Web import Ia2Web
from NVDAObjects.window.excel import ExcelCell
from scriptHandler import getCurrentScript, script

from ._howMuch import ALL, ASKED, ERROR_TYPES, LESS, LEVELS, OFFICE_MENU, SETTINGS, WRAPPERS, PageTitle, adviceWanted, cellText, liveTextWanted, namesNothing, withoutClutter
from ._pdf import firstPage, viewer
from ._version import WARNING, outdated

CATEGORY = "Svara TalkBack"
SECTION = "svaraReader"
WEB_WINDOW = "Chrome_RenderWidgetHostHWND"
PLAY_PAUSE, KEY_UP = 0xB3, 2      # the play/pause key of media keyboards, which Windows passes to whatever is playing
config.conf.spec[SECTION] = {"howMuch": f'option("", "{LESS}", "{ASKED}", "{ALL}", default="")'}
# Heading, then (what it does, desktop keys, laptop keys when they differ)
COMMANDS = {
	"Start here": [
		("Stop talking", "Control"),
		("Pause and continue", "Shift"),
		("How much it says: less, only when asked, everything", "Caps Lock+Alt+Q"),
		("This list", "Caps Lock+Alt+H"),
		("Menu and settings", "Caps Lock+J or Caps Lock+N"),
		("Practice: press any key to hear what it does. Same keys to leave", "Caps Lock+1"),
		("Speech off, beeps, on demand, talk", "Caps Lock+S"),
		("Quit", "Caps Lock+Q, then Enter"),
	],
	"Reading": [
		("Read everything from here", "Caps Lock+Down arrow", "Caps Lock+A"),
		("Current line. Twice spells it", "Caps Lock+Up arrow", "Caps Lock+L"),
		("Selected text", "Caps Lock+Shift+Up arrow", "Caps Lock+Shift+S"),
		("Move and read by letter, word, line", "Arrow keys, Control+Left or Right, Up or Down"),
		("Repeat the last thing said", "Caps Lock+X"),
		("Clipboard", "Caps Lock+C"),
		("Play or pause music or video, from any app", "Caps Lock+Alt+P"),
	],
	"Where am I": [
		("Window title", "Caps Lock+T"),
		("Item in focus", "Caps Lock+Tab"),
		("Whole window", "Caps Lock+B"),
		("Status bar", "Caps Lock+End", "Caps Lock+Shift+End"),
		("Time. Twice for the date", "Caps Lock+F12"),
		("Battery", "Caps Lock+Shift+B"),
	],
	"Web pages (add Shift to go backwards)": [
		("Heading, or level 1 to 6", "H, or 1 to 6"),
		("Link, button, edit box", "K, B, E"),
		("Form field, check box, combo box", "F, X, C"),
		("List, list item, table, graphic, landmark", "L, I, T, G, D"),
		("List of all links and headings", "Caps Lock+F7"),
		("Find, find next", "Caps Lock+Control+F, Caps Lock+F3"),
		("Switch between reading the page and typing in it", "Caps Lock+Z or Caps Lock+Space"),
		("Move in a table", "Control+Alt+Arrow keys"),
	],
	"Voice": [
		("Next Svara voice", "Caps Lock+Alt+V"),
		("Choose what to change: voice, rate, pitch, volume", "Caps Lock+Control+Left or Right", "Caps Lock+Shift+Control+Left or Right"),
		("Turn it up or down", "Caps Lock+Control+Up or Down", "Caps Lock+Shift+Control+Up or Down"),
		("Speak typed letters, typed words", "Caps Lock+2, Caps Lock+3"),
		("Read what the mouse points at", "Caps Lock+M"),
	],
}


def commandsPage():
	laptop = config.conf["keyboard"]["keyboardLayout"] == "laptop"
	parts = ["<p>Hold Caps Lock with the other key. The Insert key works too. For capital letters, press Caps Lock twice quickly.</p>"]
	for heading, rows in COMMANDS.items():
		parts.append(f"<h2>{heading}</h2><table><tr><th>What it does</th><th>Keys</th></tr>")
		parts += [f"<tr><td>{what}</td><td>{keys[-1] if laptop else keys[0]}</td></tr>" for what, *keys in rows]
		parts.append("</table>")
	return "".join(parts)


def howMuch():
	return config.conf[SECTION]["howMuch"]


def setHowMuch(level):
	"""Changes NVDA's own settings, so each one can still be changed by itself afterwards."""
	for (*path, name), (less, everything) in SETTINGS.items():
		section = config.conf
		for part in path:
			section = section[part]
		section[name] = everything if level == ALL else less
	config.conf[SECTION]["howMuch"] = level
	followHowMuch()


def followHowMuch():
	"""NVDA forgets the speech mode when it closes, so this also runs at the start."""
	speech.setSpeechMode(speech.SpeechMode.onDemand if howMuch() == ASKED else speech.SpeechMode.talk)


pageTitle = PageTitle()


def isRepeatedTitle(sequence, page):
	if getCurrentScript() or any(isinstance(item, BaseCallbackCommand) for item in sequence):
		return False      # asked for, or part of the page's own text
	text = " ".join(item.strip() for item in sequence if isinstance(item, str))
	return pageTitle.repeats(text, (page.rootNVDAObject.name or "").strip(), time.monotonic())


def tidy(sequence):
	"""Takes decoration out of web text. Documents, sheets and anything being typed in are always read exactly."""
	page = api.getFocusObject().treeInterceptor
	if howMuch() == ALL or not page or page.passThrough:
		pageTitle.forget()
		return sequence
	if isRepeatedTitle(sequence, page):
		return []
	tidied, spelling = [], False
	for item in sequence:
		if isinstance(item, CharacterModeCommand):
			spelling = item.state
		elif isinstance(item, str) and not spelling:
			item = withoutClutter(item)
		tidied.append(item)
	return tidied


@WINFUNCTYPE(c_long, c_wchar_p, c_wchar_p)
def reportLiveText(text, politeness):
	"""Stands in front of NVDA's own function for text that changes by itself on a page."""
	if howMuch() != ALL and not liveTextWanted(text, politeness.lower() == "assertive", api.getFocusObject().appModule.appName):
		return 0
	return NVDAHelper.nvdaControllerInternal_reportLiveRegion(text, politeness)


def useForLiveText(function):
	NVDAHelper._setDllFuncPointer(NVDAHelper.localLib.dll, "_nvdaControllerInternal_reportLiveRegion", function)


class Surroundings(NVDAObject):
	"""Any object. When the focus arrives inside it, NVDA would name every window, page and region around the focus."""
	_saidFor = None

	def _get_description(self):
		description = super().description
		if description and howMuch() != ALL and not adviceWanted(self.role.name, self.name, description, self.windowClassName):
			return ""
		return description

	def reportFocus(self):
		if howMuch() == ALL or not namesNothing(self.role.name, self.name):
			super().reportFocus()

	def event_focusEntered(self):
		if howMuch() != ALL and self.role.name == "TABCONTROL" and self.windowClassName in OFFICE_MENU:
			return      # "Ribbon Tabs tab control expanded", just before "Home tab"
		if howMuch() == ALL or self.role.name not in WRAPPERS:
			super().event_focusEntered()
		elif self == api.getForegroundObject():
			focus = api.getFocusObject()
			if self._saidFor is not focus:      # web pages send this twice for one move of the focus
				self._saidFor = focus
				super().event_focusEntered()


class WebPageText(ChromeVBuf):
	"""The text of a page in Chrome. In a PDF it starts at the first page, not at the toolbar above it."""
	pdfStarted = False

	def pdfStart(self):
		"""The place where the PDF starts, or None when there is no PDF or NVDA has not copied it from Chrome yet."""
		page = firstPage(self.rootNVDAObject)
		try:
			start = self.makeTextInfo(page) if page else None
		except LookupError:
			return None
		if start:
			start.collapse()
		return start

	def _getInitialCaretPos(self):
		start = self.pdfStart()
		self.pdfStarted = start is not None
		return start.bookmark if start else super()._getInitialCaretPos()

	def startPdf(self):
		"""Reads the PDF from its first page. Returns False when it is not there yet."""
		start = self.pdfStart()
		if not start:
			return False
		self.pdfStarted = True
		self.goTo(start)
		if config.conf["virtualBuffers"]["autoSayAllOnPageLoad"]:
			sayAll.SayAllHandler.readText(sayAll.CURSOR.CARET)
		else:
			self.speakLine()
		return True

	def goTo(self, start):
		speech.cancelSpeech()
		self.selection = start

	def speakLine(self):
		line = self.selection.copy()
		line.expand(textInfos.UNIT_LINE)
		line.setEndPoint(self.selection, "startToStart")      # the message before the first page is on the same line
		speech.speakTextInfo(line, unit=textInfos.UNIT_LINE, reason=controlTypes.OutputReason.CARET)

	def script_topOfDocument(self, gesture):
		start = self.pdfStart()
		if not start:
			return super().script_topOfDocument(gesture)
		self.goTo(start)
		self.speakLine()
	script_topOfDocument.__doc__ = ChromeVBuf.script_topOfDocument.__doc__
	script_topOfDocument.resumeSayAllMode = sayAll.CURSOR.CARET


class WebPage(NVDAObject):
	def _get_treeInterceptorClass(self):
		found = super().treeInterceptorClass
		return WebPageText if found is ChromeVBuf else found


def isStandIn(obj):
	"""True for the empty object NVDA gets when it asks for a page in Chrome too early. It keeps it, and then the arrow keys say nothing."""
	return obj.windowClassName == WEB_WINDOW and isinstance(obj, IAccessible) and not isinstance(obj, Ia2Web)


def pickUpPage(window, checks=30):
	"""Starts a PDF at its first page, and puts the real page in place of a stand-in. Returns True if it did either.

	Chrome builds a page bit by bit, and just after Chrome opens NVDA reads it through UI Automation until its own way in is ready.
	Nothing tells when that is done, so this looks again for up to three seconds."""
	page, held = api.getDesktopObject().objectWithFocus(), api.getFocusObject()
	if not page or page.windowHandle != window:
		return False
	pdf = firstPage(page) if isinstance(page, WebPage) else None
	if not isinstance(page, Ia2Web) or viewer(page) and not pdf:
		if checks:
			core.callLater(100, pickUpPage, window, checks - 1)
		return False
	if not pdf and not isStandIn(held):
		return False
	replaced = page.treeInterceptor is None or page.treeInterceptor is not held.treeInterceptor
	if replaced:
		speech.cancelSpeech()
		eventHandler.executeEvent("gainFocus", page)
	text = page.treeInterceptor
	if pdf and isinstance(text, WebPageText) and not text.pdfStarted:
		if text.isReady and text.startPdf():
			return True
		if checks:
			core.callLater(100, pickUpPage, window, checks - 1)
	return replaced


class SheetCell(NVDAObject):
	def _get_name(self):
		return cellText(super()._get_name(), self._formatted)

	def _formatted(self):
		cell = self.excelCellObject
		if cell.Application.WorksheetFunction.IsError(cell):      # comtypes cannot read the value of such a cell
			return ERROR_TYPES.get(int(cell.Worksheet.Evaluate(f"ERROR.TYPE({cell.Address()})")), "error")
		try:
			return cell.Application.WorksheetFunction.Text(cell.Value2, cell.NumberFormatLocal)
		except COMError:
			return cell.Value2


def warnIfOutdated():
	addon = Path(__file__).parent.parent
	drivers = addon / "synthDrivers"
	setup = json.loads((drivers / "_svara.json").read_text(encoding="utf-8"))
	changed = outdated(addon, drivers / setup["root"] / "nvda_addon")
	if changed:
		log.warning(f"Svara TalkBack: not rebuilt since these changed: {', '.join(changed)}")
		ui.message(WARNING)


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	scriptCategory = CATEGORY

	def __init__(self):
		super().__init__()
		if howMuch():
			followHowMuch()
		else:
			setHowMuch(LESS)
		speech.filter_speechSequence.register(tidy)
		useForLiveText(reportLiveText)
		wx.CallAfter(self._showName)
		core.postNvdaStartup.register(warnIfOutdated)

	def terminate(self):
		useForLiveText(NVDAHelper.nvdaControllerInternal_reportLiveRegion)
		core.postNvdaStartup.unregister(warnIfOutdated)
		speech.filter_speechSequence.unregister(tidy)
		super().terminate()

	def chooseNVDAObjectOverlayClasses(self, obj, clsList):
		if ExcelCell in clsList:
			clsList.insert(0, SheetCell)
		if Document in clsList:
			clsList.insert(0, WebPage)
		clsList.insert(0, Surroundings)

	def event_gainFocus(self, obj, nextHandler):
		nextHandler()
		if isStandIn(obj):
			core.callLater(100, pickUpPage, obj.windowHandle)

	def event_liveRegionChange(self, obj, nextHandler):
		if obj.windowClassName != WEB_WINDOW or not pickUpPage(obj.windowHandle):      # "Finished loading PDF"
			nextHandler()

	def _showName(self):
		icon = wx.Icon(gui.ICON_PATH, wx.BITMAP_TYPE_ICO)
		gui.mainFrame.sysTrayIcon.SetIcon(icon, f"{CATEGORY} (based on {buildVersion.name})")

	@script(description="Changes how much is said: less, only when asked, everything", gesture="kb:NVDA+alt+q", speakOnDemand=True)
	def script_howMuch(self, gesture):
		levels = list(LEVELS)
		level = levels[(levels.index(howMuch()) + 1) % len(levels)]
		setHowMuch(level)
		ui.message(LEVELS[level])

	@script(description="Lists the Svara TalkBack commands", gesture="kb:NVDA+alt+h")
	def script_commands(self, gesture):
		ui.browseableMessage(commandsPage(), f"{CATEGORY} commands", isHtml=True, closeButton=True)

	@script(description="Plays or pauses music or video, from any app", gesture="kb:NVDA+alt+p", speakOnDemand=True)
	def script_playPause(self, gesture):
		winUser.keybd_event(PLAY_PAUSE, 0, 0, 0)
		winUser.keybd_event(PLAY_PAUSE, 0, KEY_UP, 0)

	@script(description="Switches to the next Svara voice", gesture="kb:NVDA+alt+v", speakOnDemand=True)
	def script_nextVoice(self, gesture):
		synth = synthDriverHandler.getSynth()
		if synth.name != "svara":
			ui.message("Svara is not the current voice")
			return
		names = list(synth.availableVoices)
		name = names[(names.index(synth.voice) + 1) % len(names)]
		synthDriverHandler.changeVoice(synth, name)
		config.conf["speech"][synth.name]["voice"] = name
		ui.message(synth.availableVoices[name].displayName)
