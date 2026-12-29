import tomllib
from pathlib import Path

import pytest

from evra.config import (
    OWNER_NAME_MAX,
    LlmSettings,
    Settings,
    TalkSettings,
    clean_owner_name,
    debug_enabled,
    load_settings,
    save_settings,
)


def test_missing_file_gives_defaults(tmp_path: Path) -> None:
    s = load_settings(tmp_path / "settings.toml")
    assert s == Settings()
    assert s.default_mode == "one_on_one"
    assert s.audio_retention == "30d"
    assert s.live_transcript is True
    assert s.llm.provider == "ollama"


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "cfg" / "settings.toml"
    s = Settings(default_mode="meeting", audio_retention="forever", theme="dark")
    save_settings(path, s)
    assert load_settings(path) == s


def test_the_window_is_light_by_default() -> None:
    assert Settings().theme == "light"


def test_an_unknown_theme_becomes_light_and_keeps_the_rest(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text('theme = "sepia"\nmic_name = "Headset"\n', encoding="utf-8")
    s = load_settings(path)
    assert (s.theme, s.mic_name) == ("light", "Headset")
    assert not (tmp_path / "settings.toml.bad").exists()


def test_match_windows_is_a_theme_choice(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    save_settings(path, Settings(theme="system"))
    assert load_settings(path).theme == "system"


def test_invalid_toml_resets_to_defaults_and_keeps_backup(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text("this is = = not toml", encoding="utf-8")
    assert load_settings(path) == Settings()
    assert not path.exists()
    assert (tmp_path / "settings.toml.bad").read_text(encoding="utf-8") == "this is = = not toml"


def test_invalid_value_resets_to_defaults(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text('default_mode = "party"\n', encoding="utf-8")
    assert load_settings(path) == Settings()
    assert (tmp_path / "settings.toml.bad").exists()


def test_unknown_keys_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text('future_option = 3\ntheme = "light"\n', encoding="utf-8")
    assert load_settings(path).theme == "light"


def test_debug_enabled_reads_only_evra_debug() -> None:
    assert debug_enabled({"EVRA_DEBUG": "1"}) is True
    assert debug_enabled({"EVRA_DEBUG": "0"}) is False
    assert debug_enabled({}) is False


def test_utf8_bom_file_is_read_not_reset(tmp_path: Path) -> None:
    # PowerShell 5 `Set-Content -Encoding UTF8` and some editors write a BOM.
    path = tmp_path / "settings.toml"
    path.write_bytes(b"\xef\xbb\xbf" + b'theme = "dark"\n')
    assert load_settings(path).theme == "dark"
    assert path.exists()
    assert not (tmp_path / "settings.toml.bad").exists()


def test_the_microphone_defaults_to_windows_default_and_round_trips(tmp_path: Path) -> None:
    assert Settings().mic_name == ""
    path = tmp_path / "settings.toml"
    save_settings(path, Settings(mic_name="Headset (realme Buds Air7)"))
    assert load_settings(path).mic_name == "Headset (realme Buds Air7)"


def test_only_changed_values_are_saved_so_new_defaults_still_apply(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    save_settings(path, Settings(mic_name="Headset (Buds)"))
    assert tomllib.loads(path.read_text(encoding="utf-8")) == {"mic_name": "Headset (Buds)"}
    assert load_settings(path) == Settings(mic_name="Headset (Buds)")
    save_settings(path, Settings(llm=LlmSettings(model="qwen3.5:9b")))
    assert tomllib.loads(path.read_text(encoding="utf-8")) == {"llm": {"model": "qwen3.5:9b"}}


def test_ask_settings_defaults() -> None:
    s = LlmSettings()
    assert (s.ask_keep_alive, s.ask_output_tokens) == ("5m", 1024)


def test_the_owner_name_is_kept_as_typed_but_tidy() -> None:
    assert clean_owner_name("Sam") == "Sam"
    assert clean_owner_name("  Sam   Rivera  ") == "Sam Rivera"
    assert clean_owner_name("Zoë Ñúñez-Ó'Brien") == "Zoë Ñúñez-Ó'Brien"
    assert clean_owner_name("") == "" and clean_owner_name("   ") == ""
    assert clean_owner_name("x" * OWNER_NAME_MAX) == "x" * OWNER_NAME_MAX
    assert clean_owner_name("x" * (OWNER_NAME_MAX + 1)) is None
    assert clean_owner_name("Sam\x1b[31m") is None  # no control characters


def test_the_owner_name_round_trips_and_a_bad_one_means_none(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    save_settings(path, Settings(owner_name="Sam Rivera"))
    assert load_settings(path).owner_name == "Sam Rivera"
    too_long = "x" * (OWNER_NAME_MAX + 20)
    path.write_text(f'theme = "dark"\nowner_name = "{too_long}"\n', encoding="utf-8")
    loaded = load_settings(path)
    assert (loaded.owner_name, loaded.theme) == ("", "dark")  # the rest of the file stays


def test_web_answers_default_off(tmp_path: Path) -> None:
    assert Settings().web_answers is False
    path = tmp_path / "settings.toml"
    path.write_text('theme = "dark"\nweb_answers = "yes"\n', encoding="utf-8")
    loaded = load_settings(path)
    assert (loaded.web_answers, loaded.theme) == (False, "dark")
    save_settings(path, Settings(web_answers=True))
    assert load_settings(path).web_answers is True


def test_talk_settings_round_trip_and_defaults_are_not_written(tmp_path: Path) -> None:
    assert (Settings().talk.voice, Settings().talk.starts_in) == ("voice-1", "general")
    path = tmp_path / "settings.toml"
    save_settings(path, Settings(talk=TalkSettings(voice="voice-3")))
    assert tomllib.loads(path.read_text(encoding="utf-8")) == {"talk": {"voice": "voice-3"}}
    assert load_settings(path).talk == TalkSettings(voice="voice-3")


@pytest.mark.parametrize(
    ("written", "talk"),
    [
        ('[talk]\nvoice = 3\nstarts_in = "meetings"\n', TalkSettings(starts_in="meetings")),
        ('[talk]\nvoice = "voice-2"\nstarts_in = "web"\n', TalkSettings(voice="voice-2")),
        ('[talk]\nvoice = "voice-2"\nstarts_in = ["x"]\n', TalkSettings(voice="voice-2")),
        ("talk = 5\n", TalkSettings()),
    ],
)
def test_a_wrong_talk_value_falls_back_alone(
    tmp_path: Path, written: str, talk: TalkSettings
) -> None:
    path = tmp_path / "settings.toml"
    path.write_text(f'theme = "dark"\n{written}', encoding="utf-8")
    loaded = load_settings(path)
    assert (loaded.talk, loaded.theme) == (talk, "dark")
    assert not (tmp_path / "settings.toml.bad").exists()
