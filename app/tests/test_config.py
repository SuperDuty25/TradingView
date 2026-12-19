import pytest

from smcdesk.config import DEFAULTS, ConfigError, config_hash, merge_config, public_schema, validate_config


def test_defaults_are_valid_and_include_all_engine_parameters():
    cfg = validate_config(DEFAULTS)
    assert cfg["symbol"] == "BTCUSDT" and cfg["chartTf"] == "15m" and cfg["htfTf"] == "4h"
    assert cfg["apal"] == 5 and cfg["riesgoPct"] == 1.0 and cfg["capital"] == 200.0
    names = {f["name"] for g in public_schema()["groups"] for f in g["fields"]}
    assert {"eqTol", "apal", "usarBE", "kzLon", "comision", "slipTicks", "tick", "capital"} <= names
    assert len(names) == 40


def test_leverage_50_is_allowed_as_cap_but_51_is_not():
    cfg = validate_config({**DEFAULTS, "apal": 50})
    assert cfg["apal"] == 50
    with pytest.raises(ConfigError) as e:
        validate_config({**DEFAULTS, "apal": 51})
    assert e.value.field == "apal"


@pytest.mark.parametrize("key,value", [("symbol", "DOGEUSDT"), ("riskPct", 2), ("usarBE", 1), ("htfLen", 1.5), ("capital", True)])
def test_rejects_unknown_or_wrong_types(key, value):
    with pytest.raises(ConfigError):
        validate_config({**DEFAULTS, key: value})


def test_requires_chart_timeframe_below_htf():
    with pytest.raises(ConfigError) as e:
        merge_config(DEFAULTS, {"chartTf": "4h", "htfTf": "4h"})
    assert e.value.field == "chartTf"


def test_session_validation_and_timezone():
    with pytest.raises(ConfigError):
        merge_config(DEFAULTS, {"kzNy": "25:00-26:00"})
    with pytest.raises(ConfigError):
        merge_config(DEFAULTS, {"kzNy": "2300-0100"})
    with pytest.raises(ConfigError):
        merge_config(DEFAULTS, {"kzLonOn": "sí"})
    assert merge_config(DEFAULTS, {"kzNy": "0700-1000"})["kzNy"] == "0700-1000"


def test_hash_is_stable_and_merge_does_not_mutate_baseline():
    cfgb = dict(DEFAULTS)
    c1 = merge_config(cfg := dict(DEFAULTS), {"apal": 20, "riesgoPct": 0.5})
    assert c1["apal"] == 20 and c1["riesgoPct"] == 0.5 and cfg["apal"] == 5
    assert config_hash(validate_config(DEFAULTS)) == config_hash(DEFAULTS)
    assert config_hash(c1) != config_hash(DEFAULTS)

