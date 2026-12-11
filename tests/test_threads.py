# -*- coding: utf-8 -*-
"""
Tests for the parallel execution of EventSchedule with threads (phase 4 of
docs/design/simulacao_orientada_a_eventos.md)

- parameters (execution "threads", max_workers, min_parallel_batch,
  check_parallel) and the thread pool of each run
- decisions in the pool, in chunks; buffered events and deferred changes
  merged in the batch order; commits and observation in the main thread
- errors of a thread raised in the main thread with the agent name
- results equal to the serial two-phase execution
- check_parallel detects the models that break the two-phase contract
"""

import random
import threading
import time
import warnings
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from EcoSimpy import DiscreteEventAgent, EventAgent, ScheduleCreator, Simulation
from EcoSimpy.event import Event
from EcoSimpy.schedule import (EventSchedule, ParallelOrderWarning, deferred,
                               gil_enabled, _chunks, _same_state)


MAIN = threading.main_thread().ident
# the thread of the last decision of each agent (kept outside the agents:
# it is not part of the state of the model)
THREADS = {}


class FakeSimulation(object):
    """ A small simulation: the agents act in the order given (order) """
    def __init__(self, **params):
        params.setdefault("execution", "threads")
        params.setdefault("max_workers", 4)
        params.setdefault("min_parallel_batch", 1)
        self.agents = {}
        self.spaces = {}
        self.observers_by_role = {}
        self.order = None
        self.random = random.Random(3)
        self.seed_sequence = np.random.SeedSequence(3)
        self.schedule = EventSchedule("E", self, **params)

    def agent_rng(self, name, scenario="", run=""):
        key = [len(name), *name.encode(), len(str(run)), *str(run).encode()]
        return np.random.default_rng(np.random.SeedSequence(3, spawn_key=tuple(key)))

    def enter_simulation(self, name, agent):
        if deferred(self, self.enter_simulation, name, agent):
            return
        self.agents[name] = agent

    def exit_simulation(self, name):
        if deferred(self, self.exit_simulation, name):
            return
        self.agents.pop(name, None)

    def mixed_agents(self):
        names = self.order or list(self.agents)
        return iter([self.agents[n] for n in names if n in self.agents])

    def mixed_spaces(self):
        return iter(list(self.spaces.values()))


def _agent(cls, sim, number):
    return cls(sim, None, number, {"agent_type": cls.__name__, "agent_prefix": "A",
                                   "agent_spaces": []})


def _observe_into(sim, log, agent_type, attribute):
    observer = MagicMock()
    observer.observe.side_effect = lambda step, agent: log.append(
        (step, agent.name, getattr(agent, attribute), threading.get_ident()))
    sim.observers_by_role[agent_type] = {"default": {"o": observer}}


class Pricer(DiscreteEventAgent):
    """ Follows the contract: reads the shared price, draws from its rng,
    writes its own state; slow enough to overlap in the threads """
    def step(self):
        time.sleep(0.0005)
        THREADS[self.name] = threading.get_ident()
        self.bid = self.simulation.price * 10 + float(self.rng.random())


class Grabber(DiscreteEventAgent):
    """ Breaks the contract: writes the shared state in its step """
    def step(self):
        self.ticket = self.simulation.counter
        self.simulation.counter += 1


def _run_pricers(n_agents=12, steps=3, **params):
    sim = FakeSimulation(**params)
    sim.price = 2.0
    agents = [_agent(Pricer, sim, n) for n in range(n_agents)]
    sim.order = [a.name for a in reversed(agents)]
    log = []
    _observe_into(sim, log, "Pricer", "bid")
    sim.schedule.execute("scn", "step", 1, steps, 0)
    return sim, agents, log


# ===========================================================================
# parameters and pool
# ===========================================================================

class TestParams:
    def test_defaults(self):
        schd = EventSchedule("E", None)
        assert schd.min_parallel_batch == EventSchedule.DEFAULT_MIN_PARALLEL_BATCH
        assert schd.max_workers >= 1
        assert schd.check_parallel is False
        assert "threads" in EventSchedule.EXECUTIONS

    def test_from_model_json(self):
        schd = ScheduleCreator(None, {"S": {
            "schedule_type": "EventSchedule", "execution": "threads",
            "max_workers": 3, "min_parallel_batch": 10,
            "check_parallel": True}}).provided_schedule
        assert (schd.execution, schd.max_workers, schd.min_parallel_batch,
                schd.check_parallel) == ("threads", 3, 10, True)

    @pytest.mark.parametrize("name, value", [("max_workers", 0), ("max_workers", 1.5),
                                             ("min_parallel_batch", -1),
                                             ("min_parallel_batch", "8")])
    def test_invalid(self, name, value):
        with pytest.raises(ValueError, match=name):
            EventSchedule("E", None, **{name: value})

    def test_chunks(self):
        assert _chunks(list(range(10)), 3) == [[0, 1, 2, 3], [4, 5, 6], [7, 8, 9]]
        assert _chunks([1, 2], 8) == [[1], [2]]
        assert _chunks([], 4) == []

    def test_pool_lives_during_the_run(self):
        sim = FakeSimulation()
        seen = []
        _agent(Pricer, sim, 0).step = lambda: seen.append(sim.schedule._executor)
        sim.price = 1
        sim.schedule.execute("scn", "step", 1, 2, 0)
        assert seen[0] is not None and seen[0] is seen[1]
        assert sim.schedule._executor is None

    def test_pool_closed_after_an_error(self):
        sim = FakeSimulation()

        class Failing(DiscreteEventAgent):
            def step(self):
                raise KeyError("boom")

        _agent(Failing, sim, 0)
        with pytest.raises(KeyError):
            sim.schedule.execute("scn", "step", 1, 2, 0)
        assert sim.schedule._executor is None and not sim.schedule.deciding

    def test_gil_reported_once(self, capsys):
        sim = FakeSimulation()
        sim.schedule.execute("scn", "step", 1, 1, 0)
        sim.schedule.execute("scn", "step", 1, 1, 1)
        out = capsys.readouterr().out
        assert out.count("execution 'threads' with 4 workers") == 1
        assert ("enabled" if gil_enabled() else "disabled") in out

    def test_two_phase_and_serial_have_no_pool(self):
        for execution in ("serial", "two_phase"):
            sim = FakeSimulation(execution=execution)
            seen = []
            _agent(Pricer, sim, 0).step = lambda: seen.append(sim.schedule._executor)
            sim.schedule.execute("scn", "step", 1, 1, 0)
            assert seen == [None]


# ===========================================================================
# decisions in the pool
# ===========================================================================

class TestThreadedDecisions:
    def test_decisions_in_worker_threads_in_chunks(self):
        sim, agents, _ = _run_pricers(steps=1)
        threads = [THREADS[a.name] for a in reversed(agents)]   # batch order
        assert MAIN not in threads
        assert 1 < len(set(threads)) <= 4
        # each thread decided a contiguous chunk of the batch
        runs = [t for i, t in enumerate(threads) if i == 0 or threads[i - 1] != t]
        assert len(runs) == len(set(runs))

    def test_observation_and_commit_in_the_main_thread(self):
        _, _, log = _run_pricers(steps=2)
        assert {entry[3] for entry in log} == {MAIN}

    def test_small_batch_in_the_main_thread(self):
        sim, agents, _ = _run_pricers(n_agents=3, steps=1, min_parallel_batch=4)
        assert {THREADS[a.name] for a in agents} == {MAIN}

    def test_same_results_as_two_phase(self):
        _, _, serial_log = _run_pricers(execution="two_phase")
        for _ in range(5):
            _, _, threads_log = _run_pricers()
            assert ([e[:3] for e in threads_log] == [e[:3] for e in serial_log])

    def test_events_and_deferred_changes_in_the_batch_order(self):
        sim = FakeSimulation(ticks=False, sampling=False)
        schd, log = sim.schedule, []

        def decide(index):
            # the later items finish first
            time.sleep(0.001 * (8 - index))
            schd.schedule_at(5, log.append, ("event", index))
            schd.defer(log.append, ("deferred", index))

        schd.run_batch([lambda i=i: decide(i) for i in range(8)],
                       [lambda: log.append(("commit", threading.get_ident()))])
        assert log[:2] == [("commit", MAIN)] + [("deferred", 0)]
        assert [e for e in log if e[0] == "deferred"] == [("deferred", i) for i in range(8)]
        schd.run_until(10)
        assert [e for e in log if e[0] == "event"] == [("event", i) for i in range(8)]

    def test_error_in_a_thread_names_the_agent(self):
        sim = FakeSimulation()
        sim.price = 1

        class Failing(Pricer):
            def step(self):
                raise ZeroDivisionError("division")

        agents = [_agent(Pricer, sim, n) for n in range(3)] + [_agent(Failing, sim, 3)]
        with pytest.raises(ZeroDivisionError) as info:
            sim.schedule.execute("scn", "step", 1, 2, 0)
        assert any("A_3" in note and "parallel batch" in note
                   for note in info.value.__notes__)
        assert sim.schedule._item_buffers == [[]]

    def test_first_error_in_the_batch_order(self):
        sim = FakeSimulation(max_workers=2)
        schd = sim.schedule
        schd._start_executor()
        try:
            def fail(index):
                time.sleep(0.002 * (4 - index))
                raise ValueError(index)
            with pytest.raises(ValueError) as info:
                schd._two_phase(range(4), fail, [], None,
                                labels=["a", "b", "c", "d"])
            assert info.value.args == (0,)
        finally:
            schd._executor.shutdown()
            schd._executor = None

    def test_agents_that_override_dev_step_run_in_the_main_thread(self):
        sim = FakeSimulation()
        sim.price = 1
        threads = []

        class Custom(DiscreteEventAgent):
            def dev_step(self, this_step):
                threads.append(threading.get_ident())
                super().dev_step(this_step)

        [_agent(Pricer, sim, n) for n in range(4)]
        _agent(Custom, sim, 9)
        sim.schedule.execute("scn", "step", 1, 2, 0)
        assert threads == [MAIN, MAIN]

    def test_parallel_events_batch_in_threads(self):
        sim = FakeSimulation(ticks=False, sampling=False)
        schd, threads = sim.schedule, []
        for _ in range(8):
            schd.schedule_at(1, lambda: (time.sleep(0.001),
                                         threads.append(threading.get_ident())),
                             parallel=True)
        schd.execute("scn", "time", 1, 5, 0)
        assert len(threads) == 8 and MAIN not in threads

    def test_cancel_in_a_decision(self):
        sim = FakeSimulation(ticks=False, sampling=False)
        schd = sim.schedule
        agent = _agent(EventAgent, sim, 0)
        later = agent.schedule_at(4, "step")
        seen = []

        def decide():
            seen.append((agent.cancel_events(), later.cancelled,
                         later.event_id in schd.events))

        schd.run_batch([decide, lambda: None])
        assert seen == [(1, True, True)]
        assert schd.events == {}

    def test_current_event_per_thread(self):
        sim = FakeSimulation(ticks=False, sampling=False)
        schd, seen = sim.schedule, []
        events = [schd.schedule_at(1, lambda: (time.sleep(0.001),
                                               seen.append(schd.current_event)),
                                   parallel=True) for _ in range(6)]
        schd.execute("scn", "time", 1, 5, 0)
        assert sorted(e.event_id for e in seen) == sorted(e.event_id for e in events)
        assert schd.current_event is None

    def test_event_ids_unique_across_threads(self):
        ids = []

        def make():
            ids.extend(Event(0, print).event_id for _ in range(2000))

        threads = [threading.Thread(target=make) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(ids) == len(set(ids)) == 16000


# ===========================================================================
# check_parallel
# ===========================================================================

class SpaceWriter(DiscreteEventAgent):
    """ Breaks the contract: writes an attribute of a space """
    def step(self):
        market = self.simulation.spaces["Market"]
        self.ticket = market.total
        market.total += 1


class Hirer(DiscreteEventAgent):
    """ Breaks the contract: writes the state of another agent """
    def step(self):
        worker = self.simulation.agents[self.worker_name]
        worker.employed = True


class Orderer(DiscreteEventAgent):
    """ Breaks the contract: changes a container of a space in place """
    def step(self):
        self.simulation.spaces["Market"].orders.append(self.name)


class Market(object):
    """ A space (a plain class, so its __setattr__ can be tracked) """
    def __init__(self):
        self.name, self.total, self.orders = "Market", 0, []

    def dev_update(self, step):
        pass

    def inform_observers(self):
        pass


class TestCheckParallel:
    def _run(self, cls, execution="threads", n=5, **params):
        sim = FakeSimulation(execution=execution, check_parallel=True, **params)
        sim.counter, sim.price = 0, 2.0
        sim.spaces = {"Market": Market()}
        agents = [_agent(cls, sim, n) for n in range(n)]
        return sim, agents

    @pytest.mark.parametrize("mode", ["writes", "replay"])
    def test_contract_followed_no_warning(self, mode):
        sim, agents = self._run(Pricer, check_mode=mode)
        with warnings.catch_warnings():
            warnings.simplefilter("error", ParallelOrderWarning)
            sim.schedule.execute("scn", "step", 1, 3, 0)
        assert sim.schedule.order_dependent == []

    @pytest.mark.parametrize("mode", ["writes", "replay"])
    def test_check_does_not_change_the_results(self, mode):
        sim, agents = self._run(Pricer, check_mode=mode)
        sim.schedule.execute("scn", "step", 1, 3, 0)
        plain = FakeSimulation(execution="threads")
        plain.price = 2.0
        others = [_agent(Pricer, plain, n) for n in range(5)]
        plain.schedule.execute("scn", "step", 1, 3, 0)
        assert [a.bid for a in agents] == [a.bid for a in others]

    @pytest.mark.parametrize("execution", ["two_phase", "threads"])
    def test_write_to_a_space_is_detected_with_its_author(self, execution):
        sim, agents = self._run(SpaceWriter, execution=execution)
        with pytest.warns(ParallelOrderWarning, match="A_0 wrote Market.total") as record:
            sim.schedule.execute("scn", "step", 1, 2, 0)
        assert len(record) == 2
        time_, step, found = sim.schedule.order_dependent[0]
        assert (time_, step) == (0, 0)
        assert {f"A_{n} wrote Market.total" for n in range(5)} <= set(found)
        # the check does not change the run
        assert sorted(a.ticket for a in agents) == [5, 6, 7, 8, 9]

    def test_write_to_another_agent_is_detected(self):
        sim, agents = self._run(Hirer, execution="two_phase", n=2)
        agents[0].worker_name, agents[1].worker_name = "A_1", "A_0"
        with pytest.warns(ParallelOrderWarning):
            sim.schedule.execute("scn", "step", 1, 1, 0)
        assert set(sim.schedule.order_dependent[0][2]) == {"A_0 wrote A_1.employed",
                                                            "A_1 wrote A_0.employed"}

    def test_in_place_change_of_a_space_is_detected(self):
        sim, _ = self._run(Orderer, execution="two_phase")
        with pytest.warns(ParallelOrderWarning, match="Market.orders changed in place"):
            sim.schedule.execute("scn", "step", 1, 1, 0)

    def test_drawing_from_the_shared_generator_is_detected(self):
        class SharedDraw(DiscreteEventAgent):
            def step(self):
                self.draw = self.simulation.random.random()

        sim, _ = self._run(SharedDraw, execution="two_phase")
        with pytest.warns(ParallelOrderWarning, match="Simulation.random"):
            sim.schedule.execute("scn", "step", 1, 1, 0)

    def test_write_to_the_simulation_is_detected(self):
        sim, agents = self._run(Grabber, execution="two_phase")
        with pytest.warns(ParallelOrderWarning, match="counter"):
            sim.schedule.execute("scn", "step", 1, 1, 0)

    def test_classes_are_restored(self):
        sim, _ = self._run(SpaceWriter, execution="two_phase")
        with pytest.warns(ParallelOrderWarning):
            sim.schedule.execute("scn", "step", 1, 1, 0)
        for cls in (SpaceWriter, Market, FakeSimulation):
            assert "__setattr__" not in cls.__dict__

    def test_classes_are_restored_after_an_error(self):
        class Failing(DiscreteEventAgent):
            def step(self):
                raise RuntimeError("boom")

        sim, _ = self._run(Failing, execution="threads")
        with pytest.raises(RuntimeError):
            sim.schedule.execute("scn", "step", 1, 1, 0)
        assert "__setattr__" not in Failing.__dict__
        assert "__setattr__" not in Market.__dict__

    def test_check_only_the_first_batches_of_each_run(self):
        sim, _ = self._run(SpaceWriter, execution="two_phase")
        sim.schedule = EventSchedule("E", sim, execution="two_phase", check_parallel=2)
        with pytest.warns(ParallelOrderWarning):
            sim.schedule.execute("scn", "step", 1, 5, 0)
            sim.schedule.execute("scn", "step", 1, 5, 1)
        assert [step for _, step, _ in sim.schedule.order_dependent] == [0, 1, 0, 1]

    @pytest.mark.parametrize("name, value", [("check_parallel", 0), ("check_parallel", -2),
                                             ("check_parallel", 1.5),
                                             ("check_mode", "deep")])
    def test_invalid(self, name, value):
        with pytest.raises(ValueError, match=name):
            EventSchedule("E", None, **{name: value})

    def test_events_batch(self):
        sim = FakeSimulation(ticks=False, sampling=False, check_parallel=True)
        shared = SimpleNamespace(name="Shared", value=0)
        sim.spaces = {"Shared": shared}

        def take(agent):
            agent.got = shared.value
            shared.value += 1

        agents = [_agent(EventAgent, sim, n) for n in range(3)]
        for agent in agents:
            agent.schedule_at(1, take, parallel=True)
        with pytest.warns(ParallelOrderWarning, match="Shared.value was set"):
            sim.schedule.execute("scn", "time", 1, 5, 0)

    # ---------------------------------------------------------- replay

    def test_replay_detects_order_dependence(self):
        sim, agents = self._run(SpaceWriter, execution="two_phase", check_mode="replay")
        with pytest.warns(ParallelOrderWarning) as record:
            sim.schedule.execute("scn", "step", 1, 2, 0)
        assert len(record) == 2
        # the final total is the same in both orders; the tickets are not
        # (but for the agent in the middle of the batch)
        assert set(sim.schedule.order_dependent[0][2]) == {"A_0", "A_1", "A_3", "A_4"}
        assert [a.ticket for a in agents] == [5, 6, 7, 8, 9]

    def test_replay_keeps_shared_objects_shared(self):
        class Partner(DiscreteEventAgent):
            def step(self):
                self.seen = self.contract["value"]

        sim, agents = self._run(Partner, execution="two_phase", n=2, check_mode="replay")
        contract = {"value": 1, "parties": agents}
        for agent in agents:
            agent.contract = contract
        sim.schedule.execute("scn", "step", 1, 2, 0)
        assert agents[0].contract is agents[1].contract
        assert agents[0].contract["parties"][1] is agents[1]

    def test_replay_with_cyclic_state_is_fast(self):
        class Linked(DiscreteEventAgent):
            def step(self):
                self.n = len(self.links)

        sim, agents = self._run(Linked, execution="two_phase", n=30, check_mode="replay")
        nodes = [SimpleNamespace(value=i) for i in range(200)]
        for node in nodes:
            node.others = nodes          # a dense cyclic graph
        for agent in agents:
            agent.links = nodes
        start = time.perf_counter()
        sim.schedule.execute("scn", "step", 1, 2, 0)
        assert time.perf_counter() - start < 5


class TestSameState:
    def test_values(self):
        assert _same_state({"a": [1, 2.0, np.array([1, np.nan])]},
                           {"a": [1, 2.0, np.array([1, np.nan])]})
        assert not _same_state({"a": [1]}, {"a": [2]})
        assert not _same_state({"a": 1}, {"b": 1})
        assert _same_state(float("nan"), float("nan"))
        assert not _same_state(1, 1.0)

    def test_cycles(self):
        first, second = SimpleNamespace(v=1), SimpleNamespace(v=1)
        first.me, second.me = first, second
        assert _same_state(first, second)
        second.v = 2
        assert not _same_state(first, second)

    def test_objects_and_generators(self):
        first, second = SimpleNamespace(x=[1]), SimpleNamespace(x=[1])
        assert _same_state(first, second)
        second.x.append(2)
        assert not _same_state(first, second)
        assert _same_state(np.random.default_rng(1), np.random.default_rng(1))
        assert not _same_state(np.random.default_rng(1), np.random.default_rng(2))


# ===========================================================================
# a whole simulation in threads
# ===========================================================================

MARKET_AGENTS_PY = '''
import time

from EcoSimpy import DiscreteEventAgent


class Buyer(DiscreteEventAgent):
    """ Reads the price of the market (of the previous step), draws from its
    own generator and writes only its own demand """
    def step(self):
        price = self.spaces["Market"].price
        self.demand = max(0.0, self.budget / price + float(self.rng.normal(0, 0.5)))
        time.sleep(0.0002)
'''

MARKET_SPACES_PY = '''
from EcoSimpy import Space


class Market(Space):
    """ Aggregates the demands (spaces tick, after the agents) """
    def update(self):
        demand = sum(agent.demand for agent in self.agents.values())
        self.price = max(0.1, self.price * (1 + 0.01 * (demand - self.supply)))
'''


def _market(sim_app, execution, name, seed=21):
    model = {"simulation_name": "Mkt", "model_name": "Mkt",
             "simulation_parameters": {},
             "schedule": {"S": {"schedule_type": "EventSchedule",
                                "execution": execution, "max_workers": 4,
                                "min_parallel_batch": 8}},
             "spaces": {"Market": {"space_type": "Market", "has_observer": True}},
             "agents": {"Buyer": {"agent_type": "Buyer",
                                  "agent_spaces": {"Market": True},
                                  "no_of_agents": 40, "has_observer": True}}}
    var = lambda v, obs=True: {"var_type": "deterministic", "var_value": v,
                               "observed": obs}
    scenarios = {"scenarios": {"S1": {
        "scenario_type": "Scenario",
        "scenario_parameters": {"no_of_runs": 2, "no_of_steps": 8,
                                "step_unit": "step", "step_interval": 1},
        "scenario_variables": {},
        "spaces_init": {"Market": {"price": var(1.0), "supply": var(300.0, False)}},
        "agents_init": {"Buyer": {"budget": {"var_type": "stochastic",
                                             "var_dist": {"distribution": "uniform",
                                                          "parameters": {"low": 5,
                                                                         "high": 10}},
                                             "observed": True},
                                  "demand": var(0.0)}}}}}
    import sys
    for module in ("agents", "spaces"):
        sys.modules.pop(module, None)
    app = sim_app(model, scenarios, name=name, agents_py=MARKET_AGENTS_PY,
                  spaces_py=MARKET_SPACES_PY)
    sim = Simulation(app, seed=seed)
    sim.execute_simulation()
    return {n: pd.read_parquet(o.filename).drop(columns=["time"])
            for n, o in sim.observers.items()}


class TestWholeSimulation:
    def test_threads_equal_two_phase_and_serial(self, sim_app):
        serial = _market(sim_app, "serial", "serial")
        two_phase = _market(sim_app, "two_phase", "two_phase")
        for attempt in range(3):
            threads = _market(sim_app, "threads", f"threads{attempt}")
            for name in serial:
                pd.testing.assert_frame_equal(threads[name], two_phase[name])
                pd.testing.assert_frame_equal(threads[name], serial[name])
        assert serial["Market_obs1"]["price"].nunique() > 5
