# -*- coding: utf-8 -*-
"""
Tests for EcoSimpy.scenarioFormat (normalization of scenarios.json)

Unit : normalize_parameters, normalize_vars, normalize_entities_init,
       normalize_scenario, normalize_scenarios, normalize_scenarios_defs
"""

import copy

import pytest

from EcoSimpy.scenarioFormat import (normalize_parameters, normalize_vars,
                                     normalize_entities_init, normalize_scenario,
                                     normalize_scenarios, normalize_scenarios_defs)


class TestNormalizeParameters:
    @pytest.mark.parametrize("empty", [None, [], {}])
    def test_empty(self, empty):
        assert normalize_parameters(empty) == {}

    def test_dict_copied(self):
        params = {"no_of_runs": 3}
        result = normalize_parameters(params)
        assert result == params and result is not params

    def test_list_format(self):
        params = [{"parameter_name": "no_of_runs", "parameter_value": 3},
                  {"parameter_name": "step_unit", "parameter_value": "step"}]
        assert normalize_parameters(params) == {"no_of_runs": 3, "step_unit": "step"}


class TestNormalizeVars:
    @pytest.mark.parametrize("empty", [None, [], {}])
    def test_empty(self, empty):
        assert normalize_vars(empty) == {}

    def test_dict_gets_var_name(self):
        assert normalize_vars({"c": {"var_value": 1}}) == {
            "c": {"var_value": 1, "var_name": "c"}}

    def test_list_keyed_by_var_name(self):
        result = normalize_vars([{"var_name": "c", "var_value": 1},
                                 {"var_name": "k", "var_value": 2}])
        assert result == {"c": {"var_name": "c", "var_value": 1},
                          "k": {"var_name": "k", "var_value": 2}}

    def test_list_duplicates_last_wins_and_warn(self, capsys):
        result = normalize_vars([{"var_name": "c", "var_value": 1},
                                 {"var_name": "c", "var_value": 2}], "Firm")
        assert result["c"]["var_value"] == 2
        out = capsys.readouterr().out
        assert "more than once" in out and "Firm" in out

    def test_input_not_mutated(self):
        vars_def = {"c": {"var_value": 1}}
        normalize_vars(vars_def)
        assert vars_def == {"c": {"var_value": 1}}


class TestNormalizeEntitiesInit:
    @pytest.mark.parametrize("empty", [None, {}])
    def test_empty(self, empty):
        assert normalize_entities_init(empty) == {}

    def test_mixed_formats(self):
        result = normalize_entities_init({
            "Firm": [{"var_name": "c", "var_value": 1}],
            "Household": {"w": {"var_value": 2}},
        })
        assert result == {"Firm": {"c": {"var_name": "c", "var_value": 1}},
                          "Household": {"w": {"var_name": "w", "var_value": 2}}}

    def test_entity_without_vars(self):
        assert normalize_entities_init({"Firm": None}) == {"Firm": {}}


class TestNormalizeScenario:
    def test_defaults(self):
        assert normalize_scenario({}) == {
            "scenario_type": "Scenario",
            "scenario_parameters": {},
            "scenario_variables": {},
            "spaces_init": {},
            "agents_init": {},
        }

    def test_scenario_type_kept(self):
        assert normalize_scenario({"scenario_type": "MyScn"})["scenario_type"] == "MyScn"

    def test_only_known_keys_returned(self):
        result = normalize_scenario({"scenario_name": "S1", "extra": 1})
        assert set(result) == {"scenario_type", "scenario_parameters",
                               "scenario_variables", "spaces_init", "agents_init"}


class TestNormalizeScenarios:
    @pytest.mark.parametrize("empty", [None, [], {}])
    def test_empty(self, empty):
        assert normalize_scenarios(empty) == {}

    def test_list_keyed_by_scenario_name(self):
        result = normalize_scenarios([{"scenario_name": "A"}, {"scenario_name": "B"}])
        assert list(result) == ["A", "B"]

    def test_list_duplicates_warn(self, capsys):
        normalize_scenarios([{"scenario_name": "A"}, {"scenario_name": "A"}])
        assert "more than once" in capsys.readouterr().out

    def test_dict_format(self):
        result = normalize_scenarios({"A": {"scenario_parameters": {"x": 1}}})
        assert result["A"]["scenario_parameters"] == {"x": 1}


class TestNormalizeScenariosDefs:
    @pytest.mark.parametrize("value", [None, [], "text"])
    def test_non_dict_passthrough(self, value):
        assert normalize_scenarios_defs(value) is value

    def test_old_and_new_formats_are_equivalent(self, defs):
        assert (normalize_scenarios_defs(defs.old_scenarios())
                == normalize_scenarios_defs(defs.new_scenarios()))

    def test_idempotent(self, defs):
        once = normalize_scenarios_defs(defs.old_scenarios())
        assert normalize_scenarios_defs(once) == once

    def test_other_keys_kept(self):
        result = normalize_scenarios_defs({"scenarios": [], "comment": "x"})
        assert result == {"scenarios": {}, "comment": "x"}

    def test_input_not_mutated(self, defs):
        scenarios = defs.old_scenarios()
        original = copy.deepcopy(scenarios)
        normalize_scenarios_defs(scenarios)
        assert scenarios == original
