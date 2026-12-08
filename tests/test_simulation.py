# -*- coding: utf-8 -*-
"""
Tests for EcoSimpy.simulation

Unit        : __init__ (config, files, clean_run), initialize_simulation,
              observers / agents definitions, agent and space helpers
Integration : execute_simulation on a real temporary application
              (fixture sim_app in conftest.py), with the model and the
              scenarios in the old and in the new formats
"""

import json
import os
import random
import sys

import pandas as pd
import pytest

from EcoSimpy import Space
from EcoSimpy.modelFormat import DEFAULT_ROLE
from EcoSimpy.observer import Observer
from EcoSimpy.scenario import Scenario
from EcoSimpy.schedule import MixedSchedule
from EcoSimpy.simulation import Simulation


@pytest.fixture
def make_sim(sim_app, capsys):
    """ make_sim(model=None, scenarios=None, initialize=True, **kwargs) -> Simulation """
    def make(model=None, scenarios=None, initialize=True, **kwargs):
        sim = Simulation(sim_app(model, scenarios), **kwargs)
        if initialize:
            sim.initialize_simulation()
        capsys.readouterr()
        return sim
    return make


# ===========================================================================
# __init__
# ===========================================================================

class TestSimulationInit:
    def test_config_and_paths(self, sim_app):
        app = sim_app()
        sim = Simulation(app)
        assert sim.simulation_config_file == app + "/config.json"
        assert sim.path_to_app == app
        assert sim.path_to_simulation == os.path.join(app, "models") + os.sep
        assert sim.path_to_scenarios == os.path.join(app, "scenarios") + os.sep
        assert sim.path_to_runs == os.path.join(app, "runs") + os.sep
        assert sim.model_file == os.path.join(app, "models", "model.json")
        assert sim.scenarios_file == os.path.join(app, "scenarios", "scenarios.json")
        assert sim.active_scenario is None

    def test_app_inserted_in_sys_path(self, sim_app):
        app = sim_app()
        Simulation(app)
        assert sys.path[0] == app

    def test_definitions_are_normalized(self, sim_app, defs):
        sim = Simulation(sim_app(defs.old_model(), defs.old_scenarios()))
        assert isinstance(sim.json_model_defs["agents"], dict)
        assert "agents_classes" not in sim.json_model_defs
        assert isinstance(sim.json_scenarios_defs["scenarios"], dict)

    def test_random_generator(self, sim_app):
        sim = Simulation(sim_app())
        assert isinstance(sim.random, random.Random)
        assert isinstance(sim.seed, float)

    def test_custom_file_names(self, sim_app, defs):
        app = sim_app()
        with open(os.path.join(app, "models", "other.json"), "w") as f:
            json.dump(defs.new_model(n_firms=1), f)
        sim = Simulation(app, model_file="other.json")
        assert sim.json_model_defs["agents"]["Firm"]["no_of_agents"] == 1

    def test_missing_config_file(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            Simulation(str(tmp_path))


class TestCleanRun:
    def _populate(self, app):
        runs = os.path.join(app, "runs")
        for name in ("a.csv", "b.parquet", "keep.txt"):
            open(os.path.join(runs, name), "w").close()
        return runs

    def test_removes_results(self, sim_app):
        app = sim_app()
        runs = self._populate(app)
        Simulation(app)
        assert os.listdir(runs) == ["keep.txt"]

    def test_clean_run_false_keeps_results(self, sim_app):
        app = sim_app()
        runs = self._populate(app)
        Simulation(app, clean_run=False)
        assert sorted(os.listdir(runs)) == ["a.csv", "b.parquet", "keep.txt"]

    def test_missing_runs_directory(self, sim_app):
        app = sim_app()
        os.rmdir(os.path.join(app, "runs"))
        Simulation(app)  # no error


# ===========================================================================
# initialize_simulation
# ===========================================================================

@pytest.mark.parametrize("fmt", ["new", "old"])
class TestInitializeSimulation:
    def _sim(self, make_sim, defs, fmt):
        return make_sim(getattr(defs, fmt + "_model")(),
                        getattr(defs, fmt + "_scenarios")())

    def test_names_and_definitions(self, make_sim, defs, fmt):
        sim = self._sim(make_sim, defs, fmt)
        assert sim.name == "TestSim"
        assert sim.model_name == "TestModel"
        assert [a["agent_type"] for a in sim.agents_list] == ["Firm"]
        assert set(sim.agents_init_dict["Firm"]) == {"c", "k"}
        assert set(sim.spaces_init["Market"]) == {"D_t"}

    def test_components(self, make_sim, defs, fmt):
        sim = self._sim(make_sim, defs, fmt)
        assert isinstance(sim.schedule, MixedSchedule) and sim.schedule.name == "MySchd"
        assert list(sim.scenarios) == ["S1"]
        assert isinstance(sim.active_scenario, Scenario)
        assert isinstance(sim.spaces["Market"], Space)
        assert sim.agents_number() == defs.N_FIRMS
        assert set(sim.agents_by_type) == {"Firm"}

    def test_agents_enter_their_spaces(self, make_sim, defs, fmt):
        sim = self._sim(make_sim, defs, fmt)
        assert set(sim.spaces["Market"].agents) == set(sim.agents)

    def test_observers(self, make_sim, defs, fmt):
        sim = self._sim(make_sim, defs, fmt)
        assert set(sim.observers) == {"Firm_obs1", "Market_obs1"}
        assert sim.observers["Firm_obs1"].agent_vars == ["c"]
        assert sim.observers["Market_obs1"].agent_vars == ["D_t"]
        assert set(sim.observers_by_agent) == {"Firm"}
        assert set(sim.observers_by_role) == {"Firm"}
        assert set(sim.observers_by_role["Firm"]) == {DEFAULT_ROLE}
        assert set(sim.observers_by_space) == {"Market"}
        assert all(isinstance(o, Observer) for o in sim.observers.values())
        # compatibility names
        assert sim.agent_observers_pop is sim.observers_pop
        assert sim.agent_observers_def is sim.observers_def


class TestInitializeSimulationErrors:
    def test_no_scenarios(self, make_sim):
        with pytest.raises(ValueError, match="No scenarios"):
            make_sim(scenarios={"scenarios": {}})

    def test_invalid_model_defs(self, make_sim):
        sim = make_sim(initialize=False)
        sim.json_model_defs = None
        with pytest.raises(ValueError, match="Model definitions"):
            sim.initialize_simulation()

    def test_invalid_scenarios_defs(self, make_sim):
        sim = make_sim(initialize=False)
        sim.json_scenarios_defs = []
        with pytest.raises(ValueError, match="Scenario definitions"):
            sim.initialize_simulation()

    @pytest.mark.parametrize("method", ["create_agents", "create_spaces"])
    def test_create_without_model_defs(self, make_sim, method):
        sim = make_sim()
        sim.json_model_defs = None
        with pytest.raises(RuntimeError):
            getattr(sim, method)()


# ===========================================================================
# Definitions of agents and observers
# ===========================================================================

def _model_with_households(defs):
    model = defs.new_model()
    model["agents"]["HH"] = {"agent_type": "Household", "no_of_agents": 2,
                             "has_observer": True}
    return model


class TestAgentsAndObserversDefinitions:
    def test_only_agents_in_agents_init_are_created(self, make_sim, defs):
        sim = make_sim(_model_with_households(defs))
        assert sim.agents_to_create == ["Firm"]
        assert not sim.check_agent_type("Household")
        assert sim.agents_number() == defs.N_FIRMS

    def test_no_observer_without_agents_init(self, make_sim, defs):
        sim = make_sim(_model_with_households(defs))
        assert "Household_obs1" not in sim.observers

    def test_no_observer_when_has_observer_false(self, make_sim, defs):
        model = defs.new_model()
        model["agents"]["Firm"]["has_observer"] = False
        model["spaces"]["Market"]["has_observer"] = False
        assert make_sim(model).observers == {}

    def test_one_observer_per_type_and_role(self, make_sim, defs):
        model = defs.new_model()
        model["agents"]["BigFirm"] = {"agent_type": "Firm", "no_of_agents": 1,
                                      "has_observer": True}
        sim = make_sim(model)
        agent_defs = [o for o in sim.observers_def_list if "observer_agent" in o]
        # two populations, same type and role: a single observer
        assert agent_defs == [{"observer_type": "Observer", "observer_name": "Firm_obs1",
                               "observer_agent": "Firm", "observer_role": DEFAULT_ROLE,
                               "observable_vars": ["c"]}]

    @pytest.mark.parametrize("role, name", [(DEFAULT_ROLE, "Firm_obs1"),
                                            ("exporter", "Firm_exporter_obs1")])
    def test_agent_observer_name(self, role, name):
        assert Simulation.agent_observer_name("Firm", role) == name

    def test_space_observer_found_by_type(self, make_sim, defs):
        scenarios = defs.new_scenarios()
        model = defs.new_model()
        model["spaces"] = {"M1": {"space_type": "Market", "has_observer": True}}
        model["agents"]["Firm"]["agent_spaces"] = {"M1": True}
        sim = make_sim(model, scenarios)  # spaces_init is keyed by "Market"
        assert sim.observers["M1_obs1"].observable_entity == "M1"
        assert sim.observers["M1_obs1"].agent_vars == ["D_t"]

    def test_space_observer_without_spaces_init(self, make_sim, defs, capsys):
        scenarios = defs.new_scenarios()
        scenarios["scenarios"]["S1"]["spaces_init"] = {}
        sim = make_sim(initialize=False, scenarios=scenarios)
        sim.initialize_simulation()
        assert "Market_obs1" not in sim.observers
        assert "has an observer but no variables" in capsys.readouterr().out


# ===========================================================================
# Agents and spaces helpers
# ===========================================================================

class FakeAgent:
    def __init__(self, name, agent_type="Firm"):
        self.name, self.type = name, agent_type


class TestAgentHelpers:
    def test_counts_and_queries(self, make_sim, defs, capsys):
        sim = make_sim()
        assert sim.agents_number() == sim.no_of_agents() == defs.N_FIRMS
        assert sim.agents_of_type_number("Firm") == defs.N_FIRMS
        assert set(sim.agents_of_type("Firm")) == set(sim.agents)
        assert sim.check_agent_type("Firm") and not sim.check_agent_type("Ghost")
        assert sim.agents_of_type("Ghost") == {}
        assert "There is no agent of type Ghost" in capsys.readouterr().out

    @pytest.mark.parametrize("enter, exit_", [("enter_simulation", "exit_simulation"),
                                              ("enter_model", "exit_model")])
    def test_enter_and_exit(self, make_sim, enter, exit_):
        sim = make_sim()
        agent = FakeAgent("Bank_0", "Bank")
        getattr(sim, enter)("Bank_0", agent)
        assert sim.agents["Bank_0"] is agent
        assert sim.agents_by_type["Bank"] == {"Bank_0": agent}
        getattr(sim, exit_)("Bank_0")
        assert "Bank_0" not in sim.agents
        assert sim.agents_by_type["Bank"] == {}

    @pytest.mark.parametrize("exit_", ["exit_simulation", "exit_model"])
    def test_exit_unknown_agent(self, make_sim, exit_, capsys):
        getattr(make_sim(), exit_)("ghost")
        assert "There is no agent named" in capsys.readouterr().out

    def test_agent_dead_leaves_simulation(self, make_sim):
        sim = make_sim()
        agent = sim.agents["Firm_0"]
        agent.set_dead()
        assert "Firm_0" not in sim.agents
        assert "Firm_0" not in sim.agents_of_type("Firm")


def _model_with_roles(defs):
    model = defs.new_model()
    model["agents"] = {
        "Exp": {"agent_type": "Firm", "agent_role": "exporter", "no_of_agents": 2,
                "agent_spaces": {"Market": True}, "has_observer": True},
        "Dom": {"agent_type": "Firm", "agent_role": "domestic", "no_of_agents": 3,
                "agent_spaces": {"Market": True}, "has_observer": True},
        "Firm": {"agent_type": "Firm", "no_of_agents": 1},
    }
    return model


class TestRoles:
    def test_all_populations_of_a_type_are_kept(self, make_sim, defs):
        sim = make_sim(_model_with_roles(defs))
        assert sim.agents_number() == 6
        assert sim.agents_of_type_number("Firm") == 6

    def test_agents_by_role(self, make_sim, defs):
        sim = make_sim(_model_with_roles(defs))
        assert set(sim.agents_of_role("Firm", "exporter")) == {"Exp_0", "Exp_1"}
        assert set(sim.agents_of_role("Firm", "domestic")) == {"Dom_0", "Dom_1", "Dom_2"}
        assert set(sim.agents_of_role("Firm")) == {"Firm_0"}
        assert sim.agents_roles("Firm") == ["exporter", "domestic", DEFAULT_ROLE]
        assert sim.agents_roles("Ghost") == []

    def test_unknown_role(self, make_sim, defs, capsys):
        sim = make_sim(_model_with_roles(defs))
        assert sim.agents_of_role("Firm", "ghost") == {}
        assert "with role ghost" in capsys.readouterr().out

    def test_exit_removes_from_role(self, make_sim, defs):
        sim = make_sim(_model_with_roles(defs))
        sim.agents["Exp_0"].set_dead()
        assert set(sim.agents_of_role("Firm", "exporter")) == {"Exp_1"}
        assert "Exp_0" not in sim.agents_of_type("Firm")

    def test_enter_adds_to_role(self, make_sim):
        sim = make_sim()
        agent = FakeAgent("Bank_0", "Bank")
        agent.role = "central"
        sim.enter_simulation("Bank_0", agent)
        assert sim.agents_of_role("Bank", "central") == {"Bank_0": agent}

    def test_agent_without_role_uses_default(self, make_sim):
        sim = make_sim()
        sim.enter_model("Bank_0", FakeAgent("Bank_0", "Bank"))
        assert set(sim.agents_of_role("Bank")) == {"Bank_0"}
        sim.exit_model("Bank_0")
        assert sim.agents_of_role("Bank") == {}

    def test_every_role_receives_vars_and_acts(self, make_sim, defs):
        sim = make_sim(_model_with_roles(defs), initialize=False)
        sim.execute_simulation()
        total_steps = defs.N_RUNS * defs.N_STEPS
        assert all(a.c == 1.5 and a.steps_done == total_steps for a in sim.agents.values())

    def test_observers_by_type_and_role(self, make_sim, defs):
        sim = make_sim(_model_with_roles(defs))
        # the default role ("Firm" population) has no observer
        assert set(sim.agent_observers) == {"Firm_exporter_obs1", "Firm_domestic_obs1"}
        assert set(sim.observers_by_role["Firm"]) == {"exporter", "domestic"}
        assert sim.observers["Firm_exporter_obs1"].observable_role == "exporter"

    def test_one_file_per_type_and_role(self, make_sim, defs, runs_dir):
        sim = make_sim(_model_with_roles(defs), initialize=False)
        sim.execute_simulation()
        total_steps = defs.N_RUNS * defs.N_STEPS
        files = os.listdir(runs_dir(sim.path_to_app))
        assert len(files) == 3  # exporter, domestic and the Market
        assert any("_Firm_exporter_obs1_" in f for f in files)
        assert any("_Firm_domestic_obs1_" in f for f in files)
        exporters = pd.read_parquet(sim.observers["Firm_exporter_obs1"].filename)
        domestic = pd.read_parquet(sim.observers["Firm_domestic_obs1"].filename)
        assert set(exporters["agent_name"]) == {"Exp_0", "Exp_1"}
        assert set(domestic["agent_name"]) == {"Dom_0", "Dom_1", "Dom_2"}
        assert set(exporters["agent_role"]) == {"exporter"}
        assert set(domestic["agent_role"]) == {"domestic"}
        assert len(exporters) == 2 * total_steps
        assert len(domestic) == 3 * total_steps


class TestMixedGenerators:
    def test_mixed_agents_yields_every_agent(self, make_sim):
        sim = make_sim()
        assert sorted(a.name for a in sim.mixed_agents()) == sorted(sim.agents)

    def test_mixed_agents_reproducible_with_seed(self, make_sim):
        sim = make_sim()
        sim.random = random.Random(1)
        first = [a.name for a in sim.mixed_agents()]
        sim.random = random.Random(1)
        assert [a.name for a in sim.mixed_agents()] == first

    def test_mixed_agents_shuffles(self, make_sim, defs):
        sim = make_sim(defs.new_model(n_firms=30))
        orders = {tuple(a.name for a in sim.mixed_agents()) for _ in range(5)}
        assert len(orders) > 1

    def test_mixed_agents_skips_agents_that_left(self, make_sim):
        sim = make_sim()
        seen = []
        for agent in sim.mixed_agents():
            seen.append(agent.name)
            for name in list(sim.agents):
                if name != agent.name:
                    sim.exit_simulation(name)
        assert len(seen) == 1

    def test_mixed_spaces(self, make_sim):
        sim = make_sim()
        assert [s.name for s in sim.mixed_spaces()] == ["Market"]


# ===========================================================================
# Integration: execute_simulation
# ===========================================================================

def _results(sim):
    """ {observer_name: DataFrame} read from the parquet files """
    return {name: pd.read_parquet(obs.filename) for name, obs in sim.observers.items()}


@pytest.mark.parametrize("fmt", ["new", "old"])
class TestExecuteSimulation:
    def _run(self, make_sim, defs, fmt):
        sim = make_sim(getattr(defs, fmt + "_model")(),
                       getattr(defs, fmt + "_scenarios")(), initialize=False)
        sim.execute_simulation()
        return sim

    def test_agents_and_spaces_act_every_step(self, make_sim, defs, fmt):
        sim = self._run(make_sim, defs, fmt)
        total_steps = defs.N_RUNS * defs.N_STEPS
        assert all(a.steps_done == total_steps for a in sim.agents.values())
        assert sim.spaces["Market"].updates == total_steps

    def test_variables_initialized(self, make_sim, defs, fmt):
        sim = self._run(make_sim, defs, fmt)
        for agent in sim.agents.values():
            assert agent.c == 1.5 and 0 <= agent.k <= 1
            assert agent.active_scenario is sim.scenarios["S1"]
        assert sim.spaces["Market"].D_t == 10
        assert sim.scenarios["S1"].omega == 0.5

    def test_observation_files(self, make_sim, defs, fmt, runs_dir):
        sim = self._run(make_sim, defs, fmt)
        files = sorted(os.listdir(runs_dir(sim.path_to_app)))
        assert len(files) == 2 and all(f.endswith(".parquet") for f in files)
        assert all(obs.closed for obs in sim.observers.values())

    def test_agent_observations(self, make_sim, defs, fmt):
        df = _results(self._run(make_sim, defs, fmt))["Firm_obs1"]
        assert len(df) == defs.N_FIRMS * defs.N_RUNS * defs.N_STEPS
        assert set(df["scenario"]) == {"S1"}
        assert set(df["run"]) == set(range(defs.N_RUNS))
        assert set(df["step"]) == set(range(defs.N_STEPS))
        assert set(df["agent_name"]) == {f"Firm_{i}" for i in range(defs.N_FIRMS)}
        assert set(df["c"]) == {1.5}
        assert set(df["agent_role"]) == {DEFAULT_ROLE}
        assert "k" not in df.columns  # not observed

    def test_space_observations(self, make_sim, defs, fmt):
        df = _results(self._run(make_sim, defs, fmt))["Market_obs1"]
        assert len(df) == defs.N_RUNS * defs.N_STEPS
        assert set(df["space_name"]) == {"Market"}
        assert "agent_role" not in df.columns
        assert set(df["D_t"]) == {10.0}


class TestSimulationHooks:
    def test_pre_simulation(self, make_sim):
        assert make_sim().pre_simulation() is None

    def test_post_simulation_reports_empty_observers(self, make_sim, capsys):
        sim = make_sim()
        sim.post_simulation()
        assert "made no observations" in capsys.readouterr().out

    def test_run_simulation_sets_active_scenario(self, make_sim, defs):
        scenarios = defs.new_scenarios(no_of_runs=1, no_of_steps=1)
        scenarios["scenarios"]["S2"] = dict(scenarios["scenarios"]["S1"])
        sim = make_sim(scenarios=scenarios)
        sim.run_simulation()
        assert sim.active_scenario is sim.scenarios["S2"]
        df = pd.read_parquet(sim.observers["Firm_obs1"].filename)
        assert set(df["scenario"]) == {"S1", "S2"}
