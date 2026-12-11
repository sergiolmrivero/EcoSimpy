# -*- coding: utf-8 -*-
"""
Tests of the parallel runs (phase 5): Simulation.run_simulation(parallel_runs)
executes the runs of the scenarios in processes and gives the same
observation files as the serial execution with the same seed.
"""

import copy
import os

import pandas as pd
import pytest

from EcoSimpy import Simulation
from EcoSimpy.observer import Observer

import importlib.util

# the tests' conftest (a conftest.py also exists in the project root)
_spec = importlib.util.spec_from_file_location(
    "tests_conftest", os.path.join(os.path.dirname(__file__), "conftest.py"))
_conftest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_conftest)
GOLDEN_AGENTS_PY = _conftest.GOLDEN_AGENTS_PY
GOLDEN_SEED = _conftest.GOLDEN_SEED
GOLDEN_SPACES_PY = _conftest.GOLDEN_SPACES_PY
_forget_user_modules = _conftest._forget_user_modules
golden_model = _conftest.golden_model
golden_scenarios = _conftest.golden_scenarios

SORT = ["scenario", "run", "step"]


def scenarios(no_of_runs=3, no_of_steps=5, reset=True, second_reset=True):
    """ Two scenarios of the golden simulation; the second one with other
    initial values """
    defs = golden_scenarios(no_of_runs=no_of_runs, no_of_steps=no_of_steps)
    first = defs["scenarios"]["S1"]
    first["scenario_parameters"]["reset_each_run"] = reset
    first["scenario_parameters"]["reset_spaces_each_run"] = reset
    second = copy.deepcopy(first)
    second["scenario_parameters"]["reset_each_run"] = second_reset
    second["scenario_parameters"]["reset_spaces_each_run"] = second_reset
    second["spaces_init"]["Bank"]["rate"]["var_value"] = 2.0
    defs["scenarios"]["S2"] = second
    return defs


@pytest.fixture
def run_sim(sim_app):
    """ Factory: run_sim(name, parallel_runs=None, model=None, scenarios=None,
    seed=GOLDEN_SEED) -> (simulation, {observer_name: DataFrame}) """

    def run(name, parallel_runs=None, model=None, scenarios_def=None,
            seed=GOLDEN_SEED, **run_args):
        _forget_user_modules()
        app = sim_app(model or golden_model(), scenarios_def or scenarios(),
                      name=name, agents_py=GOLDEN_AGENTS_PY,
                      spaces_py=GOLDEN_SPACES_PY)
        sim = Simulation(app, seed=seed)
        sim.execute_simulation(parallel_runs=parallel_runs, **run_args)
        return sim, {obs_name: sorted_obs(obs.filename)
                     for obs_name, obs in sim.observers.items()}

    return run


def sorted_obs(filename):
    frame = pd.read_parquet(filename).drop(columns=["time"])
    names = [column for column in frame.columns if column.endswith("_name")]
    return frame.sort_values(SORT + names, kind="stable").reset_index(drop=True)


def assert_same(first, second):
    assert first.keys() == second.keys()
    for name in first:
        pd.testing.assert_frame_equal(first[name], second[name], check_dtype=True)


class TestParallelEqualsSerial:

    def test_same_observations(self, run_sim):
        _, serial = run_sim("serial")
        sim, parallel = run_sim("parallel", parallel_runs=3)
        assert_same(serial, parallel)
        # every scenario and run is there
        firms = next(iter(parallel.values()))
        assert sorted(firms["scenario"].unique()) == ["S1", "S2"]
        assert sorted(firms["run"].unique().tolist()) == [0, 1, 2]

    def test_rows_in_serial_order(self, run_sim, sim_app):
        """ The files have the rows in the order of the serial execution """
        sim, _ = run_sim("parallel_order", parallel_runs=4)
        for obs in sim.observers.values():
            frame = pd.read_parquet(obs.filename)
            keys = list(zip(frame["scenario"], frame["run"]))
            assert keys == sorted(keys)

    def test_one_file_per_observer_and_no_temporary_dirs(self, run_sim):
        sim, _ = run_sim("files", parallel_runs=2)
        names = sorted(os.listdir(sim.path_to_runs))
        assert names == sorted(os.path.basename(obs.filename)
                               for obs in sim.observers.values())

    def test_more_processes_than_runs(self, run_sim):
        _, serial = run_sim("serial_small", scenarios_def=scenarios(no_of_runs=1))
        _, parallel = run_sim("parallel_small", parallel_runs=8,
                              scenarios_def=scenarios(no_of_runs=1))
        assert_same(serial, parallel)

    def test_event_schedule_two_phase(self, run_sim):
        model = golden_model({"Schd": {"schedule_type": "EventSchedule",
                                       "execution": "two_phase"}})
        _, serial = run_sim("serial_events", model=model)
        _, parallel = run_sim("parallel_events", parallel_runs=3, model=model)
        assert_same(serial, parallel)

    def test_parallel_runs_from_simulation_parameters(self, run_sim, capsys):
        model = golden_model()
        model["simulation_parameters"]["parallel_runs"] = 2
        _, serial = run_sim("serial_param")
        capsys.readouterr()
        _, parallel = run_sim("parallel_param", model=model)
        assert "in 2 processes" in capsys.readouterr().out
        assert_same(serial, parallel)

    def test_argument_has_precedence(self, run_sim, capsys):
        model = golden_model()
        model["simulation_parameters"]["parallel_runs"] = 2
        run_sim("argument", model=model, parallel_runs=1)
        assert "processes" not in capsys.readouterr().out


class TestDependentRuns:

    def test_reset_false_runs_serially(self, run_sim, capsys):
        defs = scenarios(second_reset=False)
        _, serial = run_sim("serial_dep", scenarios_def=defs)
        capsys.readouterr()
        _, parallel = run_sim("parallel_dep", parallel_runs=3, scenarios_def=defs)
        out = capsys.readouterr().out
        assert "Scenario S2: reset_each_run is false" in out
        assert "3 runs in 3 processes" in out      # only the runs of S1
        assert_same(serial, parallel)


class TestSeedAndErrors:

    def test_unseeded_draws_and_prints_a_seed(self, run_sim, capsys):
        sim, first = run_sim("unseeded", parallel_runs=2, seed=None)
        out = capsys.readouterr().out
        assert "Parallel runs without a seed: the seed is" in out
        assert sim.seeded
        # the printed seed reproduces the simulation (serially)
        _, again = run_sim("reseeded", seed=sim.seed)
        assert_same(first, again)

    @pytest.mark.parametrize("value", [0, -1, 1.5, "2", True])
    def test_invalid_parallel_runs(self, run_sim, value):
        with pytest.raises(ValueError, match="parallel_runs"):
            run_sim("invalid", parallel_runs=value)

    def test_error_in_a_run_names_the_run(self, sim_app):
        _forget_user_modules()
        agents_py = GOLDEN_AGENTS_PY + '''

class Household(Household):
    def step(self):
        if self.simulation.schedule.run_nr == 1:
            raise RuntimeError("broken agent")
        super().step()
'''
        app = sim_app(golden_model(), scenarios(no_of_runs=2), name="broken",
                      agents_py=agents_py, spaces_py=GOLDEN_SPACES_PY)
        sim = Simulation(app, seed=GOLDEN_SEED)
        with pytest.raises(RuntimeError, match="broken agent") as info:
            sim.execute_simulation(parallel_runs=2)
        assert any("run 1 of the scenario S1" in note
                   for note in getattr(info.value, "__notes__", []))
        assert not any(name.startswith(".parallel_runs_")
                       for name in os.listdir(sim.path_to_runs))


class TestSeedRun:

    def test_runs_do_not_depend_on_the_previous_runs(self, run_sim):
        """ With a seed, a run draws the same numbers whatever the runs
        before it: the run 1 of a 2-run scenario equals the run 1 of a
        3-run scenario, and S2 does not depend on S1's runs """
        _, two = run_sim("two_runs", scenarios_def=scenarios(no_of_runs=2))
        _, three = run_sim("three_runs", scenarios_def=scenarios(no_of_runs=3))
        for name in two:
            pd.testing.assert_frame_equal(
                two[name][two[name]["run"] == 1].reset_index(drop=True),
                three[name][three[name]["run"] == 1].reset_index(drop=True))

    def test_without_seed_does_nothing(self, sim_app):
        _forget_user_modules()
        app = sim_app(golden_model(), scenarios(), name="noseed",
                      agents_py=GOLDEN_AGENTS_PY, spaces_py=GOLDEN_SPACES_PY)
        sim = Simulation(app)
        assert sim.seed_run("S1", 0) is None

    def test_distinct_seeds(self, sim_app):
        _forget_user_modules()
        app = sim_app(golden_model(), scenarios(), name="seeds",
                      agents_py=GOLDEN_AGENTS_PY, spaces_py=GOLDEN_SPACES_PY)
        sim = Simulation(app, seed=1)
        seeds = {sim.seed_run(s, r) for s in ("S1", "S2") for r in (None, 0, 1, 10)}
        assert len(seeds) == 8
        assert sim.seed_run("S1", 1) == Simulation(app, seed=1).seed_run("S1", 1)


class TestAppendFile:

    def test_append_file(self, tmp_path):
        class Entity:
            def __init__(self, name, x):
                self.name, self.x = name, x

        class FakeSchedule:
            step, now, has_sim_time = 0, 0, False
            scenario_name, run_nr = "S", 0

        class FakeSim:
            name = "Sim"
            schedule = FakeSchedule()

        def observer(folder):
            folder.mkdir()
            return Observer("Obs", FakeSim(), Entity, {"x": True}, str(folder))

        source = observer(tmp_path / "a")
        for x in range(3):
            source.observe(0, Entity("e", x))
        source_file = source.close()

        target = observer(tmp_path / "b")
        target.observe(0, Entity("e", 10))
        assert target.append_file(source_file) == 3
        assert target.append_file(source_file) == 3
        assert target.obs_no == 7
        frame = pd.read_parquet(target.close())
        assert frame["x"].tolist() == [10, 0, 1, 2, 0, 1, 2]

    def test_append_file_closed(self, tmp_path):
        class Entity:
            name, x = "e", 1

        class FakeSchedule:
            step, now, has_sim_time = 0, 0, False
            scenario_name, run_nr = "S", 0

        class FakeSim:
            name = "Sim"
            schedule = FakeSchedule()

        obs = Observer("Obs", FakeSim(), Entity, {"x": True}, str(tmp_path))
        obs.close()
        with pytest.raises(RuntimeError, match="closed"):
            obs.append_file("whatever.parquet")


class TestResetSpacesOrder:

    def test_agents_see_the_reset_spaces(self, sim_app):
        """ With reset_spaces_each_run, pre_run initializes the spaces before
        the agents (as pre_scenario): an agent that reads a space when the
        run starts (set_active_scenario) sees its initial values """
        _forget_user_modules()
        agents_py = GOLDEN_AGENTS_PY + '''

SEEN = []


class Household(Household):
    def set_active_scenario(self, a_scenario):
        super().set_active_scenario(a_scenario)
        if self.name == "Household_0":
            SEEN.append(self.spaces["Bank"].rate)
'''
        app = sim_app(golden_model(), scenarios(no_of_runs=3), name="order",
                      agents_py=agents_py, spaces_py=GOLDEN_SPACES_PY)
        sim = Simulation(app, seed=GOLDEN_SEED)
        sim.execute_simulation()
        import sys
        seen = sys.modules["agents"].SEEN
        # S1: pre_scenario + 3 runs (rate 1.0); S2: the same (rate 2.0)
        assert seen == [1.0] * 4 + [2.0] * 4
