# -*- coding: utf-8 -*-
"""
Tests for the event-driven agents (phase 2 of
docs/design/simulacao_orientada_a_eventos.md)

Example: an M/M/1 queue in continuous time, run by Simulation with an
EventSchedule. A Source agent makes Poisson arrivals (rate arrival_rate) to
a Server agent, which serves one customer at a time (exponential service,
rate service_rate). Both are EventAgents: they act only through events, and
are observed by the sampling of the schedule.
"""

import pandas as pd
import pytest

from EcoSimpy import Simulation


MM1_AGENTS_PY = '''
from EcoSimpy import EventAgent


class Source(EventAgent):
    """ Poisson arrivals to the server """

    def on_start(self, now):
        self.arrivals = 0
        self.server = next(iter(self.simulation.agents_of_type("Server").values()))
        self.schedule(self.interarrival(), "arrive")

    def interarrival(self):
        return self.simulation.random.expovariate(self.arrival_rate)

    def arrive(self):
        self.arrivals += 1
        self.last_arrival = self.now
        self.server.enqueue()
        if self.arrivals == self.max_arrivals:
            self.set_dead()
        else:
            self.schedule(self.interarrival(), "arrive")


class Server(EventAgent):
    """ One server, first come first served """

    def on_start(self, now):
        self.in_system = 0
        self.served = 0

    def enqueue(self):
        self.in_system += 1
        if self.in_system == 1:
            self.start_service()

    def start_service(self):
        self.schedule(self.simulation.random.expovariate(self.service_rate), "finish")

    def finish(self):
        self.in_system -= 1
        self.served += 1
        if self.in_system > 0:
            self.start_service()
'''

MM1_SPACES_PY = '''
from EcoSimpy import Space


class Hall(Space):
    pass
'''


def mm1_model(schedule_params=None):
    return {
        "simulation_name": "MM1",
        "model_name": "MM1",
        "simulation_parameters": {},
        "schedule": {"Events": {"schedule_type": "EventSchedule",
                                **(schedule_params or {})}},
        "spaces": {"Hall": {"space_type": "Hall"}},
        "agents": {"Source": {"agent_type": "Source", "agent_spaces": {},
                              "no_of_agents": 1, "has_observer": True},
                   "Server": {"agent_type": "Server", "agent_spaces": {},
                              "no_of_agents": 1, "has_observer": True}},
    }


def mm1_scenarios(horizon=2000, step_interval=0.5, no_of_runs=2,
                  arrival_rate=0.5, service_rate=1.0, max_arrivals=-1):
    var = lambda value, observed=False: {"var_type": "deterministic",
                                         "var_value": value, "observed": observed}
    return {"scenarios": {"S1": {
        "scenario_type": "Scenario",
        "scenario_parameters": {"no_of_runs": no_of_runs, "no_of_steps": horizon,
                                "step_unit": "time", "step_interval": step_interval},
        "scenario_variables": {},
        "spaces_init": {},
        "agents_init": {
            "Source": {"arrival_rate": var(arrival_rate),
                       "max_arrivals": var(max_arrivals),
                       "arrivals": var(0, True), "last_arrival": var(0.0, True)},
            "Server": {"service_rate": var(service_rate),
                       "in_system": var(0, True), "served": var(0, True)}},
    }}}


@pytest.fixture
def run_mm1(sim_app):
    """ Factory: run_mm1(seed=..., name=..., schedule_params=..., **scenario)
    -> {observer_name: DataFrame} (without the wall-clock column) """
    def run(seed=11, name="mm1", schedule_params=None, **scenario_args):
        import sys
        for module in ("agents", "spaces"):
            sys.modules.pop(module, None)
        app = sim_app(mm1_model(schedule_params), mm1_scenarios(**scenario_args),
                      name=name, agents_py=MM1_AGENTS_PY, spaces_py=MM1_SPACES_PY)
        sim = Simulation(app, seed=seed)
        sim.execute_simulation()
        return {obs_name: pd.read_parquet(obs.filename).drop(columns=["time"])
                for obs_name, obs in sim.observers.items()}
    return run


@pytest.fixture
def mm1(run_mm1):
    return run_mm1()


class TestMM1:
    def test_one_observation_per_sample(self, mm1):
        server = mm1["Server_obs1"]
        # 2 runs x 2000 / 0.5 samples, one server
        assert len(server) == 2 * 4000
        assert list(server["step"][:4]) == [0, 1, 2, 3]
        assert server["step"].dtype == "int64"

    def test_sim_time_is_step_times_interval(self, mm1):
        server = mm1["Server_obs1"]
        assert server["sim_time"].dtype == "float64"
        assert (server["sim_time"] == server["step"] * 0.5).all()

    def test_events_happen_at_fractional_times(self, mm1):
        last = mm1["Source_obs1"]["last_arrival"]
        assert (last % 0.5 != 0).any()

    def test_conservation(self, mm1):
        source = mm1["Source_obs1"].set_index(["run", "step"])
        server = mm1["Server_obs1"].set_index(["run", "step"])
        assert (source["arrivals"] - server["served"] == server["in_system"]).all()
        assert (server["in_system"] >= 0).all()

    def test_mean_number_in_system(self, mm1):
        # M/M/1 with rho = 0.5: L = rho / (1 - rho) = 1
        mean = mm1["Server_obs1"]["in_system"].mean()
        assert 0.6 < mean < 1.6

    def test_state_restarts_each_run(self, mm1):
        source = mm1["Source_obs1"]
        first = source[source["step"] == 0]
        assert list(first["run"]) == [0, 1]
        assert (first["arrivals"] == 0).all()
        assert source.groupby("run")["arrivals"].max().min() > 800

    def test_reproducible(self, mm1, run_mm1):
        again = run_mm1(name="again")
        for name in mm1:
            pd.testing.assert_frame_equal(mm1[name], again[name])

    def test_other_seed(self, mm1, run_mm1):
        other = run_mm1(seed=12, name="other")
        assert not mm1["Server_obs1"].equals(other["Server_obs1"])

    def test_dead_agent_stops_and_is_not_observed(self, run_mm1):
        obs = run_mm1(name="dead", no_of_runs=1, horizon=100, max_arrivals=5)
        source, server = obs["Source_obs1"], obs["Server_obs1"]
        # the source leaves the simulation at its 5th arrival, before the
        # sampling of that time: its last observation has 4 arrivals
        assert source["arrivals"].max() == 4
        assert len(source) < len(server) == 200
        assert server["served"].iloc[-1] == 5

    def test_without_ticks(self, run_mm1):
        obs = run_mm1(name="noticks", schedule_params={"ticks": False})
        server = obs["Server_obs1"]
        assert len(server) == 2 * 4000
        assert 0.6 < server["in_system"].mean() < 1.6


class TestEventAgentWithMixedSchedule:
    def test_event_agent_runs_and_is_observed_in_dev_step(self):
        # the golden simulation with MixedSchedule has no EventAgent; an
        # EventAgent works there as a DiscreteEventAgent (step each step)
        from EcoSimpy import EventAgent, MixedSchedule
        from unittest.mock import MagicMock
        sim = MagicMock()
        sim.spaces = {}
        sim.schedule = MixedSchedule("M", sim)
        observer = MagicMock()
        sim.observers_by_role = {"T": {"default": {"o": observer}}}
        agent = EventAgent(sim, None, 0, {"agent_type": "T", "agent_spaces": {}})
        sim.mixed_agents.side_effect = lambda: iter([agent])
        sim.mixed_spaces.side_effect = lambda: iter([])
        sim.schedule.execute("scn", "step", 1, 3, 0)
        assert [c.args[0] for c in observer.observe.call_args_list] == [0, 1, 2]
