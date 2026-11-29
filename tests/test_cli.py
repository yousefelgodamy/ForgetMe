import json

from unexist.cli import main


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
