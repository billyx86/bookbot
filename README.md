# bookbot

BookBot is my first [Boot.dev](https://www.boot.dev) project!

A tiny command-line tool that analyses a plain-text book: total word count,
average word length, sentence count, per-character frequency (with each
letter's share of the whole), and the ten most common words.

## Install

Install from a local checkout to get the `bookbot` console script (Python 3.11+):

```bash
pip install .      # standard install
pip install -e .   # editable install for development
```

Once installed, run `bookbot` directly:

```bash
bookbot books/frankenstein.txt
bookbot --version
```

You can also still run the CLI directly from the checkout without installing,
using `python3 main.py ...` (behavior is unchanged).

## Usage

```bash
python3 main.py <path_to_book | - > [--format text|json|csv] [--top N] [--stdin] [--version] [--license]
```

The book can also come from standard input — pass `-` or `--stdin` —
which works with any pipe or compressed stream:

```bash
zcat book.txt.gz | python3 main.py -
curl -s https://example.com/tale.txt | python3 main.py --stdin --format json
```

Piped input is treated exactly like a file: the same encodings are
auto-detected and binary or empty streams produce the same friendly
error message (labelled `(stdin)`).

Book files must be plain text. BookBot auto-detects the encoding —
UTF-8 (with or without BOM), UTF-16 (with BOM), cp1252, and latin-1 —
so scanned books in any of those work out of the box. Missing, unreadable,
binary or empty files produce a friendly error message instead of a
traceback. Binary detection is two-stage: NUL bytes are rejected
outright, and a file that is mostly control characters (a binary blob
whose bytes happen to contain no NUL) is rejected the same way.

### Output formats

`--format` (or `-f`) picks how the report is printed. The default is
`text` — the human-readable report shown above.

- **`text`** (default) — the classic report for people.
- **`json`** — a machine-readable object with `file`, `word_count`,
  `avg_word_length`, `sentence_count`, `character_count`, and
  `most_common_words`, for piping into scripts.
- **`csv`** — a flat `section,key,value` table (a `summary` block —
  file path, word count, average word length, sentence count — one
  `char` row per character, one `top_word` row per most-common word)
  for spreadsheets.

```bash
$ python3 main.py books/frankenstein.txt --format json
{
  "file": "books/frankenstein.txt",
  "word_count": 78115,
  "avg_word_length": 4.65,
  "sentence_count": 10243,
  "character_count": { ... },
  "most_common_words": [ { "word": "the", "count": 8171 }, ... ]
}

$ python3 main.py books/frankenstein.txt -f csv
section,key,value
summary,file,books/frankenstein.txt
summary,word_count,78115
summary,avg_word_length,4.65
summary,sentence_count,10243
char,e,108652
...
top_word,the,8171
...
```

#### Machine-readable contracts

Scripts and pipelines can rely on the exact field names, types, and row
layout below.

**JSON schema (`--format json`)**

| Field | Type | Meaning |
| --- | --- | --- |
| `file` | `string` | Book path passed on the CLI, or `(stdin)` when reading from standard input |
| `word_count` | `int` | Total number of normalised word tokens |
| `avg_word_length` | `float` | Mean characters per normalised word (`0.0` when there are no qualifying words) |
| `sentence_count` | `int` | Sentence count from the sentence heuristic |
| `character_count` | `object` (`string -> int`) | Occurrence count for every lowercased character in the text (not just letters) |
| `most_common_words` | `array` of `{word: string, count: int}` | Most common words sorted by `count` descending, then `word` ascending; at most `--top` entries |

**CSV column and row contract (`--format csv`)**

- Header row: `section,key,value` (every row has three columns).
- `summary` block: exactly four rows with keys `file` (string), `word_count` (int), `avg_word_length` (float), and `sentence_count` (int).
- `char` rows: one row per lowercased character in the text — `key` is the character string, `value` is its integer occurrence count.
- `top_word` rows: one row per entry in `most_common_words` (same order, at most `--top` rows) — `key` is the word string, `value` is its integer occurrence count.

### Top words count

`--top N` (or `-t N`) chooses how many most-common words the report
includes. The default is `10`. It accepts a positive integer; zero,
negatives and non-numeric values are rejected with a friendly error.
Works with all three output formats.

```bash
$ python3 main.py books/frankenstein.txt --top 3
```

### Version and license

`--version` prints the BookBot version and exits `0`; `--license` prints
the MIT `LICENSE` text verbatim and exits `0`. Like `--help`, both take
precedence even if other arguments are passed.

`--license` resolves the license text in order:

1. A sibling `LICENSE` file next to `main.py` (repo checkout).
2. The packaged `LICENSE` in the installed `bookbot` distribution metadata
   (preferring `licenses/LICENSE` via `importlib.metadata`).
3. An embedded fallback copy only as a last resort.

```bash
$ python3 main.py --version
bookbot 1.0.0

$ python3 main.py --license
MIT License

Copyright (c) 2026 Billy King
...
```

### Exit codes

BookBot uses a three-code exit contract and routes all errors to
`stderr`, leaving `stdout` clean for pipelines (such as `--format json`
or `--format csv`):

| Exit code | Meaning | Output stream |
| --- | --- | --- |
| `0` | Success — report printed, or `--help` / `--version` / `--license` handled | `stdout` |
| `1` | Runtime or I/O error — missing file, directory, permission denied, binary input, or empty input | `stderr` (`stdout` empty) |
| `2` | Usage error — missing/extra positional arguments, `--stdin` with a file path, unknown `--format`, missing flag value, or invalid `--top` | `stderr` (`stdout` empty) |

### Average word length and sentence count

Every report derives its word metrics — `word_count`, `avg_word_length`,
and `most_common_words` — from the same token set: whitespace-separated
tokens, lowercased, with edge punctuation stripped and tokens shorter
than two characters (including punctuation-only runs) excluded.

- **Average word length** — the total number of characters in those
  punctuation-stripped, >= 2-character word tokens, divided by
  `word_count`. Edge punctuation is stripped first, so `mat.` counts as
  a three-character word and `word_count` always matches the total
  occurrences across `most_common_words`.
- **Sentence count** — a lightweight heuristic (not a full NLP parser).
  Decimal points between digits (`3.14`) and periods inside a documented
  set of common abbreviations (`Mr.`, `Mrs.`, `Dr.`, `e.g.`, `i.e.`,
  `etc.`, `U.S.A.`, months, etc.) are normalised away first so they do
  not produce phantom breaks. Every remaining run of `.`, `!`, or `?`
  counts as one sentence end, plus one trailing sentence if
  non-whitespace text follows the last terminator (empty or
  whitespace-only text is `0`). Unlisted abbreviations or an abbreviation
  that ends a sentence can still be miscounted, keeping the heuristic
  fast and honest about its limits.

### Example

```
$ python3 main.py books/frankenstein.txt
============ BOOKBOT ============
Analyzing book found at books/frankenstein.txt...
----------- Word Count ----------
Found 78115 total words
Average word length: 4.65
------ Sentence Statistics ------
Sentence count: 10243
--------- Character Count -------
e: 108652 (12.83%)
t: 81526 (9.68%)
a: 74356 (8.82%)
o: 71964 (8.54%)
i: 65658 (7.79%)
...
-------- Most Common Words ------
the: 8171
to: 4349
and: 3814
it: 3521
of: 3309
...
============= END ===============
```

*(Numbers above are illustrative — run it on a real book!)*

### Where do I get books?

[Project Gutenberg](https://www.gutenberg.org/) has tens of thousands of
public-domain books in plain text. Download one and drop it into the `books/`
folder (the folder is git-ignored on purpose — book files are big!).

## Project Layout

```
bookbot
├── main.py              # CLI entry point: reads the book, prints the report
├── stats.py             # Pure functions: word/char counts, top words, avg word length, sentence count
├── tests/
│   ├── test_stats.py    # pytest suite: stats, decoding, formatters
│   └── test_cli.py      # pytest suite: parse_args, main(), entry point
├── pyproject.toml       # Packaging metadata + bookbot console-script entry point
├── ruff.toml            # Lint + format configuration
├── .pre-commit-config.yaml
├── .github/workflows/
│   └── ci.yml           # lint job + test matrix (see ci.yml)
├── LICENSE              # MIT license notice (printed by --license)
├── .gitignore
└── README.md
```

## Development

```bash
# Create a venv and install the test dependency
python3 -m venv .venv
.venv/bin/pip install pytest

# Run the test suite
.venv/bin/python -m pytest tests/ -v
```

### Lint and format

BookBot uses [ruff](https://docs.astral.sh/ruff/) for both linting and
formatting. CI runs it on every push/PR, and a pre-commit config wires it
into local commits:

```bash
# One-off (matches CI)
.venv/bin/pip install ruff
.venv/bin/ruff check .
.venv/bin/ruff format --check .

# Or hook it into git (runs on every commit)
.venv/bin/pip install pre-commit
.venv/bin/pre-commit install
.venv/bin/pre-commit run --all-files   # format the existing tree once
```

## Ideas

- [x] `--json` flag for machine-readable output (also `--csv`)
- [x] `--top N` flag for the most-common-words count
- [x] Read the book from standard input (`-` / `--stdin`)
- [x] Average word length and sentence count
- [ ] Read EPUB files (needs `ebooklib`)
