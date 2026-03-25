# -*- coding: utf-8 -*-
"""
Hybrid tests for src/EcoSimpy/observer.py
  - Smoke: importability and interface surface
  - Unit: Observer.__init__, add_observables_keys, update_observation_keys,
          define_observable_vars, create_observables, append_observation,
          set_observation, basic_observation, create_dataframe, save_dataframe,
          observe, ObserverCreator
"""



# ===========================================================================
# Note: the test_unknown_class_name_raises_attribute_error test documents 
# a bug in observer.py: ObserverCreator catches the NameError from eval() 
# in the first try block but the second try block still unconditionally 
# references self.observer_class, which was never assigned, producing an 
# unhandled AttributeError. The two try blocks should be merged or an 
# else clause used.
# The test is currently written to document the existing behaviour, not to
# assert the intended behaviour (which is that an unknown class name should not raise an error).
# ===========================================================================


import pytest
import datetime
import pandas as pd
from unittest.mock import MagicMock, patch, call

from EcoSimpy.observer import Observer, ObserverCreator


# ── helpers ────────────────────────────────────────────────────────────────────


def _make_schedule(scenario_name="Sc1", run_nr=0):
    s = MagicMock()
    s.scenario_name = scenario_name
    s.run_nr = run_nr
    return s


def _make_model(model_name="M1", schedule=None):
    m = MagicMock()
    m.name = model_name
    m.schedule = schedule or _make_schedule()
    return m


def _make_simulation(sim_name="Sim1"):
    s = MagicMock()
    s.name = sim_name
    return s


def _make_observer(
    name="obs1",
    model=None,
    simulation=None,
    entity_class="AgentA",
    agent_vars=None,
    path_to_results="results/",
):
    """Return a fully-constructed Observer with the given parameters."""
    if model is None:
        model = _make_model()
    if simulation is None:
        simulation = _make_simulation()
    if agent_vars is None:
        agent_vars = ["wealth", "age"]
    return Observer(name, model, simulation, entity_class, agent_vars, path_to_results)


# ── TestSmoke ──────────────────────────────────────────────────────────────────


class TestSmoke:
    def test_import_observer(self):
        from EcoSimpy.observer import Observer
        assert Observer is not None

    def test_import_observer_creator(self):
        from EcoSimpy.observer import ObserverCreator
        assert ObserverCreator is not None

    def test_observer_callable(self):
        assert callable(Observer)

    def test_observer_creator_callable(self):
        assert callable(ObserverCreator)

    def test_observer_expected_methods(self):
        for method in [
            "define_observable_entity", "add_observables_keys",
            "update_observation_keys", "define_observable_vars",
            "basic_observation", "create_observables",
            "append_observation", "set_observation",
            "create_dataframe", "save_dataframe", "observe",
        ]:
            assert hasattr(Observer, method), f"Missing method: {method}"


# ── TestObserverInit ───────────────────────────────────────────────────────────


class TestObserverInit:
    def test_name_stored(self):
        obs = _make_observer(name="my_obs")
        assert obs.name == "my_obs"

    def test_model_stored(self):
        model = _make_model()
        obs = _make_observer(model=model)
        assert obs.model is model

    def test_simulation_stored(self):
        sim = _make_simulation()
        obs = _make_observer(simulation=sim)
        assert obs.simulation is sim

    def test_schedule_taken_from_model(self):
        sched = _make_schedule()
        model = _make_model(schedule=sched)
        obs = _make_observer(model=model)
        assert obs.schedule is sched

    def test_observable_entity_stored(self):
        obs = _make_observer(entity_class="MyAgent")
        assert obs.observable_entity == "MyAgent"

    def test_agent_vars_stored(self):
        obs = _make_observer(agent_vars=["x", "y"])
        assert obs.agent_vars == ["x", "y"]

    def test_path_to_results_stored(self):
        obs = _make_observer(path_to_results="out/")
        assert obs.path_to_results == "out/"

    def test_obs_no_starts_at_zero(self):
        obs = _make_observer()
        assert obs.obs_no == 0

    def test_filename_starts_none(self):
        obs = _make_observer()
        assert obs.filename is None

    def test_first_flag_is_true(self):
        obs = _make_observer()
        assert obs.first is True

    def test_observation_starts_none(self):
        obs = _make_observer()
        assert obs.observation is None


# ── TestAddObservablesKeys ─────────────────────────────────────────────────────


class TestAddObservablesKeys:
    def test_keys_present(self):
        obs = _make_observer()
        for key in ["model", "simulation", "observer", "scenario", "run", "step", "time", "agent_name"]:
            assert key in obs.observables_keys

    def test_model_name_correct(self):
        obs = _make_observer(model=_make_model(model_name="Eco"))
        assert obs.observables_keys["model"] == ["Eco"]

    def test_simulation_name_correct(self):
        obs = _make_observer(simulation=_make_simulation(sim_name="S42"))
        assert obs.observables_keys["simulation"] == ["S42"]

    def test_observer_name_correct(self):
        obs = _make_observer(name="watcher")
        assert obs.observables_keys["observer"] == ["watcher"]

    def test_scenario_name_correct(self):
        sched = _make_schedule(scenario_name="ScA")
        obs = _make_observer(model=_make_model(schedule=sched))
        assert obs.observables_keys["scenario"] == ["ScA"]

    def test_run_starts_at_zero(self):
        obs = _make_observer()
        assert obs.observables_keys["run"] == [0]

    def test_step_starts_at_zero(self):
        obs = _make_observer()
        assert obs.observables_keys["step"] == [0]

    def test_agent_name_is_space(self):
        obs = _make_observer()
        assert obs.observables_keys["agent_name"] == [" "]

    def test_time_is_iso_string(self):
        obs = _make_observer()
        # Must be parseable as ISO date
        datetime.datetime.fromisoformat(obs.observables_keys["time"][0])


# ── TestDefineObservableVars ───────────────────────────────────────────────────


class TestDefineObservableVars:
    def test_vars_initialised_in_agent_observables(self):
        obs = _make_observer(agent_vars=["health", "money"])
        assert "health" in obs.agent_observables
        assert "money" in obs.agent_observables

    def test_initial_values_are_zero_lists(self):
        obs = _make_observer(agent_vars=["v1"])
        assert obs.agent_observables["v1"] == [0]

    def test_agent_observation_initialised_to_space(self):
        obs = _make_observer(agent_vars=["v1"])
        assert obs.agent_observation["v1"] == " "

    def test_raises_if_entity_class_is_none(self):
        model = _make_model()
        sim = _make_simulation()
        with pytest.raises(ValueError):
            Observer("obs", model, sim, None, ["v1"], "results/")


# ── TestCreateObservables ──────────────────────────────────────────────────────


class TestCreateObservables:
    def test_observables_contains_key_columns(self):
        obs = _make_observer(agent_vars=["wealth"])
        for key in ["model", "simulation", "observer", "scenario", "run", "step", "time", "agent_name", "wealth"]:
            assert key in obs.observables

    def test_observables_is_merged_dict(self):
        obs = _make_observer(agent_vars=["v1", "v2"])
        assert "v1" in obs.observables
        assert "v2" in obs.observables
        assert "model" in obs.observables


# ── TestUpdateObservationKeys ──────────────────────────────────────────────────


class TestUpdateObservationKeys:
    def test_updates_all_keys(self):
        sched = _make_schedule(scenario_name="ScX", run_nr=3)
        model = _make_model(model_name="Eco", schedule=sched)
        sim = _make_simulation(sim_name="SimX")
        obs = _make_observer(name="obsX", model=model, simulation=sim)
        obs.step = 7
        obs.update_observation_keys()
        assert obs.observation_keys["model"] == "Eco"
        assert obs.observation_keys["simulation"] == "SimX"
        assert obs.observation_keys["observer"] == "obsX"
        assert obs.observation_keys["scenario"] == "ScX"
        assert obs.observation_keys["run"] == 3
        assert obs.observation_keys["step"] == 7

    def test_time_is_iso_string(self):
        obs = _make_observer()
        obs.step = 0
        obs.update_observation_keys()
        datetime.datetime.fromisoformat(obs.observation_keys["time"])


# ── TestAppendAndSetObservation ────────────────────────────────────────────────


class TestAppendAndSetObservation:
    def _obs_with_observation(self):
        obs = _make_observer(agent_vars=["w"])
        obs.observables = {"model": ["M"], "w": [10]}
        obs.observation = {"model": "M2", "w": 20}
        return obs

    def test_append_observation_grows_lists(self):
        obs = self._obs_with_observation()
        obs.append_observation()
        assert obs.observables["w"] == [10, 20]
        assert obs.observables["model"] == ["M", "M2"]

    def test_set_observation_overwrites_index_zero(self):
        obs = self._obs_with_observation()
        obs.set_observation()
        assert obs.observables["w"] == [20]
        assert obs.observables["model"] == ["M2"]


# ── TestBasicObservation ───────────────────────────────────────────────────────


class TestBasicObservation:
    def _setup(self, agent_vars=None):
        """Return observer whose model.agents_of_type returns one stub agent."""
        if agent_vars is None:
            agent_vars = ["wealth"]
        sched = _make_schedule(scenario_name="Sc", run_nr=1)
        model = _make_model(schedule=sched)
        sim = _make_simulation()
        obs = Observer("obs", model, sim, "AgentA", agent_vars, "results/")

        stub_agent = MagicMock()
        stub_agent.wealth = 42
        model.agents_of_type.return_value = {"a1": stub_agent}
        return obs, stub_agent

    def test_sets_observation_on_first_call(self):
        obs, _ = self._setup()
        obs.observe(step=1)
        assert obs.observables["wealth"][0] == 42

    def test_first_flag_becomes_false_after_first_observe(self):
        obs, _ = self._setup()
        obs.observe(step=1)
        assert obs.first is False

    def test_appends_on_second_call(self):
        obs, stub = self._setup()
        obs.observe(step=1)
        stub.wealth = 99
        obs.observe(step=2)
        assert 99 in obs.observables["wealth"]

    def test_step_stored_on_observe(self):
        obs, _ = self._setup()
        obs.observe(step=5)
        assert obs.step == 5


# ── TestCreateDataframe ────────────────────────────────────────────────────────


class TestCreateDataframe:
    def test_creates_dataframe(self):
        obs = _make_observer(agent_vars=["v1"])
        obs.observables = {"model": ["M"], "v1": [1]}
        obs.create_dataframe()
        assert isinstance(obs.observations, pd.DataFrame)

    def test_dataframe_has_correct_columns(self):
        obs = _make_observer(agent_vars=["score"])
        obs.observables = {"model": ["M"], "score": [7]}
        obs.create_dataframe()
        assert "model" in obs.observations.columns
        assert "score" in obs.observations.columns

    def test_dataframe_has_correct_values(self):
        obs = _make_observer(agent_vars=["x"])
        obs.observables = {"x": [5, 10]}
        obs.create_dataframe()
        assert list(obs.observations["x"]) == [5, 10]


# ── TestSaveDataframe ──────────────────────────────────────────────────────────


class TestSaveDataframe:
    def test_saves_csv_to_correct_path(self, tmp_path):
        obs = _make_observer(path_to_results=str(tmp_path) + "/")
        obs.observables = {"x": [1, 2]}
        obs.create_dataframe()
        obs.save_dataframe("out.csv")
        expected = str(tmp_path) + "/out.csv"
        assert obs.filename == expected

    def test_csv_file_actually_written(self, tmp_path):
        obs = _make_observer(path_to_results=str(tmp_path) + "/")
        obs.observables = {"x": [3, 4]}
        obs.create_dataframe()
        obs.save_dataframe("data.csv")
        import os
        assert os.path.exists(str(tmp_path) + "/data.csv")

    def test_csv_content_correct(self, tmp_path):
        obs = _make_observer(path_to_results=str(tmp_path) + "/")
        obs.observables = {"val": [7, 8]}
        obs.create_dataframe()
        obs.save_dataframe("check.csv")
        df = pd.read_csv(str(tmp_path) + "/check.csv")
        assert list(df["val"]) == [7, 8]


# ── TestObserverCreator ────────────────────────────────────────────────────────


class TestObserverCreator:
    def _observer_def(self, obs_type="Observer", obs_name="obs1", obs_agent="AgentA", obs_vars=None):
        return [{
            "observer_type": obs_type,
            "observer_name": obs_name,
            "observer_agent": obs_agent,
            "observable_vars": obs_vars or ["wealth"],
        }]

    def test_observers_dict_empty_when_no_defs(self):
        model = _make_model()
        sim = _make_simulation()
        creator = ObserverCreator(model, sim, [], "results/")
        assert creator.observers == {}

    def test_unknown_class_name_raises_attribute_error(self):
        """ObserverCreator catches the NameError from eval() but its second try
        block still references self.observer_class (never assigned), so an
        AttributeError propagates — this documents the current behaviour."""
        model = _make_model()
        sim = _make_simulation()
        obs_def = self._observer_def(obs_type="NonExistentClass123")
        with pytest.raises(AttributeError):
            ObserverCreator(model, sim, obs_def, "results/")

    def test_creates_observer_instance_when_valid_class(self):
        """Use Observer itself as the type so eval('Observer') resolves."""
        model = _make_model()
        model.agents_of_type.return_value = {}
        sim = _make_simulation()
        obs_def = self._observer_def(obs_type="Observer", obs_name="my_obs")
        creator = ObserverCreator(model, sim, obs_def, "results/")
        assert "my_obs" in creator.observers
        assert isinstance(creator.observers["my_obs"], Observer)

    def test_model_stored(self):
        model = _make_model()
        sim = _make_simulation()
        creator = ObserverCreator(model, sim, [], "results/")
        assert creator.model is model

    def test_simulation_stored(self):
        model = _make_model()
        sim = _make_simulation()
        creator = ObserverCreator(model, sim, [], "results/")
        assert creator.simulation is sim

    def test_path_to_results_stored(self):
        model = _make_model()
        sim = _make_simulation()
        creator = ObserverCreator(model, sim, [], "my_path/")
        assert creator.path_to_results == "my_path/"
