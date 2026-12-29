"""Turn what a screen reader sends into words Svara can speak. The model has no text normalizer of its own."""
import re

from num2words import num2words

LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz", (
    "ay bee see dee ee eff jee aitch eye jay kay ell em en oh pee cue are ess tee you vee double-you ex why zed").split()))
SYMBOLS = {
    " ": "space", "\n": "new line", "\t": "tab", ".": "dot", ",": "comma", "?": "question mark", "!": "exclamation",
    ":": "colon", ";": "semicolon", "'": "apostrophe", '"': "quote", "-": "dash", "_": "underscore", "/": "slash",
    "\\": "backslash", "|": "bar", "@": "at", "#": "hash", "$": "dollar", "₹": "rupee", "%": "percent", "^": "caret",
    "&": "and", "*": "star", "(": "left paren", ")": "right paren", "[": "left bracket", "]": "right bracket",
    "{": "left brace", "}": "right brace", "<": "less than", ">": "greater than", "=": "equals", "+": "plus",
    "~": "tilde", "`": "backtick", "…": "dot dot dot", "•": "bullet", "।": "danda",
}
UNITS = {"%": " percent", "₹": " rupees ", "$": " dollars ", "€": " euros ", "&": " and ", "+": " plus ", "=": " equals ",
         "@": " at ", "#": " hash ", "*": " star ", "/": " slash ", "\\": " backslash ", "_": " ", "~": " ", "^": " ",
         "|": ", ", "•": ", ", "<": " less than ", ">": " greater than "}
NATIVE_DIGITS = {ord(c): str(i % 10) for i, c in enumerate("०१२३४५६७८९೦೧೨೩೪೫೬೭೮೯౦౧౨౩౪౫౬౭౮౯௦௧௨௩௪௫௬௭௮௯০১২৩৪৫৬৭৮৯૦૧૨૩૪૫૬૭૮૯")}
SENTENCE = re.compile(r"(?<=[.!?।॥])\s+")
# 1,50,000 or 150,000 is one number, but 1,2,3 is three
NUMBER = re.compile(r"(?:(?<!\d,)(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?!\d|,\d)|\d+)(?:\.\d+)?")
DATE = re.compile(r"(?<![\d/-])(?:\d{1,2}([-/])\d{1,2}\1(?:\d{4}|\d{2})|\d{4}([-/])\d{1,2}\2\d{1,2})(?![\d/-])")
LONGEST = 220


def _digits(s):
    return " ".join(num2words(int(d), lang="en_IN") for d in s)


def _number(match):
    s = match.group().replace(",", "")
    whole, _, fraction = s.partition(".")
    if len(whole) > 9 or (len(whole) > 1 and whole[0] == "0"):   # phone numbers, codes: digit by digit
        words = _digits(whole)
    else:
        words = num2words(int(whole), lang="en_IN").replace(",", "")
    return f" {words}{' point ' + _digits(fraction) if fraction else ''} "


def character(c):
    """One character, as when typing or spelling."""
    if c.lower() in LETTERS:
        return LETTERS[c.lower()]
    if c.isdecimal():
        return num2words(int(c.translate(NATIVE_DIGITS)), lang="en_IN")
    return SYMBOLS.get(c, c)


def speakable(text):
    """Plain words for `text`, or "" when there is nothing to say."""
    text = text.strip("\r\n") if text.strip() else text[:1]
    if len(text) == 1:
        return character(text)
    text = text.translate(NATIVE_DIGITS)
    text = re.sub(r"\bhttps?://(www\.)?", "", text)
    text = re.sub(r"(?<=\d):(?=\d)", " ", text)                       # 11:05
    text = re.sub(r"(?<=[^\W\d_])\.(?=[^\W\d_])", " dot ", text)      # svara.wav, example.com
    text = DATE.sub(lambda m: re.sub("[-/]", " ", m.group()), text)   # 23/12/2026, but not 1/2 or 10-3
    text = re.sub(r"(?<=\d)-(?=\d)", " dash ", text)
    text = NUMBER.sub(_number, text)
    text = "".join(UNITS.get(c, c) for c in text)
    text = re.sub(r"\s+(?=,)", "", re.sub(r"\s+", " ", text)).strip()
    return text if any(c.isalnum() for c in text) else ""


def pieces(text):
    """Text in pieces of at most LONGEST characters, cut only where needed: at a sentence end, else at a comma or a space.

    Svara picks a new mood each time it starts, so neighbouring sentences stay together: spoken one by one, their pitch
    jumped by 4 to 9 semitones. Sound streams out while a piece is being made, so a longer one starts just as soon.
    """
    piece = ""
    for sentence in SENTENCE.split(text.strip()):
        if piece and len(piece) + 1 + len(sentence) > LONGEST:
            yield piece
            piece = ""
        piece = f"{piece} {sentence}".strip()
        while len(piece) > LONGEST:
            cut = max(piece.rfind(m, 0, LONGEST) for m in (", ", "; ", " "))
            cut = cut if cut > 0 else LONGEST - 1
            yield piece[:cut + 1].strip()
            piece = piece[cut + 1:].strip()
    if piece:
        yield piece


def finished(text):
    """English `text` with a full stop. Without one, the model changes words in short phrases: "Volume, slider" was heard as
    "volume sealed". Hindi was measured too and gains nothing from an ending, so other scripts stay as they are."""
    words = text.rstrip(",;: ")
    return words + "." if words and words[-1].isascii() and words[-1].isalnum() else text


def phrases(items, language):
    """Say what belongs together in one breath: "Autoplay", "button" becomes "Autoplay, button".

    A screen reader sends the name, kind and state of each thing as separate texts. Neighbours are joined when they are
    in the same language and at the same pitch; spelling, pauses and position marks are left alone. Text comes out speakable.
    """
    joined = []
    for item in items:
        if "text" not in item or item.get("spell"):
            joined.append(item)
            continue
        item = {**item, "text": speakable(item["text"])}
        if not item["text"]:
            continue
        item["lang"] = language(item["text"], item.get("lang"))
        last = joined[-1] if joined else {}
        if "text" in last and not last.get("spell") and all(last.get(k) == item.get(k) for k in ("lang", "pitch")):
            last["text"] += (" " if last["text"][-1] in ".,;:!?।॥" else ", ") + item["text"]
        else:
            joined.append(item)
    return joined
