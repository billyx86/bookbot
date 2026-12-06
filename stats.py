import re
from collections import Counter

_EDGE_PUNCTUATION = ".,;:!?\"'()[]{}-—–_/\\"


def _tokenise(text):
    """Return the normalised word tokens in ``text`` (#20).

    Splits on whitespace, lowercases, strips edge punctuation using
    ``_EDGE_PUNCTUATION``, and drops tokens of length <= 1 (including
    punctuation-only runs that strip down to ``""``). Shared by
    ``get_num_words``, ``get_avg_word_length`` and
    ``get_most_common_words`` so all word statistics operate on the
    exact same token set.
    """
    tokens = []
    for raw in text.lower().split():
        word = raw.strip(_EDGE_PUNCTUATION)
        if len(word) > 1:
            tokens.append(word)
    return tokens


def get_num_words(text):
    """Return the total number of words in the text.

    Words are the normalised tokens from ``_tokenise`` (lowercased,
    edge punctuation stripped, single-character tokens excluded) — the
    same token set ``get_avg_word_length`` averages and
    ``get_most_common_words`` ranks (#20).
    """
    return len(_tokenise(text))


def get_avg_word_length(text):
    """Return the average word length in characters, as a float (#21).

    Averages over the exact same normalised token set that
    ``get_num_words`` counts and ``get_most_common_words`` ranks (#20) —
    edge punctuation is stripped and single-character tokens are
    excluded, so ``"mat."`` counts as a three-character word and
    ``average * word_count`` equals the total characters across those
    word tokens.

    Empty text, or text with no qualifying tokens, has no words, so the
    average is ``0.0`` rather than a ``ZeroDivisionError``.
    """
    tokens = _tokenise(text)
    if not tokens:
        return 0.0
    return sum(len(token) for token in tokens) / len(tokens)


def get_char_count(text):
    """Return a dict mapping each character to its occurrence count.

    The text is normalised to lowercase first.

    Counting runs through ``collections.Counter``, which counts in C —
    several times faster than a hand-rolled per-character loop on
    multi-megabyte books.
    """
    return Counter(text.lower())


def get_most_common_words(text, n=10):
    """Return the n most common words as a list of (word, count) tuples.

    Uses the shared ``_tokenise`` helper: case is ignored, punctuation
    is stripped from word edges, and single-character "words" are
    excluded.
    """
    word_counts = Counter(_tokenise(text))
    return sorted(word_counts.items(), key=lambda item: (-item[1], item[0]))[:n]


# Decimal points (e.g. "3.14") are stripped before counting terminators
# so numeric literals do not create phantom sentence ends (#25).
_DECIMAL_DOT = re.compile(r"(?<=\d)\.(?=\d)")

# Documented set of common abbreviations whose periods should not be
# treated as sentence terminators (#25). Kept intentionally small — this
# is a lightweight heuristic, not a full dictionary or NLP parser.
_ABBREVIATIONS = (
    "mr.",
    "mrs.",
    "ms.",
    "dr.",
    "prof.",
    "sr.",
    "jr.",
    "st.",
    "vs.",
    "e.g.",
    "i.e.",
    "etc.",
    "fig.",
    "vol.",
    "no.",
    "pp.",
    "appt.",
    "dept.",
    "inc.",
    "ltd.",
    "co.",
    "u.s.",
    "u.s.a.",
    "u.k.",
    "jan.",
    "feb.",
    "mar.",
    "apr.",
    "jun.",
    "jul.",
    "aug.",
    "sep.",
    "oct.",
    "nov.",
    "dec.",
)

# Match whole abbreviation tokens (longest first so "u.s.a." wins over "u.s.").
_ABBREVIATION_RE = re.compile(
    r"(?<!\w)(?:"
    + "|".join(
        re.escape(abbr) for abbr in sorted(_ABBREVIATIONS, key=len, reverse=True)
    )
    + r")(?!\w)",
    re.IGNORECASE,
)

# One sentence end is a run of '.', '!' or '?'.
_SENTENCE_END = re.compile(r"[.!?]+")


def get_sentence_count(text):
    """Return the number of sentences in the text, as an int (#21, #25).

    Lightweight heuristic (real sentence-boundary parsers are out of scope):

    1. Empty or whitespace-only text has ``0`` sentences.
    2. Decimal points between digits (e.g. ``"3.14"``) are removed so
       numbers never add phantom sentence ends.
    3. A documented set of common abbreviations (``Mr.``, ``Mrs.``, ``Dr.``,
       ``e.g.``, ``i.e.``, ``etc.``, ``U.S.A.``, months, etc. — see
       ``_ABBREVIATIONS``) has its periods stripped case-insensitively as
       whole tokens.
    4. Each remaining run of ``.`` / ``!`` / ``?`` counts as one sentence
       end, plus ``1`` if non-whitespace text remains after the last
       terminator (counting a trailing sentence without terminal
       punctuation).

    Limits: unlisted abbreviations, an abbreviation that ends a sentence,
    or trailing closing punctuation after a final terminator can still skew
    the count slightly. It is fast and honest about those trade-offs.
    """
    if not text or not text.strip():
        return 0
    normalized = _DECIMAL_DOT.sub("", text)
    normalized = _ABBREVIATION_RE.sub(
        lambda match: match.group(0).replace(".", ""), normalized
    )
    matches = list(_SENTENCE_END.finditer(normalized))
    count = len(matches)
    tail = normalized[matches[-1].end() :] if matches else normalized
    if tail.strip():
        count += 1
    return count
