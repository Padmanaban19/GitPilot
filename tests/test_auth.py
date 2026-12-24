import subprocess
from types import SimpleNamespace

import pytest

from devops_gitpilot.github.auth import get_github_token


def test_get_github_token_from_environment(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "environment-token")

    def fail_if_called(*args, **kwargs):
        pytest.fail("GitHub CLI should not be called.")

    monkeypatch.setattr(subprocess, "run", fail_if_called)

    assert get_github_token() == "environment-token"


def test_get_github_token_from_github_cli(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout="cli-token\n"
        ),
    )

    assert get_github_token() == "cli-token"


def test_get_github_token_when_cli_is_missing(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    def raise_file_not_found(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "run", raise_file_not_found)

    with pytest.raises(RuntimeError, match="GitHub authentication required"):
        get_github_token()


def test_get_github_token_when_cli_authentication_fails(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    def raise_command_error(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "gh")

    monkeypatch.setattr(subprocess, "run", raise_command_error)

    with pytest.raises(RuntimeError, match="GitHub authentication required"):
        get_github_token()


def test_get_github_token_when_cli_returns_empty_output(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(stdout="  \n"),
    )

    with pytest.raises(RuntimeError, match="GitHub authentication required"):
        get_github_token()


def test_get_github_token_prefers_environment_over_cli(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "preferred-token")

    def fail_if_called(*args, **kwargs):
        pytest.fail("GitHub CLI should not be called.")

    monkeypatch.setattr(subprocess, "run", fail_if_called)

    assert get_github_token() == "preferred-token"


def test_get_github_token_invokes_gh_safely(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    captured = {}

    def mock_run(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return SimpleNamespace(stdout="cli-token\n")

    monkeypatch.setattr(subprocess, "run", mock_run)

    assert get_github_token() == "cli-token"

    assert captured["args"] == ["gh", "auth", "token"]
    assert captured["kwargs"]["capture_output"] is True
    assert captured["kwargs"]["text"] is True
    assert captured["kwargs"]["check"] is True