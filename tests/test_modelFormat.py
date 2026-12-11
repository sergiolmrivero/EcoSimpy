# -*- coding: utf-8 -*-
"""
Tests for EcoSimpy.modelFormat (normalization of model.json)

Smoke : importability
Unit  : _by_name, normalize_simulation_parameters, normalize_schedule,
        normalize_spaces, normalize_agent_spaces, normalize_agent_def,
        normalize_agents, group_agents_by_type_and_role, active_spaces,
        normalize_model_defs
"""

import copy

import pytest

from EcoSimpy.modelFormat import (_by_name, normalize_simulation_parameters,
                                  normalize_schedule, normalize_spaces,
                                  normalize_agent_spaces, normalize_agent_def,
                                  normalize_agents, active_spaces,
                                  group_agents_by_type_and_role,
                                  normalize_model_defs, DEFAULT_ROLE)


# ===========================================================================
# _by_name
# ===========================================================================

class TestByName:
    @pytest.mark.parametrize("empty", [None, [], {}])
    def test_empty_gives_empty_dict(self, empty):
        assert _by_name(empty, "space_name", "Space") == {}

    def test_list_is_keyed_by_name(self):
        defs = [{"space_name": "A", "x": 1}, {"space_name": "B", "x": 2}]
        assert _by_name(defs, "space_name", "Space") == {
            "A": {"space_name": "A", "x": 1},
            "B": {"space_name": "B", "x": 2},
        }

    def test_dict_gets_its_name_field(self):
        assert _by_name({"A": {"x": 1}}, "space_name", "Space") == {
            "A": {"x": 1, "space_name": "A"}}

    def test_dict_key_overrides_name_field(self):
        result = _by_name({"A": {"space_name": "other"}}, "space_name", "Space")
        assert result["A"]["space_name"] == "A"

    def test_duplicate_names_last_wins_and_warns(self, capsys):
        defs = [{"space_name": "A", "x": 1}, {"space_name": "A", "x": 2}]
        assert _by_name(defs, "space_name", "Space") == {"A": {"space_name": "A", "x": 2}}
        assert "defined more than once" in capsys.readouterr().out

    def test_input_is_not_mutated(self):
        defs = [{"space_name": "A"}]
        original = copy.deepcopy(defs)
        _by_name(defs, "space_name", "Space")["A"]["new"] = 1
        assert defs == original


# ===========================================================================
# normalize_simulation_parameters
# ===========================================================================

class TestSimulationParameters:
    @pytest.mark.parametrize("empty", [None, [], {}])
    def test_empty(self, empty):
        assert normalize_simulation_parameters(empty) == {}

    def test_dict_is_copied(self):
        params = {"a": 1}
        result = normalize_simulation_parameters(params)
        assert result == {"a": 1} and result is not params

    def test_list_format(self):
        params = [{"parameter_name": "a", "parameter_value": 1},
                  {"parameter_name": "b", "parameter_value": "x"}]
        assert normalize_simulation_parameters(params) == {"a": 1, "b": "x"}


# ===========================================================================
# normalize_schedule
# ===========================================================================

class TestNormalizeSchedule:
    def test_single_schedule_dict(self):
        result = normalize_schedule({"schedule_type": "MixedSchedule",
                                     "schedule_name": "S"})
        assert result == {"S": {"schedule_type": "MixedSchedule", "schedule_name": "S"}}

    def test_list_format(self):
        result = normalize_schedule([{"schedule_type": "EventSchedule",
                                      "schedule_name": "P"}])
        assert list(result) == ["P"]
        assert result["P"]["schedule_type"] == "EventSchedule"

    def test_dict_by_name_format(self):
        result = normalize_schedule({"S": {"schedule_type": "MixedSchedule"}})
        assert result == {"S": {"schedule_type": "MixedSchedule", "schedule_name": "S"}}

    def test_none(self):
        assert normalize_schedule(None) == {}


# ===========================================================================
# normalize_spaces
# ===========================================================================

class TestNormalizeSpaces:
    def test_space_type_defaults_to_name(self):
        assert normalize_spaces({"Market": {}})["Market"] == {
            "space_name": "Market", "space_type": "Market"}

    def test_explicit_space_type_kept(self):
        result = normalize_spaces({"M1": {"space_type": "Market"}})
        assert result["M1"]["space_type"] == "Market"

    def test_list_format(self):
        result = normalize_spaces([{"space_type": "Market", "space_name": "M1",
                                    "has_observer": True}])
        assert result == {"M1": {"space_type": "Market", "space_name": "M1",
                                 "has_observer": True}}


# ===========================================================================
# normalize_agent_spaces / active_spaces
# ===========================================================================

class TestAgentSpaces:
    @pytest.mark.parametrize("empty", [None, [], {}, ""])
    def test_empty(self, empty):
        assert normalize_agent_spaces(empty) == {}

    def test_string(self):
        assert normalize_agent_spaces("Market") == {"Market": True}

    def test_list(self):
        assert normalize_agent_spaces(["A", "B"]) == {"A": True, "B": True}

    def test_dict_kept_including_false(self):
        spaces = {"A": True, "B": False}
        result = normalize_agent_spaces(spaces)
        assert result == spaces and result is not spaces

    def test_active_spaces_skips_false(self):
        assert active_spaces({"A": True, "B": False, "C": True}) == ["A", "C"]

    def test_active_spaces_from_list(self):
        assert active_spaces(["A", "B"]) == ["A", "B"]

    def test_active_spaces_none(self):
        assert active_spaces(None) == []


# ===========================================================================
# normalize_agent_def / normalize_agents
# ===========================================================================

class TestNormalizeAgentDef:
    def test_prefix_defaults_to_type(self):
        result = normalize_agent_def({"agent_type": "Firm"})
        assert result["agent_prefix"] == "Firm"

    def test_type_defaults_to_prefix(self):
        result = normalize_agent_def({"agent_prefix": "Firm"})
        assert result["agent_type"] == "Firm"

    def test_prefix_argument_overrides(self):
        result = normalize_agent_def({"agent_type": "Firm", "agent_prefix": "x"}, "Big")
        assert result["agent_prefix"] == "Big"
        assert result["agent_type"] == "Firm"

    def test_spaces_are_normalized(self):
        result = normalize_agent_def({"agent_type": "Firm", "agent_spaces": ["M"]})
        assert result["agent_spaces"] == {"M": True}

    @pytest.mark.parametrize("role", [None, ""])
    def test_role_defaults(self, role):
        a_def = {"agent_type": "Firm"}
        if role is not None:
            a_def["agent_role"] = role
        assert normalize_agent_def(a_def)["agent_role"] == DEFAULT_ROLE

    def test_role_kept(self):
        result = normalize_agent_def({"agent_type": "Firm", "agent_role": "exporter"})
        assert result["agent_role"] == "exporter"

    def test_missing_spaces_become_empty_dict(self):
        assert normalize_agent_def({"agent_type": "Firm"})["agent_spaces"] == {}

    def test_input_not_mutated(self):
        a_def = {"agent_type": "Firm", "agent_spaces": ["M"]}
        normalize_agent_def(a_def)
        assert a_def == {"agent_type": "Firm", "agent_spaces": ["M"]}

    def test_idempotent(self):
        once = normalize_agent_def({"agent_type": "Firm", "agent_spaces": ["M"]})
        assert normalize_agent_def(once) == once


class TestNormalizeAgents:
    @pytest.mark.parametrize("empty", [None, [], {}])
    def test_empty(self, empty):
        assert normalize_agents(empty) == {}

    def test_dict_key_is_prefix(self):
        result = normalize_agents({"BigFirm": {"agent_type": "Firm"}})
        assert result["BigFirm"]["agent_prefix"] == "BigFirm"
        assert result["BigFirm"]["agent_type"] == "Firm"

    def test_dict_type_defaults_to_key(self):
        assert normalize_agents({"Firm": {}})["Firm"]["agent_type"] == "Firm"

    def test_list_keyed_by_prefix(self):
        result = normalize_agents([{"agent_type": "Firm", "agent_prefix": "F"},
                                   {"agent_type": "Household"}])
        assert set(result) == {"F", "Household"}

    def test_list_duplicates_warn(self, capsys):
        normalize_agents([{"agent_type": "Firm"}, {"agent_type": "Firm"}])
        assert "defined more than once" in capsys.readouterr().out


class TestGroupAgentsByTypeAndRole:
    @pytest.mark.parametrize("empty", [None, [], {}])
    def test_empty(self, empty):
        assert group_agents_by_type_and_role(empty) == {}

    def test_groups(self):
        groups = group_agents_by_type_and_role({
            "Exp": {"agent_type": "Firm", "agent_role": "exporter"},
            "Dom": {"agent_type": "Firm", "agent_role": "domestic"},
            "Big": {"agent_type": "Firm", "agent_role": "exporter"},
            "HH": {"agent_type": "Household"},
        })
        assert {t: {r: list(p) for r, p in roles.items()} for t, roles in groups.items()} == {
            "Firm": {"exporter": ["Exp", "Big"], "domestic": ["Dom"]},
            "Household": {DEFAULT_ROLE: ["HH"]},
        }
        assert groups["Firm"]["exporter"]["Big"]["agent_prefix"] == "Big"

    def test_old_format(self):
        groups = group_agents_by_type_and_role([
            {"agent_type": "Firm", "agent_prefix": "F1"},
            {"agent_type": "Firm", "agent_prefix": "F2", "agent_role": "r"},
        ])
        assert list(groups["Firm"]) == [DEFAULT_ROLE, "r"]

    def test_order_of_first_appearance(self):
        groups = group_agents_by_type_and_role([
            {"agent_type": "B", "agent_prefix": "b1", "agent_role": "y"},
            {"agent_type": "A", "agent_prefix": "a1"},
            {"agent_type": "B", "agent_prefix": "b2", "agent_role": "x"},
        ])
        assert list(groups) == ["B", "A"]
        assert list(groups["B"]) == ["y", "x"]


# ===========================================================================
# normalize_model_defs
# ===========================================================================

class TestNormalizeModelDefs:
    @pytest.mark.parametrize("value", [None, [], "text"])
    def test_non_dict_passthrough(self, value):
        assert normalize_model_defs(value) is value

    def test_agents_classes_removed(self, defs):
        assert "agents_classes" not in normalize_model_defs(defs.old_model())

    def test_old_and_new_formats_are_equivalent(self, defs):
        assert normalize_model_defs(defs.old_model()) == normalize_model_defs(defs.new_model())

    def test_idempotent(self, defs):
        once = normalize_model_defs(defs.old_model())
        assert normalize_model_defs(once) == once

    def test_other_keys_kept(self, defs):
        result = normalize_model_defs(defs.old_model())
        assert result["simulation_name"] == "TestSim"
        assert result["model_name"] == "TestModel"

    def test_input_not_mutated(self, defs):
        model = defs.old_model()
        original = copy.deepcopy(model)
        normalize_model_defs(model)
        assert model == original

    def test_missing_sections_become_empty(self):
        result = normalize_model_defs({"simulation_name": "X"})
        assert result["schedule"] == {}
        assert result["spaces"] == {}
        assert result["agents"] == {}
        assert result["simulation_parameters"] == {}
