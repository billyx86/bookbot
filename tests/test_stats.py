import io
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import (
    compute_stats,
    decode_book_bytes,
    format_csv,
    format_json,
    format_text,
    get_book_bytes,
    get_book_text,
    looks_like_text,
    parse_args,
)
from stats import (
    get_avg_word_length,
    get_char_count,
    get_most_common_words,
    get_num_words,
    get_sentence_count,
)


class TestGetNumWords:
    def test_counts_whitespace_separated_words(self):
        assert get_num_words("one two three") == 3

    def test_ignores_extra_whitespace(self):
        assert get_num_words("  one   two \tthree\n") == 3

    def test_empty_string_is_zero(self):
        assert get_num_words("") == 0

    def test_strips_edge_punctuation(self):
        # Word count uses the same normalised token set as
        # get_most_common_words (#20): edge punctuation is stripped and
        # punctuation-only runs are excluded.
        assert get_num_words("hello, world!") == 2

    def test_drops_punctuation_only_tokens(self):
        # Punctuation-only runs strip to "" and must not inflate the count.
        assert get_num_words("--- ... ! ? ()") == 0
        assert get_num_words("hello --- world ... !") == 2

    def test_drops_single_character_tokens(self):
        # Single-character tokens are excluded, matching get_most_common_words.
        assert get_num_words("a I x on to") == 2


class TestGetAvgWordLength:
    """#20 / #21: average word length over the unified normalised token set."""

    def test_empty_string_is_zero_float(self):
        # No words -> 0.0, never a ZeroDivisionError.
        assert get_avg_word_length("") == 0.0

    def test_whitespace_only_is_zero(self):
        assert get_avg_word_length("  \n\t  ") == 0.0

    def test_punctuation_only_is_zero(self):
        # Punctuation-only text yields no tokens -> 0.0, not ZeroDivisionError.
        assert get_avg_word_length("--- ... !?") == 0.0

    def test_single_characters_only_is_zero(self):
        assert get_avg_word_length("a b c") == 0.0

    def test_uniform_words(self):
        # "cat" / "dog" / "pig" are all three characters.
        assert get_avg_word_length("cat dog pig") == 3.0

    def test_mixed_word_lengths(self):
        # Single-character "a" is excluded (#20); (2 + 3) / 2 = 2.5.
        assert get_avg_word_length("a bb ccc") == 2.5

    def test_strips_edge_punctuation(self):
        # Same token set as get_num_words (#20): "hello," and "world!"
        # strip to five-character tokens, so the average is 5.0, not 6.0.
        assert get_avg_word_length("hello, world!") == 5.0

    def test_returns_float(self):
        assert isinstance(get_avg_word_length(SAMPLE), float)

    def test_pins_the_normalised_token_set(self):
        # 15 normalised tokens (three single-char "a" tokens dropped),
        # 49 characters in total (trailing periods stripped from
        # "mat." / "rat." / "together.").
        assert get_num_words(SAMPLE) == 15
        assert get_avg_word_length(SAMPLE) == pytest.approx(49 / 15)

    def test_matches_word_count_consistency(self):
        # avg * word_count is exactly the characters inside the counted
        # word tokens — the invariant that ties this to word_count and
        # most_common_words (#20).
        stats = compute_stats(SAMPLE, top_n=100)
        total = sum(len(word) * count for word, count in stats["top_words"])
        assert stats["avg_word_length"] * stats["word_count"] == pytest.approx(total)


class TestGetSentenceCount:
    """#21 / #25: sentence count heuristic.

    Normalises decimals, protects a documented set of common abbreviations,
    counts runs of ``[.!?]+``, and includes a trailing sentence without
    terminal punctuation (empty/whitespace text is 0).
    """

    def test_empty_string_is_zero(self):
        assert get_sentence_count("") == 0

    def test_whitespace_only_is_zero(self):
        assert get_sentence_count("   \n\t  ") == 0

    def test_no_terminators_counts_single_sentence(self):
        assert get_sentence_count("hello there") == 1

    def test_returns_int(self):
        assert isinstance(get_sentence_count(SAMPLE), int)

    def test_simple_sentences(self):
        assert get_sentence_count("One. Two! Three?") == 3

    def test_terminator_at_end_without_trailing_space(self):
        assert get_sentence_count("The end.") == 1

    def test_terminator_runs_count_once(self):
        # "?!..." is one run, so one sentence end — not four.
        assert get_sentence_count("What?! Really...") == 2

    def test_sample_has_three_sentences(self):
        assert get_sentence_count(SAMPLE) == 3

    def test_trailing_sentence_without_punctuation(self):
        assert get_sentence_count("Hello. World") == 2

    def test_skips_decimals(self):
        assert get_sentence_count("Pi is 3.14.") == 1
        assert get_sentence_count("Release 1.2.3 is out.") == 1

    def test_skips_known_abbreviations(self):
        assert get_sentence_count("Use e.g. this one.") == 1
        assert (
            get_sentence_count("Dr. Smith met Mrs. Jones in the U.S.A. on Jan. 5, etc.")
            == 1
        )

    def test_abbreviation_only_matches_whole_tokens(self):
        # "first." ends with "st.", which must not suppress the real period.
        assert get_sentence_count("That was my first. Now the second.") == 2


class TestGetCharCount:
    def test_basic_counts(self):
        assert get_char_count("aab") == {"a": 2, "b": 1}

    def test_matches_reference_counting(self):
        # #13: the implementation moved to collections.Counter; the
        # public contract is a char->count mapping, and every consumer
        # (sum(.values()), .items(), membership) must behave exactly as
        # with a plain dict.
        text = "The quick brown fox"
        expected = {}
        for ch in text.lower():
            expected[ch] = expected.get(ch, 0) + 1
        counts = get_char_count(text)
        assert dict(counts) == expected
        assert sum(counts.values()) == len(text)

    def test_case_insensitive(self):
        assert get_char_count("Aa") == {"a": 2}

    def test_includes_non_alpha_chars(self):
        counts = get_char_count("a b")
        assert counts[" "] == 1

    def test_empty_string(self):
        assert get_char_count("") == {}


class TestGetMostCommonWords:
    def test_top_n(self):
        text = "the cat sat on the mat the cat"
        top = get_most_common_words(text, 2)
        assert top == [("the", 3), ("cat", 2)]

    def test_case_insensitive(self):
        top = get_most_common_words("Dog dog DOG", 1)
        assert top == [("dog", 3)]

    def test_strips_edge_punctuation(self):
        top = get_most_common_words("fox, fox. fox! (fox)", 1)
        assert top == [("fox", 4)]

    def test_ignores_single_characters(self):
        top = get_most_common_words("a b c def def", 5)
        assert [w for w, _ in top] == ["def"]

    def test_ties_break_alphabetically(self):
        top = get_most_common_words("zeta beta alpha", 3)
        assert top == [("alpha", 1), ("beta", 1), ("zeta", 1)]

    def test_n_larger_than_vocab(self):
        top = get_most_common_words("one two three", 10)
        assert len(top) == 3


class TestUnifiedTokenisation:
    """#20 regression: headline word_count, avg_word_length and
    most_common_words must always agree on the exact same token set."""

    def test_headline_matches_most_common_sum_when_tokenisations_differ(self):
        # Raw whitespace split gives 14 tokens (including "I", "a", "---",
        # "...", "—"); unified tokenisation drops punctuation-only runs and
        # single-char words, yielding 8 normalised tokens across 6 distinct
        # words. Headline word_count must equal the sum of all per-word counts.
        corpus = "I saw a fox --- yes, (fox!) ... a big, bold fox — oh!"
        assert len(corpus.split()) == 14

        word_count = get_num_words(corpus)
        top = get_most_common_words(corpus, n=100)

        assert word_count == 8
        assert len(top) >= 1
        assert all(count >= 1 for _, count in top)
        assert word_count == sum(count for _, count in top)

        # avg * word_count == sum(len(token)) over the exact same token set.
        total_chars = sum(len(word) * count for word, count in top)
        assert total_chars == 24
        assert get_avg_word_length(corpus) == 3.0
        assert get_avg_word_length(corpus) * word_count == pytest.approx(total_chars)

    def test_strips_exact_edge_punctuation_set(self):
        corpus = '"(hello)," — [world!] {ok} _end_ /path\\ –dash–'
        assert get_num_words(corpus) == 6
        assert dict(get_most_common_words(corpus, n=10)) == {
            "hello": 1,
            "world": 1,
            "ok": 1,
            "end": 1,
            "path": 1,
            "dash": 1,
        }
        expected_avg = (5 + 5 + 2 + 3 + 4 + 4) / 6
        assert get_avg_word_length(corpus) == pytest.approx(expected_avg)


class TestDecodeBookBytes:
    def test_utf8_passthrough(self):
        assert decode_book_bytes(b"hello") == "hello"

    def test_utf8_bom_stripped(self):
        assert decode_book_bytes("hello".encode("utf-8-sig")) == "hello"

    def test_utf16_le_bom(self):
        # encode("utf-16") writes a BOM (native byte order) up front.
        assert decode_book_bytes("hi".encode("utf-16")) == "hi"

    def test_utf16_be_bom(self):
        assert decode_book_bytes(b"\xfe\xff" + "hi".encode("utf-16-be")) == "hi"

    def test_latin1_fallback(self):
        raw = "café".encode("latin-1")
        assert decode_book_bytes(raw) == "café"

    def test_latin1_of_garbage_never_raises(self):
        # latin-1 maps every byte, so this must return (NUL-laden) text
        # rather than raise; the caller's looks_like_text filter rejects it.
        result = decode_book_bytes(bytes(range(256)))
        assert isinstance(result, str) and "\x00" in result

    def test_cp1252_smart_quotes_decoded(self):
        # #17: cp1252 smart quotes (bytes 0x93/0x94) must decode to real
        # Unicode, not the C1 controls the latin-1 fallback used to produce.
        raw = b"He said \x93hello\x94 and left."
        assert decode_book_bytes(raw) == "He said \u201chello\u201d and left."

    def test_cp1252_em_dash_and_bullet(self):
        # em-dash 0x97 and bullet 0x95 — the cp1252 punctuation a real
        # legacy .txt book is full of.
        raw = b"The end \x97 new \x95 1999"
        assert decode_book_bytes(raw) == "The end \u2014 new \u2022 1999"

    def test_cp1252_undefined_byte_falls_to_latin1(self):
        # 0x90 is undefined in cp1252, so a byte cp1252 cannot map still
        # lands in the latin-1 fallback (never raises, same character).
        raw = b"\x90"
        assert decode_book_bytes(raw) == "\x90"

    def test_cp1252_text_passes_text_gate(self):
        # The payoff of #17: decoded smart quotes no longer trip the
        # C1-control binary scan that used to reject the whole file.
        raw = b"He said \x93hello\x94 and left the room."
        assert looks_like_text(decode_book_bytes(raw))

    def test_latin1_identical_bytes_still_fine(self):
        # 0xE9 (é) maps identically in cp1252 and latin-1, so the existing
        # fallback path returns the same character once cp1252 is first.
        raw = "café".encode("latin-1")
        assert decode_book_bytes(raw) == "café"


class TestLooksLikeText:
    def test_plain_text(self):
        assert looks_like_text("just words and punctuation")

    def test_nul_rejected(self):
        assert not looks_like_text("abc\x00def")

    def test_empty_string_is_text(self):
        # get_book_text runs the empty check afterwards; the gate must not
        # mask it with a false negative.
        assert looks_like_text("")

    def test_normal_whitespace_accepted(self):
        assert looks_like_text("line one\nline two\r\nline three\ttabbed")

    def test_sparse_controls_below_threshold_accepted(self):
        # A stray control char or two in a long text is fine.
        text = "word " * 500 + "\x0b"
        assert looks_like_text(text)

    def test_nul_free_binary_rejected(self):
        # The #11 bug: binary whose bytes contain no 0x00 decodes
        # losslessly under latin-1 to mostly control characters.
        blob = bytes(random.choice(range(1, 256)) for _ in range(4096))
        assert not looks_like_text(blob.decode("latin-1"))

    def test_dense_control_run_rejected(self):
        text = "ok " * 40 + "\x0e\x0f\x10" * 400
        assert not looks_like_text(text)

    def test_c1_block_heavy_text_rejected(self):
        # latin-1 decode of 0x80-0x9F yields C1 controls, not printable text.
        text = "\x80\x81\x82" * 300 + "hello"
        assert not looks_like_text(text)


class TestGetBookText:
    def test_reads_utf8_file(self, tmp_path):
        book = tmp_path / "book.txt"
        book.write_text("hello world", encoding="utf-8")
        assert get_book_text(str(book)) == "hello world"

    def test_missing_file_exits(self, tmp_path):
        with pytest.raises(SystemExit) as exc:
            get_book_text(str(tmp_path / "nope.txt"))
        assert exc.value.code == 1

    def test_binary_file_exits(self, tmp_path):
        # Genuinely binary (no BOM, decodes to NULs under latin-1).
        book = tmp_path / "binary.bin"
        book.write_bytes(b"\x00\x01\x02\x03\x00\x04")
        with pytest.raises(SystemExit) as exc:
            get_book_text(str(book))
        assert exc.value.code == 1

    def test_nul_free_binary_exits(self, tmp_path, capsys):
        # #11 regression: binary whose bytes contain no NUL byte used to
        # pass the gate and produce a garbage report. It must now exit
        # with the friendly not-a-text-file error.
        blob = bytes(random.choice(range(1, 256)) for _ in range(4096))
        book = tmp_path / "blob.bin"
        book.write_bytes(blob)
        with pytest.raises(SystemExit) as exc:
            get_book_text(str(book))
        assert exc.value.code == 1
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "not a text file" in captured.err

    def test_utf16_with_bom_is_read(self, tmp_path):
        book = tmp_path / "book.txt"
        book.write_bytes("hello world".encode("utf-16"))
        assert get_book_text(str(book)) == "hello world"

    def test_utf16_be_with_bom_is_read(self, tmp_path):
        # BE BOM (\xfe\xff) up front, then big-endian code units.
        book = tmp_path / "book.txt"
        book.write_bytes(b"\xfe\xff" + "hello world".encode("utf-16-be"))
        assert get_book_text(str(book)) == "hello world"

    def test_latin1_is_read(self, tmp_path):
        # Only latin-1-safe characters: é (0xE9) is in the codec, an em-dash is not.
        text = "café au lait - déjà vu"
        book = tmp_path / "book.txt"
        book.write_bytes(text.encode("latin-1"))
        assert get_book_text(str(book)) == text

    def test_cp1252_book_is_read(self, tmp_path, capsys):
        # #17: a real cp1252 book (smart quotes, em-dash, bullet) decodes to
        # proper Unicode and passes the text gate — no "not a text file" error.
        raw = b"He said \x93hello,\x94 the end \x97 a \x95 list."
        book = tmp_path / "book.txt"
        book.write_bytes(raw)
        assert (
            get_book_text(str(book))
            == "He said \u201chello,\u201d the end \u2014 a \u2022 list."
        )

    def test_utf8_bom_is_stripped(self, tmp_path):
        book = tmp_path / "book.txt"
        book.write_bytes("hello world".encode("utf-8-sig"))
        assert get_book_text(str(book)) == "hello world"

    def test_empty_file_exits(self, tmp_path):
        book = tmp_path / "empty.txt"
        book.write_text("   \n  ", encoding="utf-8")
        with pytest.raises(SystemExit) as exc:
            get_book_text(str(book))
        assert exc.value.code == 1

    def test_directory_exits(self, tmp_path):
        with pytest.raises(SystemExit) as exc:
            get_book_text(str(tmp_path))
        assert exc.value.code == 1


SAMPLE = "The cat sat on the mat. The cat saw a rat. A rat and a cat sat together."


class TestComputeStats:
    def test_counts_all_three(self):
        stats = compute_stats(SAMPLE, top_n=3)
        assert stats["word_count"] == get_num_words(SAMPLE)
        assert stats["char_count"] == get_char_count(SAMPLE)
        assert stats["top_words"] == get_most_common_words(SAMPLE, 3)

    def test_top_n_is_honoured(self):
        stats = compute_stats(SAMPLE, top_n=2)
        assert len(stats["top_words"]) == 2

    def test_avg_word_length_and_sentence_count_present(self):
        stats = compute_stats(SAMPLE, top_n=3)
        assert stats["avg_word_length"] == get_avg_word_length(SAMPLE)
        assert stats["sentence_count"] == get_sentence_count(SAMPLE)
        assert stats["sentence_count"] == 3


class TestFormatText:
    def test_structure(self):
        out = format_text(compute_stats(SAMPLE, top_n=3), "book.txt")
        lines = out.split("\n")
        assert lines[0] == "============ BOOKBOT ============"
        assert lines[-1] == "============= END ==============="
        assert f"Found {get_num_words(SAMPLE)} total words" in out

    def test_letter_percentages_sum_to_at_most_100(self):
        out = format_text(compute_stats(SAMPLE, top_n=3), "book.txt")
        import re

        pcts = [float(m) for m in re.findall(r"\((\d+\.\d+)%\)", out)]
        assert 0 < sum(pcts) <= 100.0

    def test_book_path_is_shown(self):
        out = format_text(compute_stats(SAMPLE, top_n=3), "books/foo.txt")
        assert "books/foo.txt" in out

    def test_avg_word_length_line(self):
        # 49 chars / 15 normalised tokens = 3.2666... -> two decimals for humans.
        out = format_text(compute_stats(SAMPLE, top_n=3), "book.txt")
        assert "Average word length: 3.27" in out

    def test_sentence_statistics_section(self):
        out = format_text(compute_stats(SAMPLE, top_n=3), "book.txt")
        assert "------ Sentence Statistics ------" in out
        assert "Sentence count: 3" in out

    def test_new_section_sits_between_word_and_character_count(self):
        out = format_text(compute_stats(SAMPLE, top_n=3), "book.txt")
        word = out.index("total words")
        sent = out.index("------ Sentence Statistics ------")
        chars = out.index("--------- Character Count -------")
        assert word < sent < chars


class TestFormatJson:
    def test_round_trips(self):
        import json

        stats = compute_stats(SAMPLE, top_n=3)
        data = json.loads(format_json(stats, "book.txt"))
        assert data["file"] == "book.txt"
        assert data["word_count"] == stats["word_count"]
        assert data["character_count"] == stats["char_count"]
        # "the" and "cat" tie at the top; ties break alphabetically.
        assert data["most_common_words"][0]["word"] == "cat"
        assert all(set(w) == {"word", "count"} for w in data["most_common_words"])

    def test_indentation_for_readability(self):
        out = format_json(compute_stats(SAMPLE, top_n=1), "book.txt")
        assert "\n  " in out  # indented, not single-line

    def test_avg_word_length_is_a_float(self):
        import json

        data = json.loads(format_json(compute_stats(SAMPLE, top_n=3), "book.txt"))
        assert data["avg_word_length"] == pytest.approx(49 / 15)
        assert isinstance(data["avg_word_length"], float)

    def test_sentence_count_is_an_int(self):
        import json

        data = json.loads(format_json(compute_stats(SAMPLE, top_n=3), "book.txt"))
        assert data["sentence_count"] == 3
        assert isinstance(data["sentence_count"], int)

    def test_new_keys_sit_next_to_word_count(self):
        import json

        data = json.loads(format_json(compute_stats(SAMPLE, top_n=3), "book.txt"))
        assert list(data) == [
            "file",
            "word_count",
            "avg_word_length",
            "sentence_count",
            "character_count",
            "most_common_words",
        ]


class TestFormatCsv:
    def test_header_and_sections(self):
        import csv
        import io

        out = format_csv(compute_stats(SAMPLE, top_n=3), "book.txt")
        rows = list(csv.reader(io.StringIO(out)))
        assert rows[0] == ["section", "key", "value"]
        sections = {r[0] for r in rows[1:]}
        assert sections == {"summary", "char", "top_word"}

    def test_summary_rows(self):
        import csv
        import io

        rows = list(
            csv.reader(
                io.StringIO(format_csv(compute_stats(SAMPLE, top_n=3), "book.txt"))
            )
        )
        summary = {r[1]: r[2] for r in rows if r[0] == "summary"}
        assert summary["file"] == "book.txt"
        assert int(summary["word_count"]) == get_num_words(SAMPLE)

    def test_char_rows_carry_all_characters(self):
        import csv
        import io

        rows = list(
            csv.reader(
                io.StringIO(format_csv(compute_stats(SAMPLE, top_n=3), "book.txt"))
            )
        )
        char_rows = {r[1]: int(r[2]) for r in rows if r[0] == "char"}
        assert sum(char_rows.values()) == sum(get_char_count(SAMPLE).values())

    def test_summary_rows_for_new_stats(self):
        import csv

        rows = list(
            csv.reader(
                io.StringIO(format_csv(compute_stats(SAMPLE, top_n=3), "book.txt"))
            )
        )
        summary = {r[1]: r[2] for r in rows if r[0] == "summary"}
        assert float(summary["avg_word_length"]) == pytest.approx(49 / 15)
        assert int(summary["sentence_count"]) == 3


class TestOutputContract:
    """#26: pin the documented JSON and CSV machine-readable contracts."""

    EXPECTED_JSON_KEYS = (
        "file",
        "word_count",
        "avg_word_length",
        "sentence_count",
        "character_count",
        "most_common_words",
    )
    EXPECTED_CSV_SUMMARY_KEYS = (
        "file",
        "word_count",
        "avg_word_length",
        "sentence_count",
    )

    def test_json_contract_shape_and_types(self):
        import json

        top_n = 4
        data = json.loads(format_json(compute_stats(SAMPLE, top_n=top_n), "(stdin)"))

        assert set(data.keys()) == set(self.EXPECTED_JSON_KEYS)
        assert tuple(data.keys()) == self.EXPECTED_JSON_KEYS

        assert type(data["file"]) is str
        assert data["file"] == "(stdin)"
        assert type(data["word_count"]) is int
        assert type(data["avg_word_length"]) is float
        assert type(data["sentence_count"]) is int

        assert type(data["character_count"]) is dict
        assert data["character_count"]
        for ch, count in data["character_count"].items():
            assert type(ch) is str and len(ch) == 1
            assert type(count) is int and count > 0

        top_words = data["most_common_words"]
        assert type(top_words) is list
        assert 0 < len(top_words) <= top_n
        for entry in top_words:
            assert type(entry) is dict
            assert set(entry.keys()) == {"word", "count"}
            assert type(entry["word"]) is str
            assert type(entry["count"]) is int and entry["count"] > 0

        # Sorted by count descending, then word ascending.
        assert top_words == sorted(
            top_words, key=lambda item: (-item["count"], item["word"])
        )

    def test_json_contract_zero_words_avg_is_zero_float(self):
        import json

        data = json.loads(format_json(compute_stats("--- ...", top_n=5), "punct.txt"))
        assert data["word_count"] == 0
        assert type(data["avg_word_length"]) is float
        assert data["avg_word_length"] == 0.0
        assert data["most_common_words"] == []

    def test_csv_contract_header_and_row_layout(self):
        import csv

        top_n = 4
        out = format_csv(compute_stats(SAMPLE, top_n=top_n), "book.txt")
        rows = list(csv.reader(io.StringIO(out)))

        assert rows[0] == ["section", "key", "value"]
        assert all(len(row) == 3 for row in rows)

        data_rows = rows[1:]
        assert {row[0] for row in data_rows} == {"summary", "char", "top_word"}

        summary_rows = [row for row in data_rows if row[0] == "summary"]
        assert tuple(row[1] for row in summary_rows) == self.EXPECTED_CSV_SUMMARY_KEYS
        summary = {row[1]: row[2] for row in summary_rows}
        assert summary["file"] == "book.txt"
        assert int(summary["word_count"]) >= 0
        assert float(summary["avg_word_length"]) >= 0.0
        assert int(summary["sentence_count"]) >= 0

        char_rows = [row for row in data_rows if row[0] == "char"]
        assert len(char_rows) > 0
        for _, key, value in char_rows:
            assert type(key) is str and len(key) == 1
            assert int(value) > 0

        top_word_rows = [row for row in data_rows if row[0] == "top_word"]
        assert 0 < len(top_word_rows) <= top_n
        parsed_top = []
        for _, key, value in top_word_rows:
            assert type(key) is str and len(key) > 1
            count = int(value)
            assert count > 0
            parsed_top.append((key, count))
        assert parsed_top == sorted(parsed_top, key=lambda item: (-item[1], item[0]))


class TestByteStableReportFixture:
    """#20 / #21: the whole text report, pinned byte for byte.

    The corpus is hand-checkable: 10 normalised tokens totalling 29
    characters (avg 2.90) — matching the sum of Most Common Words — and
    two ``.`` sentence ends (sentence count 2).
    """

    CORPUS = "The cat sat on the mat.\nA rat saw a dog run.\n"
    EXPECTED = (
        "============ BOOKBOT ============\n"
        "Analyzing book found at corpus.txt...\n"
        "----------- Word Count ----------\n"
        "Found 10 total words\n"
        "Average word length: 2.90\n"
        "------ Sentence Statistics ------\n"
        "Sentence count: 2\n"
        "--------- Character Count -------\n"
        "a: 7 (15.56%)\n"
        "t: 6 (13.33%)\n"
        "h: 2 (4.44%)\n"
        "e: 2 (4.44%)\n"
        "s: 2 (4.44%)\n"
        "o: 2 (4.44%)\n"
        "n: 2 (4.44%)\n"
        "r: 2 (4.44%)\n"
        "c: 1 (2.22%)\n"
        "m: 1 (2.22%)\n"
        "w: 1 (2.22%)\n"
        "d: 1 (2.22%)\n"
        "g: 1 (2.22%)\n"
        "u: 1 (2.22%)\n"
        "-------- Most Common Words ------\n"
        "the: 2\n"
        "cat: 1\n"
        "dog: 1\n"
        "mat: 1\n"
        "on: 1\n"
        "rat: 1\n"
        "run: 1\n"
        "sat: 1\n"
        "saw: 1\n"
        "============= END ==============="
    )

    def test_hand_checked_values(self):
        stats = compute_stats(self.CORPUS, top_n=10)
        assert stats["word_count"] == 10
        assert stats["avg_word_length"] == 2.9
        assert stats["sentence_count"] == 2

    def test_full_report_matches_fixture(self):
        out = format_text(compute_stats(self.CORPUS, top_n=10), "corpus.txt")
        assert out == self.EXPECTED

    def test_every_section_header_is_33_characters(self):
        out = format_text(compute_stats(self.CORPUS, top_n=10), "corpus.txt")
        headers = [
            line for line in out.split("\n") if line.startswith(("---", "====", "----"))
        ]
        assert headers and all(len(h) == 33 for h in headers)


class TestParseArgs:
    def test_defaults_to_text(self):
        assert parse_args(["book.txt"]) == ("book.txt", "text", 10)

    def test_long_flag(self):
        assert parse_args(["book.txt", "--format", "json"]) == ("book.txt", "json", 10)

    def test_short_flag(self):
        assert parse_args(["book.txt", "-f", "csv"]) == ("book.txt", "csv", 10)

    def test_equals_form(self):
        assert parse_args(["book.txt", "--format=json"]) == ("book.txt", "json", 10)

    def test_flag_before_path(self):
        assert parse_args(["-f", "json", "book.txt"]) == ("book.txt", "json", 10)

    def test_unknown_format_exits(self):
        with pytest.raises(SystemExit) as exc:
            parse_args(["book.txt", "--format", "xml"])
        assert exc.value.code == 2

    def test_missing_format_value_exits(self):
        with pytest.raises(SystemExit) as exc:
            parse_args(["book.txt", "--format"])
        assert exc.value.code == 2

    def test_missing_path_shows_usage(self):
        with pytest.raises(SystemExit) as exc:
            parse_args([])
        assert exc.value.code == 2

    def test_too_many_paths_shows_usage(self):
        with pytest.raises(SystemExit) as exc:
            parse_args(["a.txt", "b.txt"])
        assert exc.value.code == 2


class TestStdinArgs:
    """#18: `-` / `--stdin` select stdin as the book source."""

    def test_dash_is_stdin_source(self):
        assert parse_args(["-"]) == ("-", "text", 10)

    def test_stdin_flag(self):
        assert parse_args(["--stdin"]) == ("-", "text", 10)

    def test_stdin_with_format_and_top(self):
        assert parse_args(["-", "--format", "json", "--top", "3"]) == (
            "-",
            "json",
            3,
        )

    def test_stdin_flag_equals_form(self):
        assert parse_args(["--stdin", "--format=csv"]) == ("-", "csv", 10)

    def test_stdin_flag_before_format_value(self):
        assert parse_args(["--stdin", "-f", "json"]) == ("-", "json", 10)

    def test_dash_plus_file_still_usage_error(self):
        # Two sources is still a usage error; stdin is a source, not a
        # wildcard.
        with pytest.raises(SystemExit) as exc:
            parse_args(["-", "book.txt"])
        assert exc.value.code == 2


class TestGetBookBytes:
    """#18: the shared read path (file path OR stdin bytes)."""

    @staticmethod
    def _fake_stdin(data):
        """An object with a ``.buffer`` exposing ``data`` as a byte stream,
        mimicking ``sys.stdin`` when a pipe is attached."""

        class _Stdin:
            buffer = io.BytesIO(data)

        return _Stdin()

    def test_reads_a_file(self, tmp_path):
        book = tmp_path / "book.txt"
        book.write_bytes(b"hello world")
        assert get_book_bytes("book.txt", str(book)) == "hello world"

    def test_reads_stdin_bytes(self, monkeypatch):
        # Source "-" with stdin patched: the exact bytes the pipe handed
        # over, through the same decode + gate chain as a file.
        monkeypatch.setattr(sys, "stdin", self._fake_stdin(b"hello world"))
        assert get_book_bytes("-", None) == "hello world"

    def test_stdin_utf8(self, monkeypatch):
        monkeypatch.setattr(sys, "stdin", self._fake_stdin("café".encode()))
        assert get_book_bytes("-", None) == "café"

    def test_stdin_cp1252(self, monkeypatch):
        # #17 + #18 intersect: a cp1252 smart-quote stream decodes properly.
        monkeypatch.setattr(sys, "stdin", self._fake_stdin(b"he said \x93hi\x94"))
        assert get_book_bytes("-", None) == "he said \u201chi\u201d"

    def test_stdin_binary_refused(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "stdin", self._fake_stdin(b"\x00\x01\x02\x03"))
        with pytest.raises(SystemExit) as exc:
            get_book_bytes("-", None)
        assert exc.value.code == 1
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "not a text file" in captured.err

    def test_stdin_empty_refused(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "stdin", self._fake_stdin(b"   \n"))
        with pytest.raises(SystemExit) as exc:
            get_book_bytes("-", None)
        assert exc.value.code == 1
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "empty" in captured.err.lower()
