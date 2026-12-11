# -*- coding: utf-8 -*-
"""
Tests for utils/convert_var_dist.py (conversion of var_dist expressions)
"""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "utils" / "convert_var_dist.py"
spec = importlib.util.spec_from_file_location("convert_var_dist", SCRIPT)
cvd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cvd)


@pytest.mark.parametrize("expression, description", [
    ("np.random.lognormal(1.608189, 0.049969)",
     {"distribution": "lognormal", "parameters": {"mean": 1.608189, "sigma": 0.049969}}),
    ("np.random.lognormal(-1.144261, 0.049969)",
     {"distribution": "lognormal", "parameters": {"mean": -1.144261, "sigma": 0.049969}}),
    ("np.random.uniform(low=0.0, high=1.0)",
     {"distribution": "uniform", "parameters": {"low": 0.0, "high": 1.0}}),
    ("np.random.uniform()", {"distribution": "uniform", "parameters": {}}),
    ("np.random.randint(10)", {"distribution": "randint", "parameters": {"low": 10}}),
    ("np.random.choice(a=[1, 2, 3], p=[0.2, 0.3, 0.5])",
     {"distribution": "choice", "parameters": {"a": [1, 2, 3], "p": [0.2, 0.3, 0.5]}}),
    ("np.random.multinomial(10, [0.2, 0.8])",
     {"distribution": "multinomial", "parameters": {"n": 10, "pvals": [0.2, 0.8]}}),
    ("bool(np.random.random() < 0.08)",
     {"distribution": "bernoulli", "parameters": {"p": 0.08}}),
    (" np.random.poisson(lam=4) ", {"distribution": "poisson", "parameters": {"lam": 4}}),
])
def test_parse_expression(expression, description):
    assert cvd.parse_expression(expression) == description
    assert cvd.same_draws(expression.strip(), description)


@pytest.mark.parametrize("expression", [
    "5 * 2",
    "5 * np.random.uniform(0, 1)",
    "np.random.uniform(0, x)",
    "np.random.standard_t(3)",
    "np.random.uniform(0, 1, 2, 3)",
    "np.random.normal(mean=1)",
    "numpy.random.normal(0, 1)",
    "bool(np.random.random() > 0.5)",
    "np.random.uniform(**d)",
    "np.random.uniform(0,",
    "__import__('os').system('echo hi')",
])
def test_not_convertible(expression):
    with pytest.raises(ValueError):
        cvd.parse_expression(expression)


def _scenarios(var_dist):
    return {"scenarios": {"S1": {
        "scenario_parameters": {"no_of_runs": 1},
        "agents_init": {"Firm": {
            "k": {"var_type": "stochastic", "var_dist": var_dist, "observed": True,
                  "description": "descrição"},
            "c": {"var_type": "deterministic", "var_value": 1},
        }},
    }}}


def test_convert_changes_only_var_dist():
    data = _scenarios("np.random.normal(0, 1)")
    report = cvd.convert(data)
    var = data["scenarios"]["S1"]["agents_init"]["Firm"]["k"]
    assert var == {"var_type": "stochastic",
                   "var_dist": {"distribution": "normal", "parameters": {"loc": 0, "scale": 1}},
                   "observed": True, "description": "descrição"}
    assert data["scenarios"]["S1"]["agents_init"]["Firm"]["c"] == {
        "var_type": "deterministic", "var_value": 1}
    assert [(p, d is not None) for p, _, d, _ in report] == [
        (("scenarios", "S1", "agents_init", "Firm", "k"), True)]


def test_convert_keeps_unconvertible_expression():
    data = _scenarios("5 * np.random.uniform(0, 1)")
    [(_, expression, description, reason)] = cvd.convert(data)
    assert description is None and reason
    assert data["scenarios"]["S1"]["agents_init"]["Firm"]["k"]["var_dist"] == expression


def test_convert_old_list_format():
    data = {"agents_init": [{"agent_type": "Firm", "agent_vars": [
        {"var_name": "k", "var_type": "stochastic", "var_dist": "np.random.uniform(0, 1)"}]}]}
    cvd.convert(data)
    assert data["agents_init"][0]["agent_vars"][0]["var_dist"]["distribution"] == "uniform"


def test_convert_leaves_dicts_alone():
    description = {"distribution": "uniform", "parameters": [0, 1]}
    data = _scenarios(dict(description))
    assert cvd.convert(data) == []
    assert data["scenarios"]["S1"]["agents_init"]["Firm"]["k"]["var_dist"] == description


def test_main_report_only_writes_nothing(tmp_path, capsys):
    source = tmp_path / "scenarios.json"
    text = json.dumps(_scenarios("np.random.normal(0, 1)"))
    source.write_text(text, encoding="utf-8")
    assert cvd.main([str(source)]) == 0
    assert source.read_text(encoding="utf-8") == text
    assert "nothing written" in capsys.readouterr().out


def test_main_output(tmp_path):
    source, target = tmp_path / "scenarios.json", tmp_path / "new.json"
    source.write_text(json.dumps(_scenarios("np.random.normal(0, 1)")), encoding="utf-8")
    assert cvd.main([str(source), "-o", str(target)]) == 0
    text = target.read_text(encoding="utf-8")
    assert "descrição" in text  # ensure_ascii=False
    var = json.loads(text)["scenarios"]["S1"]["agents_init"]["Firm"]["k"]
    assert var["var_dist"]["distribution"] == "normal"


def test_main_in_place_with_backup(tmp_path):
    source = tmp_path / "scenarios.json"
    original = json.dumps(_scenarios("np.random.normal(0, 1)"))
    source.write_text(original, encoding="utf-8")
    assert cvd.main([str(source), "--in-place"]) == 0
    assert (tmp_path / "scenarios.json.bak").read_text(encoding="utf-8") == original
    assert isinstance(json.loads(source.read_text())["scenarios"]["S1"]["agents_init"]
                      ["Firm"]["k"]["var_dist"], dict)


def test_main_exit_1_when_something_kept(tmp_path):
    source = tmp_path / "scenarios.json"
    source.write_text(json.dumps(_scenarios("5 * np.random.uniform(0, 1)")), encoding="utf-8")
    assert cvd.main([str(source), "--in-place"]) == 1
    assert not (tmp_path / "scenarios.json.bak").exists()


def test_main_output_needs_one_file(tmp_path):
    with pytest.raises(SystemExit):
        cvd.main(["a.json", "b.json", "-o", str(tmp_path / "x.json")])
