# -*- coding: utf-8 -*-
"""
Hybrid tests for EcoSimpy.simulation.Simulation

Smoke coverage  : import, class existence
Unit coverage   : initialization, generate_agents_to_create,
                  generate_observers_def, pre_simulation,
                  post_simulation, execute_simulation, clean_run
"""

import json
import os
import sys
import pytest
from unittest.mock import MagicMock, patch, call


# ===========================================================================
# Helpers / fixtures
# ===========================================================================

def _make_config(tmp_path, runs_dir, models_dir=None, scenarios_dir=None):
    """Write a minimal simulation config JSON and return its path."""
    if models_dir is None:
        models_dir = tmp_path / "models"
    if scenarios_dir is None:
        scenarios_dir = tmp_path / "scenarios"
    config = {
        "paths": {
            "app": str(tmp_path),
            "models": str(models_dir) + "/",
            "scenarios": str(scenarios_dir) + "/",
            "runs": str(runs_dir),
        },
    }
    cfg_path = tmp_path / "sim_config.json"
    cfg_path.write_text(json.dumps(config))
    return cfg_path


def _make_model_defs(agents):
    """Minimal model-defs JSON structure."""
    return {
        "simulation_name": "TestSim",
        "model_name": "TestModel",
        "agents": agents,
        "schedule": {},
        "spaces": [],
    }


def _make_scenarios_defs(agents_init):
    """Minimal scenarios-defs JSON structure."""
    return {
        "scenarios": [
            {
                "scenario_name": "s1",
                "parameters": [],
                "variables": [],
                "agents_init": agents_init,
                "no_of_runs": 1,
                "reset_each_run": False,
            }
        ]
    }


@pytest.fixture()
def sim_factory(tmp_path):
    """
    Returns a callable that builds a Simulation instance with full mocking
    of Model and ScenarioCreator so tests focus only on Simulation logic.

    Usage:
        sim = sim_factory(agents=..., agents_init=...)
    """
    from EcoSimpy.simulation import Simulation

    def _build(agents=None, agents_init=None, clean_run=False):
        if agents is None:
            agents = [
                {"agent_type": "Wolf", "has_observer": True},
                {"agent_type": "Sheep", "has_observer": False},
            ]
        if agents_init is None:
            agents_init = {
                "Wolf": [
                    {"var_name": "energy", "observed": True},
                    {"var_name": "age", "observed": False},
                ],
                "Sheep": [
                    {"var_name": "energy", "observed": True},
                ],
            }

        runs_dir = tmp_path / "runs"
        runs_dir.mkdir(exist_ok=True)
        models_dir = tmp_path / "models"
        models_dir.mkdir(exist_ok=True)
        scenarios_dir = tmp_path / "scenarios"
        scenarios_dir.mkdir(exist_ok=True)
        model_file = models_dir / "model.json"
        model_file.write_text(json.dumps(_make_model_defs(agents)))
        scenarios_file = scenarios_dir / "scenarios.json"
        scenarios_file.write_text(json.dumps(_make_scenarios_defs(agents_init)))
        cfg_path = _make_config(tmp_path, runs_dir, models_dir, scenarios_dir)

        mock_scenario = MagicMock()
        mock_scenarios_factory = MagicMock()
        mock_scenarios_factory.scenarios = {"s1": mock_scenario}

        with patch("EcoSimpy.simulation.Model") as MockModel, \
             patch("EcoSimpy.simulation.ScenarioCreator",
                   return_value=mock_scenarios_factory):
            sim = Simulation(str(tmp_path), "sim_config.json", clean_run=clean_run)

        sim._mock_model = MockModel.return_value
        sim._mock_scenario = mock_scenario
        return sim

    return _build


# ===========================================================================
# 1. Smoke tests
# ===========================================================================

class TestSmoke:
    def test_module_importable(self):
        from EcoSimpy import simulation  # noqa: F401

    def test_simulation_class_exists(self):
        from EcoSimpy.simulation import Simulation
        assert callable(Simulation)


# ===========================================================================
# 2. Initialisation
# ===========================================================================

class TestInitialisation:
    def test_attributes_set_after_init(self, sim_factory):
        sim = sim_factory()
        assert sim.name == "TestSim"
        assert isinstance(sim.agents_list, list)
        assert isinstance(sim.agents_to_create, list)
        assert isinstance(sim.observers_def_list, list)

    def test_config_paths_loaded(self, sim_factory, tmp_path):
        sim = sim_factory()
        assert sim.path_to_app == str(tmp_path)
        assert "runs" in sim.path_to_runs

    def test_simulation_config_file_path_posix(self, tmp_path):
        """On non-Windows, path is app_dir + '/' + config_file."""
        from EcoSimpy.simulation import Simulation

        runs_dir = tmp_path / "runs"
        runs_dir.mkdir()
        models_dir = tmp_path / "models"
        models_dir.mkdir()
        scenarios_dir = tmp_path / "scenarios"
        scenarios_dir.mkdir()
        model_file = models_dir / "model.json"
        model_file.write_text(json.dumps(_make_model_defs([])))
        scenarios_file = scenarios_dir / "scenarios.json"
        scenarios_file.write_text(json.dumps(_make_scenarios_defs({})))
        cfg_path = _make_config(tmp_path, runs_dir, models_dir, scenarios_dir)

        mock_sc_factory = MagicMock()
        mock_sc_factory.scenarios = {}

        with patch("EcoSimpy.simulation.Model"), \
             patch("EcoSimpy.simulation.ScenarioCreator",
                   return_value=mock_sc_factory), \
             patch("os.name", "posix"):
            sim = Simulation(str(tmp_path), "sim_config.json", clean_run=False)

        assert sim.simulation_config_file == str(tmp_path) + "/sim_config.json"


# ===========================================================================
# 3. generate_agents_to_create
# ===========================================================================

class TestGenerateAgentsToCreate:
    def test_includes_agents_present_in_init(self, sim_factory):
        sim = sim_factory(
            agents=[
                {"agent_type": "Wolf", "has_observer": False},
                {"agent_type": "Sheep", "has_observer": False},
            ],
            agents_init={"Wolf": [], "Sheep": []},
        )
        assert "Wolf" in sim.agents_to_create
        assert "Sheep" in sim.agents_to_create

    def test_excludes_agents_absent_from_init(self, sim_factory):
        sim = sim_factory(
            agents=[
                {"agent_type": "Wolf", "has_observer": False},
                {"agent_type": "Bear", "has_observer": False},
            ],
            agents_init={"Wolf": []},
        )
        assert "Wolf" in sim.agents_to_create
        assert "Bear" not in sim.agents_to_create

    def test_empty_agents_list(self, sim_factory):
        sim = sim_factory(agents=[], agents_init={})
        assert sim.agents_to_create == []


# ===========================================================================
# 4. generate_observers_def
# ===========================================================================

class TestGenerateObserversDef:
    def test_observer_created_for_has_observer_true(self, sim_factory):
        sim = sim_factory(
            agents=[{"agent_type": "Wolf", "has_observer": True}],
            agents_init={"Wolf": [{"var_name": "energy", "observed": True}]},
        )
        assert len(sim.observers_def_list) == 1
        obs = sim.observers_def_list[0]
        assert obs["observer_agent"] == "Wolf"
        assert obs["observer_type"] == "Observer"

    def test_no_observer_when_has_observer_false(self, sim_factory):
        sim = sim_factory(
            agents=[{"agent_type": "Sheep", "has_observer": False}],
            agents_init={"Sheep": [{"var_name": "energy", "observed": True}]},
        )
        assert sim.observers_def_list == []

    def test_observer_name_pattern(self, sim_factory):
        sim = sim_factory(
            agents=[{"agent_type": "Wolf", "has_observer": True}],
            agents_init={"Wolf": [{"var_name": "energy", "observed": True}]},
        )
        assert sim.observers_def_list[0]["observer_name"] == "Wolf_obs1"

    def test_only_observed_vars_included(self, sim_factory):
        sim = sim_factory(
            agents=[{"agent_type": "Wolf", "has_observer": True}],
            agents_init={
                "Wolf": [
                    {"var_name": "energy", "observed": True},
                    {"var_name": "age", "observed": False},
                    {"var_name": "position", "observed": True},
                ]
            },
        )
        obs_vars = sim.observers_def_list[0]["observable_vars"]
        assert "energy" in obs_vars
        assert "position" in obs_vars
        assert "age" not in obs_vars

    def test_no_observer_when_agent_missing_from_init(self, sim_factory):
        """Agent has_observer=True but not in agents_init → no observer entry."""
        sim = sim_factory(
            agents=[{"agent_type": "Ghost", "has_observer": True}],
            agents_init={},
        )
        assert sim.observers_def_list == []

    def test_returns_observers_def_list(self, sim_factory):
        """generate_observers_def must return the list."""
        sim = sim_factory(
            agents=[{"agent_type": "Wolf", "has_observer": True}],
            agents_init={"Wolf": [{"var_name": "energy", "observed": True}]},
        )
        # Re-call manually to verify return value
        result = sim.generate_observers_def()
        assert result is sim.observers_def_list


# ===========================================================================
# 5. pre_simulation
# ===========================================================================

class TestPreSimulation:
    def test_create_vars_called_on_each_space(self, sim_factory):
        sim = sim_factory()
        space_a = MagicMock()
        space_b = MagicMock()
        sim.model = MagicMock()
        sim.model.spaces = {"space_a": space_a, "space_b": space_b}

        sim.pre_simulation()

        space_a.create_vars.assert_called_once()
        space_b.create_vars.assert_called_once()

    def test_no_spaces_no_error(self, sim_factory):
        sim = sim_factory()
        sim.model = MagicMock()
        sim.model.spaces = {}
        sim.pre_simulation()  # should not raise


# ===========================================================================
# 6. post_simulation
# ===========================================================================

class TestPostSimulation:
    def test_dataframe_created_and_saved_for_each_observer(self, sim_factory):
        sim = sim_factory()
        sim.name = "TestSim"
        obs1 = MagicMock()
        obs2 = MagicMock()
        sim.model = MagicMock()
        sim.model.agent_observers = {"Wolf_obs1": obs1, "Sheep_obs1": obs2}

        sim.post_simulation()

        obs1.create_dataframe.assert_called_once()
        obs1.save_dataframe.assert_called_once()
        obs2.create_dataframe.assert_called_once()
        obs2.save_dataframe.assert_called_once()

    def test_filename_contains_sim_name_and_observer(self, sim_factory):
        sim = sim_factory()
        sim.name = "MySim"
        obs = MagicMock()
        sim.model = MagicMock()
        sim.model.agent_observers = {"Wolf_obs1": obs}

        sim.post_simulation()

        saved_filename = obs.save_dataframe.call_args[0][0]
        assert "MySim" in saved_filename
        assert "Wolf_obs1" in saved_filename
        assert saved_filename.endswith(".csv")

    def test_no_observers_no_error(self, sim_factory):
        sim = sim_factory()
        sim.model = MagicMock()
        sim.model.agent_observers = {}
        sim.post_simulation()  # should not raise


# ===========================================================================
# 7. execute_simulation
# ===========================================================================

class TestExecuteSimulation:
    def test_calls_pre_simulation(self, sim_factory):
        sim = sim_factory()
        sim.pre_simulation = MagicMock()
        sim.post_simulation = MagicMock()
        mock_scenario = MagicMock()
        sim.scenarios = {"s1": mock_scenario}

        sim.execute_simulation()

        sim.pre_simulation.assert_called_once()

    def test_calls_post_simulation(self, sim_factory):
        sim = sim_factory()
        sim.pre_simulation = MagicMock()
        sim.post_simulation = MagicMock()
        mock_scenario = MagicMock()
        sim.scenarios = {"s1": mock_scenario}

        sim.execute_simulation()

        sim.post_simulation.assert_called_once()

    def test_executes_each_scenario(self, sim_factory):
        sim = sim_factory()
        sim.pre_simulation = MagicMock()
        sim.post_simulation = MagicMock()
        sc1, sc2 = MagicMock(), MagicMock()
        sim.scenarios = {"s1": sc1, "s2": sc2}

        sim.execute_simulation()

        sc1.execute_scenario.assert_called_once()
        sc2.execute_scenario.assert_called_once()

    def test_active_scenario_updated(self, sim_factory):
        sim = sim_factory()
        sim.pre_simulation = MagicMock()
        sim.post_simulation = MagicMock()
        sc1 = MagicMock()
        sim.scenarios = {"s1": sc1}

        sim.execute_simulation()

        assert sim.active_scenario is sc1


# ===========================================================================
# 8. clean_run — CSV removal
# ===========================================================================

class TestCleanRun:
    def test_csv_files_removed(self, tmp_path):
        from EcoSimpy.simulation import Simulation

        runs_dir = tmp_path / "runs"
        runs_dir.mkdir()
        csv_file = runs_dir / "output.csv"
        csv_file.write_text("data")
        keep_file = runs_dir / "keep.txt"
        keep_file.write_text("keep")

        models_dir = tmp_path / "models"
        models_dir.mkdir()
        scenarios_dir = tmp_path / "scenarios"
        scenarios_dir.mkdir()
        model_file = models_dir / "model.json"
        model_file.write_text(json.dumps(_make_model_defs([])))
        scenarios_file = scenarios_dir / "scenarios.json"
        scenarios_file.write_text(json.dumps(_make_scenarios_defs({})))
        cfg_path = _make_config(tmp_path, runs_dir, models_dir, scenarios_dir)

        mock_sc_factory = MagicMock()
        mock_sc_factory.scenarios = {}

        with patch("EcoSimpy.simulation.Model"), \
             patch("EcoSimpy.simulation.ScenarioCreator",
                   return_value=mock_sc_factory):
            Simulation(str(tmp_path), "sim_config.json", clean_run=True)

        assert not csv_file.exists(), "CSV file should have been removed"
        assert keep_file.exists(), "Non-CSV file should be preserved"

    def test_no_removal_when_clean_run_false(self, tmp_path):
        from EcoSimpy.simulation import Simulation

        runs_dir = tmp_path / "runs"
        runs_dir.mkdir()
        csv_file = runs_dir / "output.csv"
        csv_file.write_text("data")

        models_dir = tmp_path / "models"
        models_dir.mkdir()
        scenarios_dir = tmp_path / "scenarios"
        scenarios_dir.mkdir()
        model_file = models_dir / "model.json"
        model_file.write_text(json.dumps(_make_model_defs([])))
        scenarios_file = scenarios_dir / "scenarios.json"
        scenarios_file.write_text(json.dumps(_make_scenarios_defs({})))
        cfg_path = _make_config(tmp_path, runs_dir, models_dir, scenarios_dir)

        mock_sc_factory = MagicMock()
        mock_sc_factory.scenarios = {}

        with patch("EcoSimpy.simulation.Model"), \
             patch("EcoSimpy.simulation.ScenarioCreator",
                   return_value=mock_sc_factory):
            Simulation(str(tmp_path), "sim_config.json", clean_run=False)

        assert csv_file.exists(), "CSV file should NOT be removed when clean_run=False"

    def test_no_error_when_runs_dir_missing(self, tmp_path):
        from EcoSimpy.simulation import Simulation

        runs_dir = tmp_path / "nonexistent_runs"
        # intentionally NOT created

        models_dir = tmp_path / "models"
        models_dir.mkdir()
        scenarios_dir = tmp_path / "scenarios"
        scenarios_dir.mkdir()
        model_file = models_dir / "model.json"
        model_file.write_text(json.dumps(_make_model_defs([])))
        scenarios_file = scenarios_dir / "scenarios.json"
        scenarios_file.write_text(json.dumps(_make_scenarios_defs({})))
        cfg_path = _make_config(tmp_path, runs_dir, models_dir, scenarios_dir)

        mock_sc_factory = MagicMock()
        mock_sc_factory.scenarios = {}

        with patch("EcoSimpy.simulation.Model"), \
             patch("EcoSimpy.simulation.ScenarioCreator",
                   return_value=mock_sc_factory):
            # Should not raise even if runs dir does not exist
            Simulation(str(tmp_path), "sim_config.json", clean_run=True)
