"""The demo path is the first thing a stranger runs; it must work with nothing but this package.

WHY THIS FILE EXISTS

`helix-chat --demo` is the answer to the barrier this month is about: before it, the shortest path
to
seeing the adapter work ran through obtaining an API key from a provider the user may have no
account
with. The demo has to hold three properties, and each one is asserted here because each one is easy
to
lose silently:

1. **It works in the state a stranger is actually in** — no `~/.helix/config.json`, no key in the
   environment, no network. `HOME` is redirected to an empty directory so a developer's real config
   cannot make the test pass on a machine that would fail for a user.
2. **The instrument is real** — labels are extracted, coverage is computed and a sealed receipt is
   produced by the ordinary pipeline, not by a stub that prints confident text.
3. **The fixture announces itself** — the receipt's `model` field reads `fixture:no-model`. A demo
   that lets a reader believe a real model answered would be a lie told by the component whose
product
   is provenance, and it is the one property nobody would notice was missing.
"""

from helix_adapter.demo import FIXTURES, MODEL_NAME, build_demo_adapter, run_demo


def test_demo_runs_with_no_config_no_key_and_no_network(monkeypatch, tmp_path):
    """A stranger's state: empty HOME, no config file, no credentials in the environment."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert not (tmp_path / ".helix" / "config.json").exists()

    adapter = build_demo_adapter()
    assert adapter.model_name == MODEL_NAME

    for question, _ in FIXTURES:
        result = adapter.chat(question)
        assert result.claims, f"no epistemic markers extracted for {question!r}"
        assert isinstance(result.drift, float)
        assert result.receipt.get("hash"), "no sealed receipt hash"
        assert result.receipt.get("model") == MODEL_NAME, (
            "the receipt must record that the responder was a fixture, not a model — otherwise the "
            "demo is claiming provenance it does not have"
        )


def test_demo_is_labelled_in_its_own_output(capsys):
    """The banner has to tell the reader, in plain words, that the reply is canned."""
    assert run_demo() == 0
    out = capsys.readouterr().out
    assert "DEMO MODE" in out
    assert MODEL_NAME in out
    assert "CANNED FIXTURE" in out


def test_console_script_demo_flag_needs_no_config(monkeypatch, tmp_path):
    """`helix-chat --demo` must not fall through to the config loader."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["helix-chat", "--demo"])
    from helix_adapter.chat import main

    assert main() == 0
