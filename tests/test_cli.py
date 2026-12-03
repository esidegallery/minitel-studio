"""Smoke tests for the mts command line."""

import subprocess
import sys
from pathlib import Path

import pytest

from minitel_studio import cli

# Commands that later phases implement, with the phase that implements them.
STUBS = {
    "render": (1, ["page.vdt"]),
    "wav": (2, ["page.vdt", "-o", "out.wav"]),
    "play": (2, ["page.vdt"]),
    "decode": (2, ["in.wav", "--baud", "75"]),
    "analyse": (2, ["in.wav"]),
    "term": (3, []),
    "probe": (3, []),
    "compile": (4, ["page.mtp.json", "-o", "page.vdt"]),
    "import-vdt": (4, ["in.vdt", "-o", "page.mtp.json"]),
    "serve": (5, ["services/hello.py", "--transport", "ws"]),
    "virtual": (5, []),
    "designer": (6, ["--port", "8371"]),
}
IMPLEMENTED = {"devices", "config"}


def subcommands() -> set[str]:
    parser = cli.build_parser()
    (action,) = [a for a in parser._actions if a.dest == "command"]
    return set(action.choices)


def test_every_architecture_command_is_registered() -> None:
    assert subcommands() == set(STUBS) | IMPLEMENTED


def test_help_lists_every_command(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    for name in subcommands():
        assert name in out


def test_no_command_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([]) == cli.EXIT_USAGE
    assert "usage: mts" in capsys.readouterr().out


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    assert capsys.readouterr().out.startswith("mts ")


@pytest.mark.parametrize("name", sorted(STUBS))
def test_stub_says_not_implemented(name: str, capsys: pytest.CaptureFixture[str]) -> None:
    phase, args = STUBS[name]
    assert cli.main([name, *args]) == cli.EXIT_FAILURE
    err = capsys.readouterr().err
    assert f"not implemented yet (phase {phase})" in err


@pytest.mark.parametrize("name", sorted(subcommands()))
def test_subcommand_help(name: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main([name, "--help"])
    assert exc.value.code == 0


def test_python_dash_m_works() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "minitel_studio", "--help"], capture_output=True, text=True
    )
    assert result.returncode == 0
    assert "usage: mts" in result.stdout


def test_config_command_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert cli.main(["config"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "built-in defaults" in out
    assert 'mode = "split"' in out


def test_config_command_with_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "minitel.toml").write_text('[audio]\ndevice_in = "USB"\n', encoding="utf-8")
    assert cli.main(["config"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Loaded from:" in out and "minitel.toml" in out
    assert 'device_in = "USB"' in out


def test_config_command_reports_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text("[audio]\nsampel_rate = 1\n", encoding="utf-8")
    assert cli.main(["--config", str(bad), "config"]) == cli.EXIT_FAILURE
    assert "unknown key 'sampel_rate'" in capsys.readouterr().err
    assert cli.main(["--config", str(tmp_path / "missing.toml"), "config"]) == cli.EXIT_FAILURE
    assert "not found" in capsys.readouterr().err


def test_devices_command_never_tracebacks(capsys: pytest.CaptureFixture[str]) -> None:
    """Uses the real sounddevice where PortAudio exists (Windows/macOS) and the friendly
    failure path where it does not (Linux CI). Either way: no exception, sensible output."""
    code = cli.main(["devices"])
    captured = capsys.readouterr()
    if code == cli.EXIT_OK:
        assert "Audio devices reported by PortAudio" in captured.out
    else:
        assert code == cli.EXIT_FAILURE
        assert captured.err.startswith("mts devices: ")
