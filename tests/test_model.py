# -*- coding: utf-8 -*-
"""
Hybrid tests for src/EcoSimpy/model.py
  - Smoke: importability and interface surface
  - Unit: __init__, create_schedule, create_spaces, create_agents,
          create_observers, enter_model, exit_model, agent query helpers,
          mixed_agents / mixed_spaces generators
"""

import random
import pytest
from unittest.mock import MagicMock, patch

from EcoSimpy.model import Model


# ── helpers ────────────────────────────────────────────────────────────────────


def _json_defs(extra_agents=None):
    """Minimal json_model_defs dictionary that satisfies Model.__init__."""
    agents = extra_agents if extra_agents is not None else []
    return {
        "model_name": "TestModel",
        "schedule": {"schedule_type": "SimpleSchedule"},
        "spaces": [],
        "agents": agents,
    }


def _make_model(json_defs=None, observers_def=None, agents_to_create=None, path_to_runs="runs/"):
    """Return a (Model, simulation_mock) pair with all factory constructors mocked."""
    if json_defs is None:
        json_defs = _json_defs()
    if observers_def is None:
        observers_def = []
    if agents_to_create is None:
        agents_to_create = []

    with patch("EcoSimpy.model.ScheduleCreator") as mock_sc, \
         patch("EcoSimpy.model.SpaceCreator") as mock_spc, \
         patch("EcoSimpy.model.ObserverCreator") as mock_oc:

        mock_sc.return_value.provided_schedule = MagicMock(name="schedule")
        mock_spc.return_value.spaces = {}
        mock_oc.return_value.observers = {}

        sim = MagicMock(name="simulation")
        model = Model(sim, json_defs, observers_def, agents_to_create, path_to_runs)

    return model, sim


def _add_agent(model, name, agent_type):
    """Directly insert a stub agent via enter_model and return it."""
    agent = MagicMock()
    agent.type = agent_type
    model.enter_model(name, agent)
    return agent


# ── TestSmoke ──────────────────────────────────────────────────────────────────


class TestSmoke:
    def test_import(self):
        from EcoSimpy.model import Model
        assert Model is not None

    def test_class_callable(self):
        assert callable(Model)

    def test_expected_methods_exist(self):
        for method in [
            "create_schedule", "create_spaces", "create_agents", "create_observers",
            "enter_model", "exit_model", "agents_of_type", "agents_number",
            "no_of_agents", "agents_of_type_number", "check_agent_type",
            "mixed_agents", "mixed_spaces",
        ]:
            assert hasattr(Model, method), f"Missing method: {method}"


# ── TestModelInit ──────────────────────────────────────────────────────────────


class TestModelInit:
    def test_name_is_set(self):
        model, _ = _make_model()
        assert model.name == "TestModel"

    def test_simulation_stored(self):
        model, sim = _make_model()
        assert model.simulation is sim

    def test_json_defs_stored(self):
        jd = _json_defs()
        model, _ = _make_model(json_defs=jd)
        assert model.json_defs is jd

    def test_agents_to_create_stored(self):
        model, _ = _make_model(agents_to_create=["TypeA"])
        assert model.agents_to_create == ["TypeA"]

    def test_agents_dict_initialized_empty(self):
        model, _ = _make_model()
        assert model.agents == {}

    def test_agents_by_type_initialized_empty(self):
        model, _ = _make_model()
        assert model.agents_by_type == {}

    def test_agent_observers_initialized_empty(self):
        model, _ = _make_model()
        assert model.agent_observers == {}

    def test_schedule_def_matches_json(self):
        jd = _json_defs()
        model, _ = _make_model(json_defs=jd)
        assert model.schedule_def == jd["schedule"]

    def test_random_is_seeded_random_instance(self):
        model, _ = _make_model()
        assert isinstance(model.random, random.Random)


# ── TestCreateSchedule ─────────────────────────────────────────────────────────


class TestCreateSchedule:
    def test_calls_schedule_creator(self):
        model, _ = _make_model()
        sched_def = {"schedule_type": "NewSchedule"}
        with patch("EcoSimpy.model.ScheduleCreator") as mock_sc:
            mock_sc.return_value.provided_schedule = MagicMock()
            model.create_schedule(sched_def)
            mock_sc.assert_called_once_with(model, sched_def)

    def test_sets_schedule_attribute(self):
        model, _ = _make_model()
        sentinel = MagicMock(name="new_schedule")
        with patch("EcoSimpy.model.ScheduleCreator") as mock_sc:
            mock_sc.return_value.provided_schedule = sentinel
            model.create_schedule({})
            assert model.schedule is sentinel


# ── TestCreateSpaces ───────────────────────────────────────────────────────────


class TestCreateSpaces:
    def test_calls_space_creator_with_spaces_def(self):
        model, _ = _make_model(json_defs=_json_defs())
        with patch("EcoSimpy.model.SpaceCreator") as mock_spc:
            mock_spc.return_value.spaces = {}
            model.create_spaces()
            mock_spc.assert_called_once_with(model, model.json_defs["spaces"])

    def test_sets_spaces_from_creator(self):
        model, _ = _make_model()
        fake_spaces = {"s1": MagicMock()}
        with patch("EcoSimpy.model.SpaceCreator") as mock_spc:
            mock_spc.return_value.spaces = fake_spaces
            model.create_spaces()
            assert model.spaces is fake_spaces


# ── TestCreateAgents ───────────────────────────────────────────────────────────


class TestCreateAgents:
    def _model_with_agents(self, agent_defs, agents_to_create):
        jd = _json_defs(extra_agents=agent_defs)
        return _make_model(json_defs=jd, agents_to_create=agents_to_create)

    def test_filters_agents_by_to_create_list(self):
        agent_defs = [
            {"agent_type": "A", "count": 1},
            {"agent_type": "B", "count": 2},
        ]
        model, sim = self._model_with_agents(agent_defs, ["A"])
        with patch("EcoSimpy.model.AgentPopulationCreator") as mock_apc:
            mock_apc.return_value.agents = {}
            mock_apc.return_value.agents_by_type = {}
            model.create_agents()
            _, _, passed_defs = mock_apc.call_args[0]
            assert passed_defs == [{"agent_type": "A", "count": 1}]

    def test_all_agents_filtered_out_passes_empty_list(self):
        agent_defs = [{"agent_type": "C"}]
        model, sim = self._model_with_agents(agent_defs, ["A"])
        with patch("EcoSimpy.model.AgentPopulationCreator") as mock_apc:
            mock_apc.return_value.agents = {}
            mock_apc.return_value.agents_by_type = {}
            model.create_agents()
            _, _, passed_defs = mock_apc.call_args[0]
            assert passed_defs == []

    def test_sets_agents_from_creator(self):
        fake_agents = {"a1": MagicMock()}
        model, sim = self._model_with_agents([], [])
        with patch("EcoSimpy.model.AgentPopulationCreator") as mock_apc:
            mock_apc.return_value.agents = fake_agents
            mock_apc.return_value.agents_by_type = {}
            model.create_agents()
            assert model.agents is fake_agents

    def test_sets_agents_by_type_from_creator(self):
        fake_by_type = {"A": {"a1": MagicMock()}}
        model, sim = self._model_with_agents([], [])
        with patch("EcoSimpy.model.AgentPopulationCreator") as mock_apc:
            mock_apc.return_value.agents = {}
            mock_apc.return_value.agents_by_type = fake_by_type
            model.create_agents()
            assert model.agents_by_type is fake_by_type


# ── TestCreateObservers ────────────────────────────────────────────────────────


class TestCreateObservers:
    def test_calls_observer_creator_with_correct_args(self):
        model, sim = _make_model()
        obs_def = [{"observer_type": "CSV"}]
        with patch("EcoSimpy.model.ObserverCreator") as mock_oc:
            mock_oc.return_value.observers = {}
            model.create_observers(obs_def, "runs/")
            mock_oc.assert_called_once_with(model, sim, obs_def, "runs/")

    def test_sets_agent_observers_from_creator(self):
        model, sim = _make_model()
        fake_observers = {"o1": MagicMock()}
        with patch("EcoSimpy.model.ObserverCreator") as mock_oc:
            mock_oc.return_value.observers = fake_observers
            model.create_observers([], "runs/")
            assert model.agent_observers is fake_observers


# ── TestEnterModel ─────────────────────────────────────────────────────────────


class TestEnterModel:
    def test_adds_agent_to_agents_dict(self):
        model, _ = _make_model()
        agent = _add_agent(model, "agent_1", "TypeA")
        assert "agent_1" in model.agents
        assert model.agents["agent_1"] is agent

    def test_adds_agent_to_agents_by_type(self):
        model, _ = _make_model()
        agent = _add_agent(model, "agent_1", "TypeA")
        assert "TypeA" in model.agents_by_type
        assert model.agents_by_type["TypeA"]["agent_1"] is agent

    def test_creates_type_entry_if_absent(self):
        model, _ = _make_model()
        _add_agent(model, "a1", "BrandNewType")
        assert "BrandNewType" in model.agents_by_type

    def test_multiple_agents_same_type(self):
        model, _ = _make_model()
        _add_agent(model, "a1", "TypeA")
        _add_agent(model, "a2", "TypeA")
        assert len(model.agents_by_type["TypeA"]) == 2

    def test_multiple_different_types(self):
        model, _ = _make_model()
        _add_agent(model, "a1", "TypeA")
        _add_agent(model, "b1", "TypeB")
        assert "TypeA" in model.agents_by_type
        assert "TypeB" in model.agents_by_type


# ── TestExitModel ──────────────────────────────────────────────────────────────


class TestExitModel:
    def test_removes_agent_from_agents_dict(self):
        model, _ = _make_model()
        _add_agent(model, "a1", "TypeA")
        model.exit_model("a1")
        assert "a1" not in model.agents

    def test_removes_agent_from_agents_by_type(self):
        model, _ = _make_model()
        _add_agent(model, "a1", "TypeA")
        model.exit_model("a1")
        assert "a1" not in model.agents_by_type.get("TypeA", {})

    def test_missing_agent_does_not_raise(self):
        model, _ = _make_model()
        # Should only print, not raise KeyError
        model.exit_model("nonexistent_agent")


# ── TestAgentQueryMethods ──────────────────────────────────────────────────────


class TestAgentQueryMethods:
    def test_agents_number_empty_model(self):
        model, _ = _make_model()
        assert model.agents_number() == 0

    def test_agents_number_counts_correctly(self):
        model, _ = _make_model()
        _add_agent(model, "a1", "TypeA")
        _add_agent(model, "a2", "TypeA")
        assert model.agents_number() == 2

    def test_no_of_agents_mirrors_agents_number(self):
        model, _ = _make_model()
        _add_agent(model, "a1", "TypeA")
        assert model.no_of_agents() == model.agents_number()

    def test_agents_of_type_returns_correct_sub_dict(self):
        model, _ = _make_model()
        a1 = _add_agent(model, "a1", "TypeA")
        result = model.agents_of_type("TypeA")
        assert "a1" in result
        assert result["a1"] is a1

    def test_agents_of_type_number_counts_type(self):
        model, _ = _make_model()
        _add_agent(model, "a1", "TypeA")
        _add_agent(model, "a2", "TypeA")
        assert model.agents_of_type_number("TypeA") == 2

    def test_check_agent_type_returns_true_when_present(self):
        model, _ = _make_model()
        _add_agent(model, "a1", "TypeA")
        assert model.check_agent_type("TypeA") is True

    def test_check_agent_type_returns_false_when_absent(self):
        model, _ = _make_model()
        assert model.check_agent_type("Ghost") is False


# ── TestMixedAgents ────────────────────────────────────────────────────────────


class TestMixedAgents:
    def test_yields_all_agents(self):
        model, _ = _make_model()
        a1 = _add_agent(model, "a1", "TypeA")
        a2 = _add_agent(model, "a2", "TypeB")
        result = list(model.mixed_agents())
        assert set(result) == {a1, a2}

    def test_empty_agents_yields_nothing(self):
        model, _ = _make_model()
        assert list(model.mixed_agents()) == []


# ── TestMixedSpaces ────────────────────────────────────────────────────────────


class TestMixedSpaces:
    def test_yields_all_spaces(self):
        model, _ = _make_model()
        s1, s2 = MagicMock(), MagicMock()
        model.spaces = {"s1": s1, "s2": s2}
        result = list(model.mixed_spaces())
        assert set(result) == {s1, s2}

    def test_empty_spaces_yields_nothing(self):
        model, _ = _make_model()
        assert list(model.mixed_spaces()) == []
