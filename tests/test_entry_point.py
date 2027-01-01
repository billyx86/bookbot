"""Packaging and installed console-script smoke tests (#33).

Verifies that:
- pyproject.toml wires up the ``bookbot`` console script to ``main:main``
  and packages both ``main`` and ``stats``.
- The usage banner adapts to how BookBot was invoked (``bookbot`` via the
  console script vs ``python3 main.py`` from a repo checkout).
- Building the wheel offline and installing it into an isolated temporary
  venv produces a working ``bookbot`` console script (skips cleanly if the
  local environment cannot build a wheel offline, e.g. missing setuptools).
"""

import importlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from main import (  # noqa: E402
    USAGE,
    __version__,
    _load_license,
    format_usage,
    main,
    parse_args,
)

SAMPLE = "The cat sat on the mat. The cat saw a rat."
_PACKAGE_FILES = ("pyproject.toml", "README.md", "LICENSE", "main.py", "stats.py")


class TestPyprojectEntryPoint:
    """Static verification of the packaging metadata (#33)."""

    def test_console_script_declared_in_pyproject(self):
        pyproject = tomllib.loads(
            (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        )
        assert pyproject["project"]["scripts"]["bookbot"] == "main:main"
        assert pyproject["project"]["version"] == __version__
        py_modules = set(pyproject["tool"]["setuptools"]["py-modules"])
        assert {"main", "stats"}.issubset(py_modules)

    def test_console_script_target_resolves_to_main(self):
        pyproject = tomllib.loads(
            (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        )
        module_name, attr_name = pyproject["project"]["scripts"]["bookbot"].split(
            ":", 1
        )
        mod = importlib.import_module(module_name)
        assert getattr(mod, attr_name) is main


class TestInvocationAwareUsage:
    """Usage banner reflects whether invoked as ``bookbot`` or ``python3 main.py`` (#33)."""

    def test_main_py_argv0_keeps_repo_local_banner(self):
        assert format_usage("main.py") == USAGE
        assert format_usage(str(REPO_ROOT / "main.py")) == USAGE
        assert "Usage: python3 main.py <path_to_book | - >" in format_usage("main.py")
        assert "zcat book.txt.gz | python3 main.py -" in format_usage("main.py")

    def test_bookbot_argv0_uses_console_script_banner(self):
        for argv0 in ("bookbot", "/tmp/venv/bin/bookbot", "bookbot.exe"):
            banner = format_usage(argv0)
            assert "Usage: bookbot <path_to_book | - >" in banner
            assert "zcat book.txt.gz | bookbot -" in banner
            assert "python3 main.py" not in banner

    def test_parse_args_help_uses_bookbot_banner_when_invoked_as_bookbot(
        self, monkeypatch, capsys
    ):
        monkeypatch.setattr(sys, "argv", ["/tmp/venv/bin/bookbot", "--help"])
        with pytest.raises(SystemExit) as exc:
            parse_args(["--help"])
        assert exc.value.code == 0
        out = capsys.readouterr().out
        assert "Usage: bookbot <path_to_book | - >" in out
        assert "zcat book.txt.gz | bookbot -" in out
        assert "python3 main.py" not in out

    def test_parse_args_usage_error_uses_bookbot_banner_when_invoked_as_bookbot(
        self, monkeypatch, capsys
    ):
        monkeypatch.setattr(sys, "argv", ["/tmp/venv/bin/bookbot"])
        with pytest.raises(SystemExit) as exc:
            parse_args([])
        assert exc.value.code == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "Usage: bookbot <path_to_book | - >" in captured.err
        assert "python3 main.py" not in captured.err

    def test_parse_args_help_keeps_main_py_banner_when_invoked_via_main_py(
        self, monkeypatch, capsys
    ):
        monkeypatch.setattr(sys, "argv", [str(REPO_ROOT / "main.py"), "--help"])
        with pytest.raises(SystemExit) as exc:
            parse_args(["--help"])
        assert exc.value.code == 0
        assert USAGE in capsys.readouterr().out

    def test_installed_wheel_license_resolved_from_dist_info(
        self, tmp_path, monkeypatch
    ):
        # #35: simulate an installed wheel where site-packages has no sibling
        # LICENSE next to main.py, only bookbot-<ver>.dist-info/licenses/LICENSE.
        dist_info = tmp_path / "bookbot-1.0.0.dist-info"
        (dist_info / "licenses").mkdir(parents=True)
        sentinel = "INSTALLED WHEEL LICENSE\n"
        (dist_info / "licenses" / "LICENSE").write_text(sentinel, encoding="utf-8")
        fake_dist = importlib.metadata.PathDistribution(dist_info)

        monkeypatch.setattr("main._LICENSE_PATH", tmp_path / "missing-LICENSE")
        monkeypatch.setattr(
            importlib.metadata,
            "distribution",
            lambda name: fake_dist if name == "bookbot" else None,
        )
        assert _load_license() == sentinel


@pytest.fixture(scope="module")
def installed_bookbot(tmp_path_factory):
    """Build the wheel offline and install it into a temp venv (#33).

    Copies only the packaged files into a temp directory so building never
    modifies the repository working tree, requires no network access, and
    never touches the system environment. Skips cleanly if offline wheel
    building (e.g. setuptools) or venv creation is unavailable.
    """
    base_dir = tmp_path_factory.mktemp("bookbot_entry_point")
    src_dir = base_dir / "src"
    wheel_dir = base_dir / "wheels"
    venv_dir = base_dir / "venv"
    src_dir.mkdir()
    wheel_dir.mkdir()

    for name in _PACKAGE_FILES:
        src = REPO_ROOT / name
        if src.exists():
            shutil.copy2(src, src_dir / name)

    wheel_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            str(src_dir),
            "--no-deps",
            "--no-build-isolation",
            "-w",
            str(wheel_dir),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if wheel_proc.returncode != 0:
        detail = (wheel_proc.stderr or wheel_proc.stdout).strip().splitlines()
        reason = detail[-1] if detail else f"exit code {wheel_proc.returncode}"
        pytest.skip(f"offline wheel build unavailable: {reason}")

    wheels = sorted(wheel_dir.glob("bookbot-*.whl"))
    assert wheels, f"expected built wheel in {wheel_dir}"
    wheel_path = wheels[0]

    venv_proc = subprocess.run(
        [sys.executable, "-m", "venv", str(venv_dir)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if venv_proc.returncode != 0:
        detail = (venv_proc.stderr or venv_proc.stdout).strip().splitlines()
        reason = detail[-1] if detail else f"exit code {venv_proc.returncode}"
        pytest.skip(f"temp venv creation unavailable: {reason}")

    bin_dir = venv_dir / ("Scripts" if os.name == "nt" else "bin")
    venv_python = bin_dir / ("python.exe" if os.name == "nt" else "python")
    install_proc = subprocess.run(
        [
            str(venv_python),
            "-m",
            "pip",
            "install",
            "--no-index",
            "--no-deps",
            str(wheel_path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert install_proc.returncode == 0, install_proc.stderr or install_proc.stdout

    bookbot_exe = bin_dir / ("bookbot.exe" if os.name == "nt" else "bookbot")
    assert bookbot_exe.exists(), f"console script not found at {bookbot_exe}"
    return bookbot_exe


class TestInstalledConsoleScript:
    """End-to-end smoke tests invoking the installed ``bookbot`` script (#33)."""

    def test_version_flag(self, installed_bookbot, tmp_path):
        result = subprocess.run(
            [str(installed_bookbot), "--version"],
            capture_output=True,
            text=True,
            cwd=tmp_path,
            timeout=30,
        )
        assert result.returncode == 0
        assert result.stdout == f"bookbot {__version__}\n"
        assert result.stderr == ""

    def test_license_flag_matches_repo_license(self, installed_bookbot, tmp_path):
        expected = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
        result = subprocess.run(
            [str(installed_bookbot), "--license"],
            capture_output=True,
            text=True,
            cwd=tmp_path,
            timeout=30,
        )
        assert result.returncode == 0
        assert result.stdout == expected
        assert result.stderr == ""

    def test_help_uses_bookbot_usage_banner(self, installed_bookbot, tmp_path):
        result = subprocess.run(
            [str(installed_bookbot), "--help"],
            capture_output=True,
            text=True,
            cwd=tmp_path,
            timeout=30,
        )
        assert result.returncode == 0
        assert "Usage: bookbot <path_to_book | - >" in result.stdout
        assert "zcat book.txt.gz | bookbot -" in result.stdout
        assert "python3 main.py" not in result.stdout

    def test_no_args_exits_two_with_bookbot_banner(self, installed_bookbot, tmp_path):
        result = subprocess.run(
            [str(installed_bookbot)],
            capture_output=True,
            text=True,
            cwd=tmp_path,
            timeout=30,
        )
        assert result.returncode == 2
        assert result.stdout == ""
        assert "Usage: bookbot <path_to_book | - >" in result.stderr
        assert "python3 main.py" not in result.stderr

    def test_analyzes_book_outside_repo(self, installed_bookbot, tmp_path):
        book = tmp_path / "book.txt"
        book.write_text(SAMPLE, encoding="utf-8")
        result = subprocess.run(
            [str(installed_bookbot), str(book), "--format", "json"],
            capture_output=True,
            text=True,
            cwd=tmp_path,
            timeout=30,
        )
        assert result.returncode == 0, result.stderr
        data = json.loads(result.stdout)
        assert data["file"] == str(book)
        assert data["word_count"] == 10
