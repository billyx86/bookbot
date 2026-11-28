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


# One sentence end is a run of '.', '!' or '?'. The whitespace or
# end-of-text that normally follows a terminator is optional (#21), so
# mid-word matches count too — see get_sentence_count's caveats.
_SENTENCE_END = re.compile(r"[.!?]+")


def get_sentence_count(text):
    """Return the number of sentences in the text, as an int (#21).

    Heuristic, not a parser: every run of ``.`` / ``!`` / ``?`` counts as
    one sentence end, and the whitespace or end-of-text after it is
    optional. That is what makes it over-count — abbreviations
    (``"e.g."``, ``"Mr."``) and decimals (``"3.14"``) each add phantom
    sentence ends — and under-count: sentences with no terminal
    punctuation (``"hello there"``) contribute nothing, so they are
    missing from the total. The count is cheap and honest about those
    limits rather than pretending to be exact.
    """
    return len(_SENTENCE_END.findall(text))
