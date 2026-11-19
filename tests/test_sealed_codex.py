import pytest

from knockout import sealed_codex


def test_config_disables_context_sources():
    args = " ".join(sealed_codex._config_args("codex"))
    assert "mcp_servers={}" in args
    assert "skills.include_instructions=false" in args
    for feature in ("apps", "plugins", "hooks", "shell_tool", "multi_agent", "computer_use"):
        assert f"features.{feature}=false" in args
    assert '":root"="deny"' in args and "network={enabled=false}" in args


def test_verify_rejects_leaked_context(monkeypatch):
    monkeypatch.setattr(sealed_codex, "render_prompt_input",
                        lambda *a, **k: "notes for Arnold from /Users/someone")
    with pytest.raises(RuntimeError, match="leaks context"):
        sealed_codex.verify_prompt_input("m", "low")


def test_verify_accepts_clean_prompt(monkeypatch):
    monkeypatch.setattr(sealed_codex, "render_prompt_input",
                        lambda *a, **k: "You are a coding agent. A SKILL.md may exist.")
    size, _ = sealed_codex.verify_prompt_input("m", "low")
    assert size > 0
