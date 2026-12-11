# -*- coding: utf-8 -*-
"""
Tests for the two-phase execution of EventSchedule (phase 3 of
docs/design/simulacao_orientada_a_eventos.md), still serial

- run_batch: decision phase (scheduling buffered, structural changes
  deferred), barrier, buffered events, commits, deferred changes
- agents tick in two phases (DiscreteEventAgent._dev_decide/_dev_commit,
  EventAgent.decide/commit, agents that override dev_step)
- batches of parallel events
- order independence of a model that follows the contract
- agent.rng
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
import pytest

from EcoSimpy import (Simulation, DiscreteEventAgent, EventAgent, Space,
                      ScheduleCreator)
from EcoSimpy.event import Event
from EcoSimpy.schedule import EventSchedule, deferred


# ---------------------------------------------------------------------------
# a small fake simulation, with the order of the agents in the tick given
# ---------------------------------------------------------------------------

class FakeSimulation(object):
    def __init__(self, execution="two_phase", **params):
        self.agents = {}
        self.spaces = {}
        self.observers_by_role = {}
        self.order = None
        self.schedule = EventSchedule("E", self, execution=execution, **params)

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
        return iter([self.agents[name] for name in names if name in self.agents])

    def mixed_spaces(self):
        return iter(list(self.spaces.values()))


def _agent(cls, sim, number, prefix="A", spaces=()):
    return cls(sim, None, number, {"agent_type": cls.__name__, "agent_prefix": prefix,
                                   "agent_spaces": list(spaces)})


def _observe_into(sim, log, agent_type, attribute):
    observer = MagicMock()
    observer.observe.side_effect = lambda step, agent: log.append(
        (step, agent.name, getattr(agent, attribute)))
    sim.observers_by_role[agent_type] = {"default": {"o": observer}}


# ===========================================================================
# run_batch
# ===========================================================================

class TestRunBatch:
    def test_phases_in_order(self):
        sim = FakeSimulation()
        schd, log = sim.schedule, []

        def decide(name):
            log.append(("decide", name, schd.deciding))
            schd.schedule_at(5, print, tag=name)
            schd.defer(log.append, ("deferred", name))
            # buffered: not pending until the barrier
            log.append(("pending", name, len(schd.pending())))

        def commit(name):
            log.append(("commit", name, schd.deciding,
                        [e.tag for e in schd.pending()]))

        schd.run_batch([lambda: decide("a"), lambda: decide("b")],
                       [lambda: commit("a"), lambda: commit("b")])
        assert log == [("decide", "a", True), ("pending", "a", 0),
                       ("decide", "b", True), ("pending", "b", 0),
                       ("commit", "a", False, ["a", "b"]),
                       ("commit", "b", False, ["a", "b"]),
                       ("deferred", "a"), ("deferred", "b")]
        assert not schd.deciding

    def test_past_event_fails_in_decision_phase(self):
        schd = FakeSimulation().schedule
        schd.now = 3
        with pytest.raises(ValueError, match="past"):
            schd.run_batch([lambda: schd.schedule_at(1, print)])
        assert not schd.deciding and schd.pending() == []

    def test_error_in_decision_discards_the_batch(self):
        schd, done = FakeSimulation().schedule, []

        def fail():
            schd.schedule_at(1, done.append, "event")
            schd.defer(done.append, "deferred")
            raise RuntimeError("boom")

        with pytest.raises(RuntimeError, match="boom"):
            schd.run_batch([fail], [lambda: done.append("commit")])
        assert not schd.deciding
        assert schd.pending() == [] and schd._item_deferred == [[]]
        assert done == []

    def test_deferred_change_may_defer_nothing_more(self):
        schd, log = FakeSimulation().schedule, []
        # a deferred action runs outside the decision phase: it acts at once
        schd.run_batch([lambda: schd.defer(
            lambda: log.append(deferred(SimpleNamespace(schedule=schd), print)))])
        assert log == [False]

    def test_outside_a_batch_nothing_is_deferred(self):
        schd = FakeSimulation().schedule
        assert deferred(SimpleNamespace(schedule=schd), print) is False
        an_event = schd.schedule_at(1, print)
        assert schd.pending() == [an_event]

    def test_deferred_without_schedule(self):
        assert deferred(SimpleNamespace(), print) is False
        assert deferred(MagicMock(), print) is False


class TestExecutionParam:
    def test_default_is_serial(self):
        assert EventSchedule("E", None).execution == "serial"

    def test_from_model_json(self):
        schd = ScheduleCreator(None, {"S": {"schedule_type": "EventSchedule",
                                            "execution": "two_phase"}}).provided_schedule
        assert schd.execution == "two_phase"

    def test_invalid(self):
        with pytest.raises(ValueError, match="execution"):
            EventSchedule("E", None, execution="threads!")


# ===========================================================================
# agents tick in two phases
# ===========================================================================

class Reader(DiscreteEventAgent):
    """ Follows the contract: reads the shared state, writes its own """
    def step(self):
        self.seen = self.simulation.shared["value"] * 10 + self.number

    @property
    def number(self):
        return int(self.name.split("_")[1])


class Writer(DiscreteEventAgent):
    """ Breaks the contract: writes the shared state in its step """
    def step(self):
        self.seen = self.simulation.shared["value"]
        self.simulation.shared["value"] += 1


class TestAgentsTick:
    def _run(self, cls, order, steps=2, execution="two_phase"):
        sim = FakeSimulation(execution=execution)
        sim.shared = {"value": 1}
        agents = [_agent(cls, sim, n) for n in range(4)]
        sim.order = [agents[i].name for i in order]
        log = []
        _observe_into(sim, log, cls.__name__, "seen")
        sim.schedule.execute("scn", "step", 1, steps, 0)
        return sorted(log)

    def test_decide_all_then_commit_all(self):
        sim = FakeSimulation()
        sim.shared = {"value": 1}
        events = []
        agents = [_agent(Reader, sim, n) for n in range(2)]
        observer = MagicMock()
        observer.observe.side_effect = lambda step, agent: events.append(
            ("observe", agent.name, sim.schedule.deciding))
        sim.observers_by_role["Reader"] = {"default": {"o": observer}}
        for agent in agents:
            agent.step = (lambda a: lambda: events.append(
                ("step", a.name, sim.schedule.deciding)))(agent)
        sim.schedule.execute("scn", "step", 1, 1, 0)
        assert events == [("step", "A_0", True), ("step", "A_1", True),
                          ("observe", "A_0", False), ("observe", "A_1", False)]

    @pytest.mark.parametrize("order", [[0, 1, 2, 3], [3, 2, 1, 0], [2, 0, 3, 1]])
    def test_contract_gives_the_same_result_in_any_order(self, order):
        assert self._run(Reader, order) == self._run(Reader, [0, 1, 2, 3])

    def test_breaking_the_contract_depends_on_the_order(self):
        assert self._run(Writer, [0, 1, 2, 3]) != self._run(Writer, [3, 2, 1, 0])

    def test_two_phase_equals_serial_for_the_same_order(self):
        for cls in (Reader, Writer):
            assert (self._run(cls, [2, 0, 3, 1]) ==
                    self._run(cls, [2, 0, 3, 1], execution="serial"))

    def test_agent_that_overrides_dev_step_runs_it_in_the_decision_phase(self):
        sim = FakeSimulation()
        seen = []

        class Custom(DiscreteEventAgent):
            def dev_step(self, this_step):
                seen.append((this_step, sim.schedule.deciding))
                super().dev_step(this_step)

        agent = _agent(Custom, sim, 0)
        assert agent._splits_dev_step() is False
        assert _agent(Reader, sim, 1)._splits_dev_step() is True
        sim.agents = {agent.name: agent}
        sim.schedule.execute("scn", "step", 1, 2, 0)
        assert seen == [(0, True), (1, True)]

    def test_agent_killed_in_its_step_is_still_observed(self):
        # as in the serial dev_step: the agent acted, so it is observed
        for execution in ("serial", "two_phase"):
            sim = FakeSimulation(execution=execution)

            class Mortal(DiscreteEventAgent):
                def step(self):
                    self.seen = "last"
                    self.set_dead()

            log = []
            _observe_into(sim, log, "Mortal", "seen")
            agent = _agent(Mortal, sim, 0)
            sim.schedule.execute("scn", "step", 1, 3, 0)
            assert log == [(0, agent.name, "last")], execution
            assert sim.agents == {} and agent.alive is False

    def test_mixed_agents_called_once_per_tick(self):
        sim = FakeSimulation()
        sim.mixed_agents = MagicMock(side_effect=lambda: iter(list(sim.agents.values())))
        _agent(Reader, sim, 0)
        sim.shared = {"value": 0}
        sim.schedule.execute("scn", "step", 1, 3, 0)
        assert sim.mixed_agents.call_count == 3


class Trader(EventAgent):
    def decide(self, now):
        self.order = self.simulation.shared["price"] * 2
        self.log.append(("decide", self.name, now, self.simulation.schedule.deciding))

    def commit(self, now):
        self.simulation.shared["volume"] += self.order
        self.log.append(("commit", self.name, now, self.simulation.schedule.deciding))


class TestEventAgentPhases:
    def test_decide_defaults_to_step(self):
        sim = FakeSimulation()
        agent = _agent(EventAgent, sim, 0)
        agent.step = MagicMock()
        agent.dev_step(0)
        agent.step.assert_called_once_with()

    @pytest.mark.parametrize("execution", ["serial", "two_phase"])
    def test_decide_and_commit_in_the_tick(self, execution):
        sim = FakeSimulation(execution=execution)
        sim.shared = {"price": 3, "volume": 0}
        log = []
        traders = [_agent(Trader, sim, n) for n in range(2)]
        for trader in traders:
            trader.log = log
        sim.schedule.execute("scn", "step", 1, 1, 0)
        assert sim.shared["volume"] == 12
        if execution == "two_phase":
            assert log == [("decide", "A_0", 0, True), ("decide", "A_1", 0, True),
                           ("commit", "A_0", 0, False), ("commit", "A_1", 0, False)]
        else:
            assert log == [("decide", "A_0", 0, False), ("commit", "A_0", 0, False),
                           ("decide", "A_1", 0, False), ("commit", "A_1", 0, False)]


# ===========================================================================
# batches of parallel events
# ===========================================================================

class TestParallelEventsBatch:
    def _schedule(self, execution="two_phase"):
        sim = FakeSimulation(execution=execution, ticks=False, sampling=False)
        return sim, sim.schedule

    def test_parallel_events_at_same_time_and_priority_are_a_batch(self):
        sim, schd = self._schedule()
        log = []
        for name in "abc":
            schd.schedule_at(1, lambda n=name: log.append((n, schd.deciding)),
                             parallel=True)
        schd.schedule_at(1, lambda: log.append(("other priority", schd.deciding)),
                         priority=1, parallel=True)
        schd.schedule_at(1, lambda: log.append(("not parallel", schd.deciding)),
                         priority=2)
        schd.execute("scn", "time", 1, 5, 0)
        assert log == [("a", True), ("b", True), ("c", True),
                       ("other priority", True), ("not parallel", False)]

    def test_serial_execution_ignores_parallel(self):
        sim, schd = self._schedule(execution="serial")
        log = []
        schd.schedule_at(1, lambda: log.append(schd.deciding), parallel=True)
        schd.execute("scn", "time", 1, 5, 0)
        assert log == [False]

    def test_commit_of_each_agent_once(self):
        sim, schd = self._schedule()
        sim.shared = {"price": 1, "volume": 0}
        log = []
        traders = [_agent(Trader, sim, n) for n in range(2)]
        for trader in traders:
            trader.log = log
        for trader in traders + traders:
            trader.schedule_at(2, "decide", 2, parallel=True)
        schd.execute("scn", "time", 1, 5, 0)
        assert [entry[:2] for entry in log] == [
            ("decide", "A_0"), ("decide", "A_1"), ("decide", "A_0"), ("decide", "A_1"),
            ("commit", "A_0"), ("commit", "A_1")]

    def test_events_scheduled_in_a_batch_keep_the_batch_order(self):
        sim, schd = self._schedule()
        log = []
        for name in "abc":
            schd.schedule_at(1, lambda n=name: schd.schedule_at(
                3, log.append, n), parallel=True)
        schd.execute("scn", "time", 1, 5, 0)
        assert log == ["a", "b", "c"]

    def test_cancelled_and_dead_are_not_in_the_batch(self):
        sim, schd = self._schedule()
        log = []
        dead = SimpleNamespace(alive=False)
        schd.schedule_at(1, lambda: log.append("a"), parallel=True)
        schd.schedule_at(1, lambda: log.append("cancelled"), parallel=True).cancel()
        schd.schedule_at(1, lambda agent: log.append("dead"), agent=dead, parallel=True)
        schd.schedule_at(1, lambda: log.append("b"), parallel=True)
        schd.execute("scn", "time", 1, 5, 0)
        assert log == ["a", "b"]


# ===========================================================================
# deferred structural changes (real Simulation)
# ===========================================================================

@pytest.fixture
def two_phase_sim(sim_app):
    sim = Simulation(sim_app(), seed=1)
    sim.initialize_simulation()
    sim.schedule = EventSchedule("E", sim, execution="two_phase")
    return sim


class TestDeferredChanges:
    def test_exit_and_set_dead(self, two_phase_sim):
        sim = two_phase_sim
        firm0, firm1 = sim.agents["Firm_0"], sim.agents["Firm_1"]
        seen = []

        def decide():
            sim.exit_simulation("Firm_0")
            firm1.set_dead()
            seen.append(("Firm_0" in sim.agents, firm1.alive,
                         "Firm_1" in sim.agents_of_type("Firm")))

        sim.schedule.run_batch([decide])
        assert seen == [(True, True, True)]
        assert "Firm_0" not in sim.agents and "Firm_1" not in sim.agents
        assert firm1.alive is False and firm0.alive is True
        assert set(sim.agents_of_type("Firm")) == {"Firm_2"}

    def test_new_agent_enters_after_the_batch(self, two_phase_sim):
        sim = two_phase_sim
        market = sim.spaces["Market"]
        firm_class = type(sim.agents["Firm_0"])
        created = []

        def decide():
            new = firm_class(sim, sim.active_scenario, 99,
                             {"agent_type": "Firm", "agent_spaces": ["Market"]})
            created.append((new, "Firm_99" in sim.agents, "Firm_99" in market.agents))

        sim.schedule.run_batch([decide])
        (new, in_sim, in_market), = created
        assert (in_sim, in_market) == (False, False)
        assert sim.agents["Firm_99"] is new and market.agents["Firm_99"] is new
        assert sim.agents_of_role("Firm")["Firm_99"] is new

    def test_space_enter_and_exit(self, two_phase_sim):
        sim = two_phase_sim
        market = sim.spaces["Market"]
        outsider = SimpleNamespace(name="X")
        seen = []

        def decide():
            market.exit("Firm_0")
            market.enter("X", outsider)
            seen.append(("Firm_0" in market.agents, "X" in market.agents))

        sim.schedule.run_batch([decide])
        assert seen == [(True, False)]
        assert "Firm_0" not in market.agents and market.agents["X"] is outsider

    def test_changes_in_the_order_they_were_made(self, two_phase_sim):
        sim = two_phase_sim
        market = sim.spaces["Market"]
        firm = sim.agents["Firm_0"]
        sim.schedule.run_batch([lambda: market.exit("Firm_0"),
                                lambda: market.enter("Firm_0", firm)])
        assert market.agents["Firm_0"] is firm

    def test_event_agent_dies_with_its_batch_events(self):
        sim = FakeSimulation()
        schd = sim.schedule
        agent = _agent(EventAgent, sim, 0)
        done = []
        agent.schedule_at(4, lambda a: done.append("old"))

        def decide():
            agent.schedule_at(3, lambda a: done.append("new"))
            agent.set_dead()

        schd.run_batch([decide])
        assert agent.alive is False and sim.agents == {}
        assert schd.pending() == []

    def test_immediate_outside_the_decision_phase(self, two_phase_sim):
        sim = two_phase_sim
        sim.exit_simulation("Firm_2")
        assert "Firm_2" not in sim.agents


# ===========================================================================
# agent.rng
# ===========================================================================

class TestAgentRng:
    def test_reproducible_and_independent_of_order(self, sim_app):
        sim = Simulation(sim_app(), seed=5)
        sim.initialize_simulation()
        firms = list(sim.agents_of_type("Firm").values())
        forward = {f.name: f.rng.random(3).tolist() for f in firms}
        sim_again = Simulation(sim_app(name="again"), seed=5)
        sim_again.initialize_simulation()
        backward = {f.name: f.rng.random(3).tolist()
                    for f in reversed(list(sim_again.agents_of_type("Firm").values()))}
        assert forward == backward
        assert len({tuple(v) for v in forward.values()}) == len(firms)

    def test_same_stream_for_the_same_name(self, sim_app):
        sim = Simulation(sim_app(), seed=5)
        first = sim.agent_rng("Firm_0", "S1", 0).random()
        assert sim.agent_rng("Firm_0", "S1", 0).random() == first
        assert sim.agent_rng("Firm_1", "S1", 0).random() != first
        assert sim.agent_rng("Firm_0", "S1", 1).random() != first
        assert sim.agent_rng("Firm_0", "S2", 0).random() != first
        # the parts of the key do not run into each other
        assert sim.agent_rng("ab", "c").random() != sim.agent_rng("a", "bc").random()

    def test_other_seed_other_stream(self, sim_app):
        first = Simulation(sim_app(), seed=5).agent_rng("Firm_0").random()
        assert Simulation(sim_app(name="b"), seed=6).agent_rng("Firm_0").random() != first

    def test_unseeded_simulations_differ(self, sim_app):
        first = Simulation(sim_app()).agent_rng("Firm_0").random()
        assert Simulation(sim_app(name="b")).agent_rng("Firm_0").random() != first

    def test_new_stream_each_run_and_kept_within_a_run(self):
        sim = FakeSimulation()
        sim.agent_rng = MagicMock(side_effect=lambda *key: object())
        agent = _agent(EventAgent, sim, 0)
        sim.schedule.scenario_name, sim.schedule.run_nr = "S1", 0
        first = agent.rng
        assert agent.rng is first
        sim.schedule.run_nr = 1
        assert agent.rng is not first
        assert [c.args for c in sim.agent_rng.call_args_list] == [
            ("A_0", "S1", "0"), ("A_0", "S1", "1")]


# ===========================================================================
# the golden simulation in two phases
# ===========================================================================

def _without_sim_time(observations):
    return {name: df.drop(columns=["sim_time"]) for name, df in observations.items()}


class TestGoldenTwoPhase:
    def test_two_phase_reproduces_mixed_schedule(self, golden_observations,
                                                 run_observations):
        two_phase = run_observations(
            schedule={"Schd": {"schedule_type": "EventSchedule",
                               "execution": "two_phase"}}, name="two_phase")
        two_phase = _without_sim_time(two_phase)
        for name in golden_observations:
            pd.testing.assert_frame_equal(golden_observations[name], two_phase[name],
                                          obj=name)
