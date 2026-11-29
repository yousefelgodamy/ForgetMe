import json

from forgetme.cli import main, parser


def test_offline_commands_and_profile_redaction(store, profile, capsys):
    store.save_profile(profile)
    assert main(["--data-dir", str(store.data_dir), "status"]) == 0
    assert profile.full_name not in capsys.readouterr().out
    assert main(["--data-dir", str(store.data_dir), "sites"]) == 0
    assert "whitepages" in capsys.readouterr().out


def test_configuration_errors_do_not_dump_contents(store, capsys):
    (store.data_dir / "sites.json").write_text('{"private value": "SECRET"')
    assert main(["--data-dir", str(store.data_dir), "sites"]) == 1
    output = capsys.readouterr()
    assert "SECRET" not in output.err and "Traceback" not in output.err


def test_profile_via_prompts(store, monkeypatch):
    responses = iter(["Example Person", "Albany", "NY", "", "", "", ""])
    monkeypatch.setattr("builtins.input", lambda _: next(responses))
    assert main(["--data-dir", str(store.data_dir), "profile"]) == 0
    assert store.profile().full_name == "Example Person"


def test_old_data_directory_setting_survives_rename(monkeypatch, tmp_path):
    old = tmp_path / "existing-private"
    new = tmp_path / "selected-private"
    monkeypatch.delenv("FORGETME_DATA_DIR", raising=False)
    monkeypatch.setenv("UNEXIST_DATA_DIR", str(old))
    assert parser().parse_args(["status"]).data_dir == old
    monkeypatch.setenv("FORGETME_DATA_DIR", str(new))
    assert parser().parse_args(["status"]).data_dir == new
