from __future__ import annotations

import pytest
from smcdesk.config import ConfigError, DEFAULTS, validate_config


def test_max_horas_zero_is_unlimited_and_negative_is_rejected():
    cfg = validate_config({**DEFAULTS, "maxHoras": 0})
    assert cfg["maxHoras"] == 0
    with pytest.raises(ConfigError) as exc:
        validate_config({**DEFAULTS, "maxHoras": -1})
    assert exc.value.field == "maxHoras"


def test_backtest_zero_max_horas_does_not_exit_on_first_bar(monkeypatch):
    from tools import backtest_lab
    captured = {}
    monkeypatch.setattr(backtest_lab.sb, "backtest", lambda data, cfg: (captured.update(cfg=dict(cfg)) or ([], {})))
    monkeypatch.setattr(backtest_lab.sb, "stats", lambda trades, capital: {"n": 0})
    data = ([0, 1, 2], [1.0, 1.0, 1.0], [1.1, 1.1, 1.1], [0.9, 0.9, 0.9], [1.0, 1.0, 1.0])
    backtest_lab._CACHE.clear(); backtest_lab.run(data, {"maxHoras": 0})
    assert captured["cfg"]["maxHoras"] > 720