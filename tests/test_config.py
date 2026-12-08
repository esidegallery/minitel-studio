"""Tests for minitel_studio.config."""

import tomllib
from pathlib import Path

import pytest

from minitel_studio.config import (
    CONFIG_FILENAME,
    AudioConfig,
    Config,
    ConfigError,
    ModemConfig,
    format_config,
    load_config,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_defaults_when_no_file(tmp_path: Path) -> None:
    cfg = load_config(cwd=tmp_path)
    assert cfg.source is None
    assert cfg.from_file == frozenset()
    assert cfg.audio == AudioConfig()
    assert cfg.audio.mode == "split"
    assert cfg.audio.sample_rate == 48000
    assert cfg.audio.device_in is None and cfg.audio.device_out is None
    assert cfg.modem == ModemConfig()
    assert cfg.modem.answer_tone_s == 0.0
    assert cfg.modem.answer_silence_s == 0.0
    assert cfg.modem.lead_in_s == 6.0
    assert cfg.audio.output_level_dbfs == -3.0
    assert cfg.modem.carrier_loss_timeout_s == 0.3
    assert cfg.paths.pages == (tmp_path / "pages").resolve()
    assert cfg.paths.services == (tmp_path / "services").resolve()


def test_minitel_toml_in_cwd_is_found(tmp_path: Path) -> None:
    write(tmp_path / CONFIG_FILENAME, "[audio]\nsample_rate = 44100\n")
    cfg = load_config(cwd=tmp_path)
    assert cfg.source == (tmp_path / CONFIG_FILENAME).resolve()
    assert cfg.audio.sample_rate == 44100


def test_override_from_file(tmp_path: Path) -> None:
    path = write(
        tmp_path / "custom.toml",
        """
        [audio]
        device_in = "USB Audio Device"
        device_out = 7
        mode = "duplex"
        host_api = "WASAPI"
        output_level_dbfs = -20
        [modem]
        answer_tone_s = 2.5
        [paths]
        pages = "my_pages"
        """,
    )
    cfg = load_config(path)
    assert cfg.audio.device_in == "USB Audio Device"
    assert cfg.audio.device_out == 7
    assert cfg.audio.mode == "duplex"
    assert cfg.audio.host_api == "WASAPI"
    # An integer in TOML is accepted where a float is expected, and stored as a float.
    assert cfg.audio.output_level_dbfs == -20.0
    assert isinstance(cfg.audio.output_level_dbfs, float)
    assert cfg.modem.answer_tone_s == 2.5
    # Keys not in the file keep their defaults.
    assert cfg.audio.sample_rate == 48000
    assert cfg.modem.answer_silence_s == 0.0
    # Relative paths resolve against the config file's folder.
    assert cfg.paths.pages == (tmp_path / "my_pages").resolve()
    assert cfg.paths.services == (tmp_path / "services").resolve()
    assert "audio.device_in" in cfg.from_file
    assert "audio.sample_rate" not in cfg.from_file


def test_explicit_path_must_exist(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.toml")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[audio]\ndevce_in = 1\n", "unknown key 'devce_in'"),
        ("[sound]\nx = 1\n", r"unknown section \[sound\]"),
        ('[audio]\nmode = "both"\n', "mode must be one of"),
        ("[audio]\ndevice_in = -1\n", "device index"),
        ("[audio]\ndevice_in = true\n", "device index"),
        ('[audio]\ndevice_out = ""\n', "device index"),
        ("[audio]\nsample_rate = 48000.0\n", "sample_rate"),
        ("[audio]\noutput_level_dbfs = 3\n", "0 or below"),
        ("[modem]\ncarrier_loss_timeout_s = 0\n", "more than 0"),
        ('[modem]\nanswer_tone_s = "3"\n', "seconds"),
        ("[modem]\nlead_in_s = 3.0\n", "at least 5 seconds"),  # time to press Connexion/Fin
        ("audio = 1\n", "must be a"),
        ("[audio\n", "not valid TOML"),
    ],
)
def test_invalid_files_give_clear_errors(tmp_path: Path, text: str, message: str) -> None:
    path = write(tmp_path / "bad.toml", text)
    with pytest.raises(ConfigError, match=message):
        load_config(path)


def test_example_file_matches_defaults() -> None:
    """minitel.example.toml documents the defaults; it must not drift from the dataclasses."""
    example = REPO_ROOT / "minitel.example.toml"
    cfg = load_config(example)
    defaults = load_config(cwd=REPO_ROOT)  # paths resolve against the same folder
    assert cfg.audio == defaults.audio
    assert cfg.modem == defaults.modem
    assert cfg.paths == defaults.paths


def test_format_config_round_trips(tmp_path: Path) -> None:
    src = write(
        tmp_path / CONFIG_FILENAME,
        '[audio]\ndevice_in = "Micro (USB Audio Device)"\nblocksize = 0\n',
    )
    cfg = load_config(src)
    text = format_config(cfg)
    assert str(src.resolve()) in text
    assert "from file" in text and "default" in text
    # device_out is unset, so it is shown as a comment, not a value.
    assert "# device_out not set" in text
    tomllib.loads(text)  # the output is valid TOML ...
    again = load_config(write(tmp_path / "again.toml", text))
    assert again.audio == cfg.audio  # ... and loads back to the same values
    assert again.modem == cfg.modem
    assert again.paths == cfg.paths


def test_format_config_without_file() -> None:
    text = format_config(Config())
    assert "built-in defaults" in text
    tomllib.loads(text)
