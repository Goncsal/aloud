"""Split text into the phrases that are spoken and highlighted one at a time."""
import re

MAX = 280
ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "e.g", "i.e", "cf",
    "fig", "figs", "eq", "no", "vol", "pp", "p", "al", "approx", "dept", "inc", "ltd",
}
# An abbreviation that is also a word ("no.") only counts when a number follows.
NEEDS_NUMBER = {"no", "p", "pp", "vol", "fig", "figs", "eq"}
END = re.compile(r"[.!?…]+[\"'”’)\]]*\s+")
BULLET = re.compile(r"\s*([-*•]|\d+[.)])\s+")


def _lines(text):
    """Undo hard wrapping: yield (line, starts_a_paragraph)."""
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        joined, previous = [], ""
        for raw in block.split("\n"):
            line = raw.strip()
            if not line:
                continue
            wrapped = len(previous) >= 50 and not BULLET.match(line)
            if joined and wrapped:
                joined[-1] += " " + line
            else:
                joined.append(line)
            previous = line
        for n, line in enumerate(joined):
            yield re.sub(r"\s+", " ", line), n == 0


def _is_end(line, match):
    before = line[:match.start()]
    if line[match.start()] != "." or match.group().strip() != ".":
        return True
    word = re.split(r"[\s(\[\"“]", before)[-1].lower()
    following = line[match.end():match.end() + 1]
    if word in NEEDS_NUMBER:
        return not following.isdigit()
    if word in ABBREVIATIONS:
        return False
    if len(word) == 1 and word.isalpha() and word != "i":  # an initial, "J. Smith"
        return False
    if word.isdigit() and not before[:-len(word)].strip():  # "1. First item"
        return False
    return not following.islower()


def _shorten(sentence):
    """Break an overlong sentence at a clause, or failing that at a space."""
    while len(sentence) > MAX:
        head = sentence[:MAX]
        cut = max(head.rfind(mark) + len(mark) - 1 for mark in ("; ", ": ", ", ", " – ", " — "))
        if cut < MAX // 3:
            cut = head.rfind(" ")
        if cut <= 0:
            cut = MAX
        yield sentence[:cut].strip()
        sentence = sentence[cut:].strip()
    if sentence:
        yield sentence


def clean(markdown):
    """Turn a Markdown reply into plain text that reads well aloud."""
    text = re.sub(r"^ *(```|~~~).*?(^ *\1 *$|\Z)", "\n(Code not read.)\n", markdown, flags=re.S | re.M)
    text = re.sub(r"^ *\|?[ :|-]*-{3,}[ :|-]*$", "", text, flags=re.M)     # table rules, dividers
    text = re.sub(r"^ *\|(.*)\| *$", lambda m: ", ".join(
        cell.strip() for cell in m[1].split("|") if cell.strip()) + ".", text, flags=re.M)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)               # links, images
    text = re.sub(r"<?https?://\S+", "(link)", text)
    text = re.sub(r"^ {0,3}(#{1,6} +|> ?)", "", text, flags=re.M)
    text = re.sub(r"^( *)[*+] +", r"\1- ", text, flags=re.M)
    text = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", text)
    text = re.sub(r"(?<![\w*])([*_])(?=\S)([^*_\n]+?)(?<=\S)\1(?![\w*])", r"\2", text)
    return re.sub(r"`+([^`\n]+)`+", r"\1", text).strip()


def split(text):
    """Return a list of lines, each {"phrases": [...], "paragraph": bool}."""
    result = []
    for line, paragraph in _lines(text):
        phrases, start = [], 0
        for match in END.finditer(line):
            if _is_end(line, match):
                phrases.extend(_shorten(line[start:match.end()].strip()))
                start = match.end()
        phrases.extend(_shorten(line[start:].strip()))
        # Fragments with nothing to pronounce stay visible, joined to a neighbour.
        spoken = []
        for phrase in phrases:
            if spoken and not any(c.isalnum() for c in phrase):
                spoken[-1] += " " + phrase
            else:
                spoken.append(phrase)
        if spoken:
            result.append({"phrases": spoken, "paragraph": paragraph})
    return result
