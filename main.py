import csv
import importlib.metadata
import io
import json
import os
import sys
from pathlib import Path

from stats import (
    get_avg_word_length,
    get_char_count,
    get_most_common_words,
    get_num_words,
    get_sentence_count,
)

__version__ = "1.0.0"

_LICENSE_PATH = Path(__file__).resolve().parent / "LICENSE"

_FALLBACK_LICENSE = """\
MIT License

Copyright (c) 2026 Billy King

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

_USAGE_TEMPLATE = (
    "Usage: {prog} <path_to_book | - > [--format text|json|csv] "
    "[--top N] [--stdin] [--version] [--license]\n"
    "  Use '-' or --stdin to read the book from standard input "
    "(e.g. 'zcat book.txt.gz | {prog} -').\n"
    "  Use --version to print the version or --license to print the license."
)


def format_usage(argv0=None):
    """Return the usage banner tailored to how BookBot was invoked (#33).

    Uses ``bookbot`` when invoked through the installed console script and
    keeps the repo-local ``python3 main.py`` wording otherwise (including
    direct ``python3 main.py`` runs and in-process callers).
    """
    if argv0 is None:
        argv0 = sys.argv[0] if sys.argv else ""
    base = os.path.basename(argv0)
    prog = (
        "bookbot" if base.lower() in ("bookbot", "bookbot.exe") else "python3 main.py"
    )
    return _USAGE_TEMPLATE.format(prog=prog)


USAGE = _USAGE_TEMPLATE.format(prog="python3 main.py")


# Characters that essentially never appear in real plain text: the C0
# control codes (other than tab, newline and carriage return) plus the
# C1 block.
_SUSPICIOUS_CODEPOINTS = (
    set(range(0x00, 0x09))  # NUL .. backspace
    | {0x0B, 0x0C}  # vertical tab, form feed
    | set(range(0x0E, 0x20))  # shift-out .. unit separator
    | {0x7F}  # DEL
    | set(range(0x80, 0xA0))  # C1 controls (latin-1 decode of 0x80-0x9F)
)
_SUSPICIOUS_DELETE_TABLE = str.maketrans({cp: None for cp in _SUSPICIOUS_CODEPOINTS})
# More than this fraction of suspicious characters => almost certainly binary.
_SUSPICIOUS_FRACTION_LIMIT = 0.01


def looks_like_text(text):
    """Heuristic: is this decoded text a real book, or binary garbage?

    Two stages. NUL bytes are rejected outright — real text books never
    contain them (fast path). Then a control-character scan: genuine
    books carry no C0/C1 controls beyond the usual whitespace, whereas a
    binary file whose bytes happen to contain no NUL byte (some JPEGs,
    PNGs, compressed blobs) decodes losslessly under latin-1 to a text
    that is mostly control characters and is rejected here.
    """
    if not text:
        return True
    if "\x00" in text:
        return False
    kept = text.translate(_SUSPICIOUS_DELETE_TABLE)
    return len(kept) >= (1.0 - _SUSPICIOUS_FRACTION_LIMIT) * len(text)


def decode_book_bytes(raw):
    """Decode a book's raw bytes into text.

    Tries UTF-8 (with optional BOM) first, then UTF-16 when the byte order
    mark is present, then cp1252 (the dominant legacy Windows encoding —
    its smart quotes, em-dashes and bullets decode to real Unicode rather
    than the C1 control characters a latin-1 read produces, which would
    trip ``looks_like_text``), and finally latin-1, which maps every byte
    and so never raises. cp1252 rejects the five codepoints it leaves
    undefined (0x81/8D/8F/90/9D), so bytes it cannot map still fall
    through to latin-1 unchanged. Callers should still run the result
    through ``looks_like_text`` — the chain always returns *something*,
    and genuinely binary files decode to NULs or control characters under
    latin-1.
    """
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode("cp1252")
    except UnicodeDecodeError:
        pass
    return raw.decode("latin-1")


def get_book_bytes(source, filepath):
    """Return the book's decoded text, reading from ``filepath`` (a path)
    or from standard input when ``source`` is ``"-"`` (#18).

    Both paths go through the same decode + binary-gate + empty check, so a
    piped byte stream (``cat book | bookbot -`` or ``zcat book.gz |
    bookbot --stdin``) is treated exactly like a file: the same encodings
    apply and a binary/empty stream is refused with a friendly message
    instead of a traceback. ``filepath`` is ignored for stdin.
    """
    if source == "-":
        raw = sys.stdin.buffer.read()
        label = "(stdin)"
    else:
        try:
            with open(filepath, "rb") as f:
                raw = f.read()
        except FileNotFoundError:
            print(
                f"Error: could not find '{filepath}'. Check the path and try again.",
                file=sys.stderr,
            )
            sys.exit(1)
        except IsADirectoryError:
            print(
                f"Error: '{filepath}' is a directory, not a file.",
                file=sys.stderr,
            )
            sys.exit(1)
        except PermissionError:
            print(
                f"Error: no permission to read '{filepath}'.",
                file=sys.stderr,
            )
            sys.exit(1)
        label = filepath

    file_contents = decode_book_bytes(raw)

    if not looks_like_text(file_contents):
        print(
            f"Error: '{label}' is not a text file. BookBot only reads plain text books.",
            file=sys.stderr,
        )
        sys.exit(1)

    if not file_contents.strip():
        print(f"Error: '{label}' is empty. Nothing to count.", file=sys.stderr)
        sys.exit(1)

    return file_contents


def get_book_text(filepath):
    """Read the book file and return its contents.

    Thin file-path wrapper over ``get_book_bytes`` (which also handles the
    ``"-"`` stdin source). Encodings: UTF-8 (with or without BOM), UTF-16
    (with BOM), cp1252, and latin-1 as a last resort — see
    ``decode_book_bytes``.
    """
    return get_book_bytes(filepath, filepath)


def compute_stats(text, top_n=10):
    """Compute every number the report shows, as a plain dict.

    The formatters (``format_text`` / ``format_json`` / ``format_csv``)
    take this dict, so the counting logic lives in exactly one place.
    """
    return {
        "word_count": get_num_words(text),
        "avg_word_length": get_avg_word_length(text),
        "sentence_count": get_sentence_count(text),
        "char_count": get_char_count(text),
        "top_words": get_most_common_words(text, top_n),
    }


def format_text(stats, book):
    """Render the classic human-readable report.

    Byte-stable: changing the output format without updating this string
    in the tests is how you know you changed the report people read.
    """
    char_count = stats["char_count"]
    total_chars = sum(char_count.values())

    lines = [
        "============ BOOKBOT ============",
        f"Analyzing book found at {book}...",
        "----------- Word Count ----------",
        f"Found {stats['word_count']} total words",
        f"Average word length: {stats['avg_word_length']:.2f}",
        "------ Sentence Statistics ------",
        f"Sentence count: {stats['sentence_count']}",
        "--------- Character Count -------",
    ]
    for char in dict(
        sorted(char_count.items(), key=lambda item: item[1], reverse=True)
    ):
        if char.isalpha():
            pct = 100.0 * char_count[char] / total_chars
            lines.append(f"{char}: {char_count[char]} ({pct:.2f}%)")

    lines.append("-------- Most Common Words ------")
    for word, count in stats["top_words"]:
        lines.append(f"{word}: {count}")
    lines.append("============= END ===============")
    return "\n".join(lines)


def format_json(stats, book):
    """Render the report as JSON for scripts and pipelines."""
    return json.dumps(
        {
            "file": book,
            "word_count": stats["word_count"],
            "avg_word_length": stats["avg_word_length"],
            "sentence_count": stats["sentence_count"],
            "character_count": stats["char_count"],
            "most_common_words": [
                {"word": word, "count": count} for word, count in stats["top_words"]
            ],
        },
        indent=2,
    )


def format_csv(stats, book):
    """Render the report as a flat section/key/value table for spreadsheets.

    Every row is ``section,key,value``: ``summary`` for the file path,
    word count, average word length and sentence count, one ``char`` row
    per character (all of them, so downstream tools can filter to
    letters), one ``top_word`` row per most-common word.
    """
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["section", "key", "value"])
    writer.writerow(["summary", "file", book])
    writer.writerow(["summary", "word_count", stats["word_count"]])
    writer.writerow(["summary", "avg_word_length", stats["avg_word_length"]])
    writer.writerow(["summary", "sentence_count", stats["sentence_count"]])
    for char, count in stats["char_count"].items():
        writer.writerow(["char", char, count])
    for word, count in stats["top_words"]:
        writer.writerow(["top_word", word, count])
    return buf.getvalue().rstrip("\n")


def _parse_top_n(value):
    """Parse a ``--top`` value into a positive int, or exit(2) with a message.

    ``"0"``, negatives, floats (``"3.5"``) and non-numeric strings are all
    rejected with a friendly error, matching the existing parse_args style.
    """
    try:
        # Reject "3.5" / " 3 " / "+3" / "3_0" — accept only a bare integer.
        n = int(value)
    except (ValueError, TypeError):
        print(
            f"Error: --top needs a positive integer, got '{value}'.",
            file=sys.stderr,
        )
        sys.exit(2)
    if n <= 0:
        print(
            f"Error: --top needs a positive integer, got '{value}'.",
            file=sys.stderr,
        )
        sys.exit(2)
    return n


def _load_license():
    """Resolve the license text for ``--license`` (#35).

    Resolution order:
    1. Sibling ``LICENSE`` next to ``main.py`` (repo checkout).
    2. Packaged ``LICENSE`` from the installed ``bookbot`` distribution's
       metadata (``licenses/LICENSE`` preferred, then ``LICENSE``).
    3. Embedded ``_FALLBACK_LICENSE`` string as a last resort.
    """
    try:
        return _LICENSE_PATH.read_text(encoding="utf-8")
    except OSError:
        pass

    try:
        dist = importlib.metadata.distribution("bookbot")
    except importlib.metadata.PackageNotFoundError:
        dist = None

    if dist is not None:
        for relpath in ("licenses/LICENSE", "LICENSE"):
            text = dist.read_text(relpath)
            if text is not None:
                return text
        files = dist.files or ()
        for predicate in (
            lambda entry: entry.parts[-2:] == ("licenses", "LICENSE"),
            lambda entry: entry.name == "LICENSE",
        ):
            for entry in files:
                if predicate(entry):
                    try:
                        return entry.read_text(encoding="utf-8")
                    except OSError:
                        continue

    return _FALLBACK_LICENSE


def parse_args(argv):
    """Parse CLI arguments.

    Returns ``(book_path, fmt, top_n)`` where ``book_path`` is the file to
    read or the ``"-"`` sentinel for standard input (select ``"-"`` or
    ``--stdin``), ``fmt`` is one of ``text`` / ``json`` / ``csv`` and
    ``top_n`` is the most-common-words count (default 10, see ``--top`` /
    ``-t``). Exits with a friendly message on bad usage.
    """
    if "-h" in argv or "--help" in argv:
        print(format_usage())
        sys.exit(0)
    if "--version" in argv:
        print(f"bookbot {__version__}")
        sys.exit(0)
    if "--license" in argv:
        print(_load_license(), end="")
        sys.exit(0)

    fmt = "text"
    top_n = 10
    stdin_requested = False
    positional = []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--format", "-f"):
            i += 1
            if i >= len(argv):
                print(
                    "Error: --format needs a value (text, json, or csv).",
                    file=sys.stderr,
                )
                sys.exit(2)
            fmt = argv[i]
        elif arg.startswith("--format="):
            fmt = arg.split("=", 1)[1]
        elif arg in ("--top", "-t"):
            i += 1
            if i >= len(argv):
                print(
                    "Error: --top needs a value (a positive integer).",
                    file=sys.stderr,
                )
                sys.exit(2)
            top_n = _parse_top_n(argv[i])
        elif arg.startswith("--top="):
            top_n = _parse_top_n(arg.split("=", 1)[1])
        elif arg == "--stdin":
            stdin_requested = True
        else:
            positional.append(arg)
        i += 1

    if fmt not in ("text", "json", "csv"):
        print(
            f"Error: unknown format '{fmt}'. Choose from: text, json, csv.",
            file=sys.stderr,
        )
        sys.exit(2)

    if stdin_requested:
        # --stdin is a source, not a wildcard: it must be the only source.
        if positional:
            print(format_usage(), file=sys.stderr)
            sys.exit(2)
        book_path = "-"
    else:
        # A bare "-" positional also means stdin (convention, e.g. zcat).
        if len(positional) != 1:
            print(format_usage(), file=sys.stderr)
            sys.exit(2)
        book_path = positional[0]
    return book_path, fmt, top_n


def main():
    book, fmt, top_n = parse_args(sys.argv[1:])
    book_contents = get_book_bytes(book, book if book != "-" else None)
    label = "(stdin)" if book == "-" else book
    stats = compute_stats(book_contents, top_n=top_n)

    if fmt == "json":
        print(format_json(stats, label))
    elif fmt == "csv":
        print(format_csv(stats, label))
    else:
        print(format_text(stats, label))


if __name__ == "__main__":
    main()
