"""Tests for the command-line interface."""

from io import StringIO
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from transip.exceptions import TransIPHTTPError

from transip_ddns import __version__
from transip_ddns.cli import (
    EXIT_CONFIG_ERROR,
    EXIT_OK,
    EXIT_RUNTIME_ERROR,
    main,
    resolve_config_path,
)
from transip_ddns.config import CONFIG_ENV_VAR, DEFAULT_CONFIG_PATH
from transip_ddns.updater import UpdaterError


def _write_valid_setup(tmp_path: Path, *, global_key: bool | None = None) -> Path:
    key_path = tmp_path / "private.key"
    key_path.write_text("FAKE-PRIVATE-KEY\n", encoding="utf-8")
    transip_cfg: dict = {
        "login": "example-user",
        "privateKeyPath": str(key_path),
    }
    if global_key is not None:
        transip_cfg["globalKey"] = global_key
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "transip": transip_cfg,
                "domainsToCheck": {
                    "domains": [
                        {
                            "domain": "example.com",
                            "dnsEntries": [{"name": "@", "type": "A"}],
                        }
                    ]
                },
                "wanCheckURL": "https://icanhazip.com",
            }
        ),
        encoding="utf-8",
    )
    return cfg_path


def test_config_path_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(CONFIG_ENV_VAR, raising=False)
    assert resolve_config_path(None) == DEFAULT_CONFIG_PATH

    monkeypatch.setenv(CONFIG_ENV_VAR, "/env/config.json")
    assert resolve_config_path(None) == "/env/config.json"
    assert resolve_config_path("/flag/config.json") == "/flag/config.json"


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])

    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert __version__ in captured.out


def test_missing_config_returns_exit_2(tmp_path: Path) -> None:
    out, err = StringIO(), StringIO()
    code = main(["--config", str(tmp_path / "missing.json")], out=out, err=err)

    assert code == EXIT_CONFIG_ERROR
    lines = err.getvalue().strip().splitlines()
    assert len(lines) == 1
    assert "Config file not found" in lines[0]


def test_bad_json_returns_exit_2(tmp_path: Path) -> None:
    cfg = tmp_path / "bad.json"
    cfg.write_text("{not valid json", encoding="utf-8")
    out, err = StringIO(), StringIO()

    code = main(["--config", str(cfg)], out=out, err=err)

    assert code == EXIT_CONFIG_ERROR
    lines = err.getvalue().strip().splitlines()
    assert len(lines) == 1
    assert "Invalid JSON" in lines[0]


def test_missing_key_returns_exit_2(tmp_path: Path) -> None:
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"transip": {}}), encoding="utf-8")
    out, err = StringIO(), StringIO()

    code = main(["--config", str(cfg)], out=out, err=err)

    assert code == EXIT_CONFIG_ERROR
    lines = err.getvalue().strip().splitlines()
    assert len(lines) == 1
    assert "transip.login" in lines[0]


def test_invalid_wan_returns_exit_1_and_no_update(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_path = _write_valid_setup(tmp_path)
    response = MagicMock()
    response.text = "<html>error</html>"
    response.raise_for_status.return_value = None
    monkeypatch.setattr("transip_ddns.updater.requests.get", MagicMock(return_value=response))
    mock_transip = MagicMock()
    monkeypatch.setattr("transip_ddns.updater.transip.TransIP", mock_transip)

    out, err = StringIO(), StringIO()
    code = main(["--config", str(cfg_path)], out=out, err=err)

    assert code == EXIT_RUNTIME_ERROR
    mock_transip.assert_not_called()
    lines = err.getvalue().strip().splitlines()
    assert len(lines) == 1
    assert "Invalid IPv4 address" in lines[0]


def test_transip_401_returns_exit_1_single_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_path = _write_valid_setup(tmp_path)
    response = MagicMock()
    response.text = "203.0.113.10\n"
    response.raise_for_status.return_value = None
    monkeypatch.setattr("transip_ddns.updater.requests.get", MagicMock(return_value=response))
    monkeypatch.setattr(
        "transip_ddns.updater.transip.TransIP",
        MagicMock(
            side_effect=TransIPHTTPError(
                message="Remote IP is not authorized for this request",
                response_code=401,
            )
        ),
    )

    out, err = StringIO(), StringIO()
    code = main(["--config", str(cfg_path)], out=out, err=err)

    assert code == EXIT_RUNTIME_ERROR
    lines = err.getvalue().strip().splitlines()
    assert len(lines) == 1
    assert "401: Remote IP is not authorized for this request" in lines[0]
    assert "Traceback" not in err.getvalue()


def test_debug_flag_prints_traceback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_path = _write_valid_setup(tmp_path)
    monkeypatch.setattr(
        "transip_ddns.cli.update_dns",
        MagicMock(side_effect=UpdaterError("boom")),
    )

    out, err = StringIO(), StringIO()
    code = main(["--config", str(cfg_path), "--debug"], out=out, err=err)

    assert code == EXIT_RUNTIME_ERROR
    assert "Traceback" in err.getvalue()
    assert "UpdaterError: boom" in err.getvalue()


def test_oneshot_success_via_env_var(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_path = _write_valid_setup(tmp_path, global_key=True)
    monkeypatch.setenv(CONFIG_ENV_VAR, str(cfg_path))
    response = MagicMock()
    response.text = "203.0.113.99\n"
    response.raise_for_status.return_value = None
    monkeypatch.setattr("transip_ddns.updater.requests.get", MagicMock(return_value=response))

    domain = MagicMock()
    domain.dns.list.return_value = [
        SimpleNamespace(name="@", type="A", content="198.51.100.1", expire=300)
    ]
    client = MagicMock()
    client.domains.get.return_value = domain
    mock_transip = MagicMock(return_value=client)
    monkeypatch.setattr("transip_ddns.updater.transip.TransIP", mock_transip)

    out, err = StringIO(), StringIO()
    code = main([], out=out, err=err)

    assert code == EXIT_OK
    assert err.getvalue() == ""
    mock_transip.assert_called_once_with(
        "example-user",
        private_key="FAKE-PRIVATE-KEY\n",
        global_key=True,
    )
    domain.dns.update.assert_called_once()


def test_loop_mode_continues_after_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_path = _write_valid_setup(tmp_path)
    calls: list[int] = []

    def fake_update(_config, *, out=None):
        calls.append(len(calls) + 1)
        if len(calls) == 1:
            raise UpdaterError("temporary failure")
        return 0

    sleep_calls: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)
        if len(sleep_calls) >= 2:
            raise KeyboardInterrupt

    monkeypatch.setattr("transip_ddns.cli.update_dns", fake_update)
    monkeypatch.setattr("transip_ddns.cli.time.sleep", fake_sleep)

    out, err = StringIO(), StringIO()
    code = main(["--config", str(cfg_path), "--interval", "5"], out=out, err=err)

    assert code == EXIT_OK
    assert calls == [1, 2]
    assert sleep_calls == [300.0, 300.0]
    assert "temporary failure" in err.getvalue()


@pytest.mark.parametrize("bad_interval", ["0", "-5", "abc", "nan", "inf"])
def test_invalid_interval_rejected(bad_interval: str) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--interval", bad_interval])

    assert exc_info.value.code == 2
