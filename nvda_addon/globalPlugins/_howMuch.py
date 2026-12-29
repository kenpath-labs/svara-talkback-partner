"""How much Svara TalkBack says. Covered by the GNU General Public License, like NVDA itself."""
import re

LESS, ASKED, ALL = "less", "asked", "all"
# The order the command goes through, and what is said when each one is chosen
LEVELS = {
	LESS: "Says less",
	ASKED: "Speaks only when asked",
	ALL: "Says everything",
}

# NVDA setting: (value for less, value for everything, which is NVDA's own default).
# Only clutter belongs here. Typed letters, pages that read themselves, cell positions, comments, spelling errors, headings, lists, tables and notifications
# are how a blind person knows what is in Word, Excel or a web page, so they stay on.
SETTINGS = {
	("mouse", "enableMouseTracking"): (False, True),
	("speech", "reportNotSupportedLanguage"): ("off", "speech"),
	("presentation", "reportKeyboardShortcuts"): (False, True),
	**{("documentFormatting", name): (False, True) for name in (
		"reportBlockQuotes", "reportClickable", "reportFigures", "reportFrames", "reportGroupings", "reportLandmarks", "reportLinkType",
	)},
}

# Things around the focused item that say nothing useful by themselves (names of NVDA roles)
WRAPPERS = {
	"APPLICATION", "ARTICLE", "BLOCKQUOTE", "DOCUMENT", "FIGURE", "FORM", "FRAME", "INTERNALFRAME", "LANDMARK", "LAYEREDPANE",
	"PANE", "PANEL", "REGION", "ROOTPANE", "SCROLLPANE", "SECTION", "SPLITPANE", "UNKNOWN", "VIEWPORT", "WINDOW",
}

# Apps where an assistant writes live. Each new piece of text would be read over whatever the user is doing.
CHAT_APPS = ("t3 code", "codex", "claude", "chatgpt")
LONGEST_LIVE_TEXT = 150      # "3 results found" and "Message sent" are short; an answer being written is not


def liveTextWanted(text, urgent, app):
	"""Whether to say text that changed by itself on a page."""
	return urgent or (len(text) <= LONGEST_LIVE_TEXT and not app.lower().startswith(CHAT_APPS))


# Controls whose name already says what they do. Word and Excel add whole paragraphs of advice to them.
PRESSED = {"BUTTON", "DROPDOWNBUTTON", "GROUPING", "MENUBUTTON", "MENUITEM", "SPLITBUTTON", "TOGGLEBUTTON"}
LONGEST_ADVICE = 60


# Windows of the menus in Word, Excel and PowerPoint, and of the boxes in them where a font or size is typed
OFFICE_MENU = {"NetUIHWND", "RICHEDIT60W"}


def adviceWanted(role, name, description, window=""):
	if window in OFFICE_MENU:
		return False
	if role not in PRESSED:
		return True
	title = re.sub(r"\s*\(.*\)$", "", description.splitlines()[0]) if name else None      # "Bold (Ctrl+B)", then "Make your text bold."
	return len(description) <= LONGEST_ADVICE and title != name


def namesNothing(role, name):
	"""True for places that have nothing to say about themselves: "unknown", or the inside address of a part of Chrome."""
	return role == "UNKNOWN" and not name or (name or "").startswith("chrome-extension://")


CELL_ERRORS = {
	"#DIV/0!": "error, division by zero", "#N/A": "error, value not available", "#NAME?": "error, unknown name in the formula",
	"#NULL!": "error, the ranges do not meet", "#NUM!": "error, number not possible", "#REF!": "error, a cell in the formula is gone",
	"#SPILL!": "error, no room for the results", "#VALUE!": "error, wrong kind of value",
}


# The numbers Excel's ERROR.TYPE function gives them
ERROR_TYPES = {1: "#NULL!", 2: "#DIV/0!", 3: "#VALUE!", 4: "#REF!", 5: "#NAME?", 6: "#NUM!", 7: "#N/A", 9: "#SPILL!"}


def cellText(shown, value):
	"""What to say for a sheet cell. Excel fills a column that is too narrow with ####, which hides the number; value() has it."""
	if not shown or shown.strip("#"):
		return CELL_ERRORS.get(shown, shown)
	hidden = value()
	return CELL_ERRORS.get(hidden) or f"{hidden}, does not fit in the column"


WEB_ADDRESS = re.compile(r"\b(?:https?://(?:www\.)?|www\.)([\w.-]*\w)(?::\d+)?(?:[/?#][^\s<>\"')\]]*)?")
# Not before an amount: "- ₹500" on a statement is money going out, "> 500" is a comparison
LINE_MARKS = re.compile(r"^[ \t]*(?:#{1,6}|[>*•-])(?![^\S\r\n]*(?:[-+−][^\S\r\n]*)?(?:[₹$€£]|(?:rs|inr)(?![^\W\d_])|\.?\d))[ \t]+", re.MULTILINE | re.IGNORECASE)
RULERS = re.compile(r"([*=~─━═│┃])\1{3,}")
EMPHASIS = re.compile(r"(?<![^\s(\"'\[])(\*{1,3}|`{1,3})(?=\S)(.+?)(?<=\S)\1(?![^\s.,;:!?)\"'\]])")


def withoutClutter(text):
	"""Page `text` without decoration: a web address becomes the site's name, and leftover markup goes."""
	short = WEB_ADDRESS.sub(r"\1", text)
	short = LINE_MARKS.sub("", short)
	short = RULERS.sub(" ", short)
	short = EMPHASIS.sub(r"\2", short)
	if text.strip() and not short.strip():      # never leave someone wondering why nothing was said
		return "separator" if RULERS.search(text) else text
	return short


# What may follow the title when only the title is said again. "Payment failed" on the page "Payment" is news.
AFTER_TITLE = re.compile(r"(?: (?:[-—]|and) .*\b(?:Chrome|Chromium|Edge|Firefox|Brave)\b.*)?(?: (?:document|window|busy|read only))*")


class PageTitle:
	"""Notices when a page's title is about to be said again: by its window, then by the page, then by the page loading."""
	AGAIN = 5            # seconds

	def __init__(self):
		self.forget()

	def forget(self):
		self.said, self.at = None, 0.0

	def repeats(self, text, title, now):
		if not title or not text.startswith(title) or not AFTER_TITLE.fullmatch(text[len(title):]):
			return False
		if title == self.said and now - self.at < self.AGAIN:
			return True
		self.said, self.at = title, now
		return False
