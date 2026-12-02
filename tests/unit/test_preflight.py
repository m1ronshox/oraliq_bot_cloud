"""Tests for deployment environment validation."""

import pytest

from bot.preflight import HOSTED_DATABASE_MESSAGE, main, validate_environment


def test_missing_variables_are_reported_by_name_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    assert main() == 1

    output = capsys.readouterr().err
    assert "BOT_TOKEN" in output
    assert "DATABASE_URL" in output
    assert "recognizable-password" not in output


def test_localhost_fails_in_hosted_environment(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BOT_TOKEN", "fake-token")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://fake-user:recognizable-password@localhost:5432/cloud",
    )
    monkeypatch.setenv("RENDER", "true")

    assert main() == 1

    output = capsys.readouterr().err
    assert output.strip() == HOSTED_DATABASE_MESSAGE
    assert "fake-user" not in output
    assert "recognizable-password" not in output
    assert "fake-token" not in output


def test_localhost_is_allowed_locally_and_with_explicit_override(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BOT_TOKEN", "fake-token")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://fake-user:recognizable-password@localhost:5432/cloud",
    )

    assert main() == 0
    assert (
        "OK: dialect=postgresql host=localhost port=5432 database=cloud"
        in capsys.readouterr().out
    )

    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("ALLOW_LOCAL_DATABASE", "1")
    assert validate_environment().host == "localhost"
    output = capsys.readouterr().out + capsys.readouterr().err
    assert "fake-user" not in output
    assert "recognizable-password" not in output
    assert "fake-token" not in output


def test_render_database_host_passes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BOT_TOKEN", "fake-token")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://fake-user:recognizable-password@dpg-abc-a:5432/cloud",
    )
    monkeypatch.setenv("RENDER", "true")

    assert main() == 0
    output = capsys.readouterr().out
    assert "OK: dialect=postgresql host=dpg-abc-a port=5432 database=cloud" in output
    assert "fake-user" not in output
    assert "recognizable-password" not in output
    assert "fake-token" not in output


def test_sqlite_is_accepted_locally_and_warns_when_hosted(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BOT_TOKEN", "fake-token")
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///./dev.db")

    assert main() == 0
    local_output = capsys.readouterr().out
    assert "WARNING" not in local_output
    assert "OK: dialect=sqlite host=local port=- database=./dev.db" in local_output

    monkeypatch.setenv("PORT", "10000")
    assert main() == 0
    hosted_output = capsys.readouterr().out
    assert (
        "WARNING: SQLite uses ephemeral hosted storage; data will be lost."
        in hosted_output
    )
    assert "fake-token" not in hosted_output
