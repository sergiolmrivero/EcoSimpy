# -*- coding: utf-8 -*-
"""
Tests for the event-driven execution (phases 0 and 1 of
docs/design/simulacao_orientada_a_eventos.md)

Phase 0: configurable seed, schedule parameters from model.json,
         golden simulation (reproducibility)
Phase 1: EventSchedule (queue, order, cancellation, horizon, runs, ticks)
         and its equivalence with MixedSchedule
"""

import random
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from EcoSimpy import Simulation
from EcoSimpy.event import Event
from EcoSimpy.schedule import (Schedule, EventSchedule, MixedSchedule,
                               ScheduleCreator)


def _model(n_agents=2, n_spaces=1, seed=1):
    model = MagicMock()
    model.random = random.Random(seed)
    model.agents = {f"a{i}": MagicMock() for i in range(n_agents)}
    model.spaces = {f"s{i}": MagicMock() for i in range(n_spaces)}
    model.mixed_agents.side_effect = lambda: iter(list(model.agents.values()))
    model.mixed_spaces.side_effect = lambda: iter(list(model.spaces.values()))
    return model


def _steps(mock_method):
    return [c.args[0] for c in mock_method.call_args_list]


def _no_ticks(**params):
    """ An EventSchedule without ticks (only the events scheduled) """
    return EventSchedule("E", SimpleNamespace(random=random.Random(1)),
                         ticks=False, **params)


def _assert_same_observations(first, second):
    assert first.keys() == second.keys()
    for name in first:
        pd.testing.assert_frame_equal(first[name], second[name], obj=name)


def _without_sim_time(observations):
    """ The observations of an EventSchedule simulation without sim_time
    (that column is the only difference to the ones of MixedSchedule) """
    for name, df in observations.items():
        assert df["sim_time"].dtype == "float64"
        # with step_unit 'step', the time of an observation is its step
        assert (df["sim_time"] == df["step"]).all(), name
    return {name: df.drop(columns=["sim_time"]) for name, df in observations.items()}


# ===========================================================================
# Phase 0 - seed
# ===========================================================================

class TestSeed:
    def test_seed_argument(self, sim_app):
        sim = Simulation(sim_app(), seed=42)
        assert (sim.seed, sim.seeded) == (42, True)
        assert sim.random.random() == random.Random(42).random()

    def test_seed_seeds_global_generators(self, sim_app):
        Simulation(sim_app(), seed=42)
        first = (random.random(), np.random.random())
        random.seed(42)
        np.random.seed(42)
        assert first == (random.random(), np.random.random())

    def test_seed_from_model_json(self, sim_app, defs):
        model = defs.new_model()
        model["simulation_parameters"] = {"seed": 7}
        assert Simulation(sim_app(model)).seed == 7

    def test_seed_from_old_model_format(self, sim_app, defs):
        model = defs.old_model()
        model["simulation_parameters"] = [{"parameter_name": "seed",
                                           "parameter_value": 7}]
        assert Simulation(sim_app(model)).seed == 7

    def test_argument_has_precedence(self, sim_app, defs):
        model = defs.new_model()
        model["simulation_parameters"] = {"seed": 7}
        assert Simulation(sim_app(model), seed=8).seed == 8

    def test_default_is_time_and_globals_untouched(self, sim_app):
        np.random.seed(3)
        expected = np.random.random()
        np.random.seed(3)
        sim = Simulation(sim_app())
        assert sim.seeded is False and isinstance(sim.seed, float)
        assert np.random.random() == expected

    @pytest.mark.parametrize("seed", [1.5, "1", True])
    def test_invalid_seed(self, sim_app, seed):
        with pytest.raises(TypeError, match="seed"):
            Simulation(sim_app(), seed=seed)


class TestGolden:
    def test_same_seed_same_observations(self, golden_observations, run_observations):
        _assert_same_observations(golden_observations,
                                  run_observations(name="again"))

    def test_other_seed_other_observations(self, golden_observations, run_observations):
        other = run_observations(seed=1, name="other")
        assert not golden_observations["Firm_obs1"].equals(other["Firm_obs1"])

    def test_golden_has_all_observers(self, golden_observations):
        assert set(golden_observations) == {"Firm_obs1", "Household_obs1",
                                            "Market_obs1", "Bank_obs1"}
        firms = golden_observations["Firm_obs1"]
        # 5 firms x 6 steps x 2 runs; the tickets depend on the order
        assert len(firms) == 5 * 6 * 2
        assert firms["ticket"].nunique() > 5


# ===========================================================================
# Phase 0 - schedule parameters
# ===========================================================================

class TestScheduleParams:
    def test_schedule_keeps_params(self):
        assert Schedule("S", None, a=1).params == {"a": 1}

    def test_creator_passes_params(self):
        creator = ScheduleCreator(None, {"S": {"schedule_type": "EventSchedule",
                                               "ticks": False,
                                               "tie_break": "random",
                                               "max_workers": 4}})
        schd = creator.provided_schedule
        assert (schd.ticks, schd.tie_break) == (False, "random")
        assert schd.params["max_workers"] == 4
        assert creator.schedule_params == {"ticks": False, "tie_break": "random",
                                           "max_workers": 4}

    def test_creator_old_format_params(self):
        schd = ScheduleCreator(None, [{"schedule_type": "EventSchedule",
                                       "schedule_name": "S",
                                       "ticks": False}]).provided_schedule
        assert schd.ticks is False and schd.name == "S"

    def test_mixed_schedule_ignores_params(self):
        schd = ScheduleCreator(None, {"S": {"schedule_type": "MixedSchedule",
                                            "ticks": False}}).provided_schedule
        assert isinstance(schd, MixedSchedule)
        assert schd.params == {"ticks": False}

    def test_event_schedule_defaults(self):
        schd = EventSchedule("E", None)
        assert (schd.ticks, schd.tie_break, schd.now) == (True, "fifo", 0)

    def test_invalid_tie_break(self):
        with pytest.raises(ValueError, match="tie_break"):
            EventSchedule("E", None, tie_break="lifo")


# ===========================================================================
# Phase 1 - EventSchedule as a step schedule (the MixedSchedule contract)
# ===========================================================================

@pytest.mark.parametrize("cls", [MixedSchedule, EventSchedule])
class TestStepContract:
    def test_init(self, cls):
        schd = cls("P", None)
        assert schd.run_nr == " "
        assert schd.step == 0

    def test_execute_every_agent_and_space_each_step(self, cls):
        model = _model(n_agents=3, n_spaces=2)
        cls("P", model).execute("scn", "step", 1, 4, 0)
        for agent in model.agents.values():
            assert _steps(agent.dev_step) == [0, 1, 2, 3]
        for space in model.spaces.values():
            assert _steps(space.dev_update) == [0, 1, 2, 3]

    def test_step_interval(self, cls):
        model = _model(n_agents=1, n_spaces=0)
        cls("P", model).execute("scn", "step", 2, 5, 0)
        assert _steps(model.agents["a0"].dev_step) == [0, 2, 4]

    def test_agents_act_before_spaces(self, cls):
        order = []
        model = _model(n_agents=1, n_spaces=1)
        model.agents["a0"].dev_step.side_effect = lambda s: order.append("agent")
        model.spaces["s0"].dev_update.side_effect = lambda s: order.append("space")
        cls("P", model).execute("scn", "step", 1, 2, 0)
        assert order == ["agent", "space", "agent", "space"]

    def test_execute_sets_state(self, cls):
        schd = cls("P", _model())
        schd.execute("scn", "step", 1, 3, 5)
        assert schd.scenario_name == "scn"
        assert schd.run_nr == 5
        assert schd.step == 2
        assert schd.get_step() == 2
        assert schd.status == "Scenario: scn Run nr.: 5"

    def test_zero_steps(self, cls):
        model = _model()
        cls("P", model).execute("scn", "step", 1, 0, 0)
        model.agents["a0"].dev_step.assert_not_called()

    def test_invalid_step_unit(self, cls):
        with pytest.raises(Exception, match="is not valid as step unity"):
            cls("P", _model()).execute("scn", "day", 1, 3, 0)

    def test_uses_model_shuffled_generators(self, cls):
        model = _model()
        cls("P", model).execute("scn", "step", 1, 3, 0)
        assert model.mixed_agents.call_count == 3
        assert model.mixed_spaces.call_count == 3


class TestTicks:
    def test_agents_without_dev_step_are_skipped(self):
        model = _model(n_agents=0, n_spaces=0)
        model.agents = {"x": SimpleNamespace(), "y": MagicMock()}
        EventSchedule("E", model).execute("scn", "step", 1, 2, 0)
        assert _steps(model.agents["y"].dev_step) == [0, 1]

    def test_user_events_between_ticks(self):
        order = []
        model = _model(n_agents=1, n_spaces=1)
        model.agents["a0"].dev_step.side_effect = lambda s: order.append(("agent", s))
        model.spaces["s0"].dev_update.side_effect = lambda s: order.append(("space", s))
        schd = EventSchedule("E", model)
        schd.schedule_at(1, lambda: order.append(("before agents", 1)), priority=-1)
        schd.schedule_at(1, lambda: order.append(("between", 1)), priority=1)
        schd.schedule_at(1.5, lambda: order.append(("half", 1.5)))
        schd.execute("scn", "step", 1, 3, 0)
        assert order == [("agent", 0), ("space", 0),
                         ("before agents", 1), ("agent", 1), ("between", 1),
                         ("space", 1), ("half", 1.5), ("agent", 2), ("space", 2)]

    def test_no_ticks(self):
        model = _model()
        EventSchedule("E", model, ticks=False).execute("scn", "step", 1, 3, 0)
        model.agents["a0"].dev_step.assert_not_called()
        model.mixed_agents.assert_not_called()

    def test_without_model_does_nothing(self):
        assert EventSchedule("E", None).execute("scn", "step", 1, 3, 0) is None

    def test_time_step_unit(self):
        model = _model(n_agents=1, n_spaces=0)
        schd = EventSchedule("E", model)
        times = []
        schd.schedule_at(2.25, lambda: times.append(schd.now))
        schd.execute("scn", "time", 1, 3, 0)
        assert _steps(model.agents["a0"].dev_step) == [0, 1, 2]
        assert times == [2.25]


# ===========================================================================
# Phase 1 - queue
# ===========================================================================

class TestQueueOrder:
    def test_by_time(self):
        schd, done = _no_ticks(), []
        for time in (3, 1, 2):
            schd.schedule_at(time, done.append, time)
        schd.execute("scn", "step", 1, 10, 0)
        assert done == [1, 2, 3]

    def test_by_priority_at_same_time(self):
        schd, done = _no_ticks(), []
        for priority in (2, 0, 1):
            schd.schedule_at(1, done.append, priority, priority=priority)
        schd.execute("scn", "step", 1, 10, 0)
        assert done == [0, 1, 2]

    def test_fifo_at_same_time_and_priority(self):
        schd, done = _no_ticks(), []
        for label in "abcdef":
            schd.schedule_at(1, done.append, label)
        schd.execute("scn", "step", 1, 10, 0)
        assert done == list("abcdef")

    def test_random_tie_break_is_reproducible(self):
        def run(seed):
            schd = EventSchedule("E", SimpleNamespace(random=random.Random(seed)),
                                 ticks=False, tie_break="random")
            done = []
            for label in "abcdefghij":
                schd.schedule_at(1, done.append, label)
            schd.schedule_at(0, done.append, "first")
            schd.execute("scn", "step", 1, 10, 0)
            return done

        assert run(3) == run(3)
        assert run(3)[0] == "first"
        assert sorted(run(3)[1:]) == list("abcdefghij")
        assert any(run(seed)[1:] != list("abcdefghij") for seed in range(5))

    def test_pending_and_peek_time(self):
        schd = _no_ticks()
        late = schd.schedule_at(5, print)
        early = schd.schedule_at(2, print)
        assert schd.pending() == [early, late]
        assert schd.peek_time() == 2
        schd.cancel(early)
        assert schd.pending() == [late]
        assert schd.peek_time() == 5

    def test_peek_time_empty(self):
        assert _no_ticks().peek_time() is None

    def test_event_comparison_is_not_used(self):
        # equal events (same time and priority) are kept in scheduling order
        schd, done = _no_ticks(), []
        first = Event(1, lambda: done.append("first"), event_id=99)
        second = Event(1, lambda: done.append("second"), event_id=1)
        schd.schedule_event(first)
        schd.schedule_event(second)
        schd.execute("scn", "step", 1, 10, 0)
        assert done == ["first", "second"]


class TestScheduling:
    def test_schedule_at_creates_event(self):
        schd, agent = _no_ticks(), object()
        an_event = schd.schedule_at(3, print, 1, 2, priority=4, agent=agent, sep="-")
        assert (an_event.time, an_event.priority, an_event.agent) == (3, 4, agent)
        assert (an_event.args, an_event.kwargs) == ((1, 2), {"sep": "-"})
        assert schd.events == {an_event.event_id: an_event}

    def test_schedule_in_is_relative_to_now(self):
        schd, times = _no_ticks(), []

        def chain():
            times.append(schd.now)
            if len(times) < 3:
                schd.schedule_in(1.5, chain)

        schd.schedule_at(1, chain)
        schd.execute("scn", "step", 1, 10, 0)
        assert times == [1, 2.5, 4.0]

    def test_event_in_the_past(self):
        schd = _no_ticks()
        errors = []

        def at_two():
            try:
                schd.schedule_at(1, print)
            except ValueError as error:
                errors.append(str(error))

        schd.schedule_at(2, at_two)
        schd.execute("scn", "step", 1, 10, 0)
        assert errors and "past" in errors[0]

    def test_negative_delay(self):
        with pytest.raises(ValueError, match="delay"):
            _no_ticks().schedule_in(-1, print)

    def test_collect_event_is_schedule_event(self):
        schd, done = _no_ticks(), []
        schd.collect_event(Event(1, done.append, args=("x",)))
        schd.execute("scn", "step", 1, 10, 0)
        assert done == ["x"]

    def test_event_executes_with_bound_method(self):
        class Trader:
            alive = True

            def buy(self, qty):
                self.bought = qty

        trader = Trader()
        schd = _no_ticks()
        schd.schedule_at(1, trader.buy, 3, agent=trader)
        schd.execute("scn", "step", 1, 10, 0)
        assert trader.bought == 3


class TestCancellation:
    def test_cancel(self):
        schd, done = _no_ticks(), []
        an_event = schd.schedule_at(1, done.append, "x")
        schd.cancel(an_event)
        assert schd.events == {} and an_event.cancelled
        schd.execute("scn", "step", 1, 10, 0)
        assert done == []

    def test_cancel_by_the_event_itself(self):
        schd, done = _no_ticks(), []
        an_event = schd.schedule_at(1, done.append, "x")
        an_event.cancel()
        schd.execute("scn", "step", 1, 10, 0)
        assert done == []

    def test_inactive_event_is_not_executed(self):
        schd, done = _no_ticks(), []
        schd.schedule_at(1, done.append, "x").set_status("inactive")
        schd.execute("scn", "step", 1, 10, 0)
        assert done == []

    def test_cancel_agent_events(self):
        schd, done = _no_ticks(), []
        agent, other = SimpleNamespace(alive=True), SimpleNamespace(alive=True)
        schd.schedule_at(1, lambda a: done.append("agent"), agent=agent)
        schd.schedule_at(2, lambda a: done.append("agent"), agent=agent)
        schd.schedule_at(3, lambda a: done.append("other"), agent=other)
        assert schd.cancel_agent_events(agent) == 2
        schd.execute("scn", "step", 1, 10, 0)
        assert done == ["other"]

    def test_dead_agent_does_not_act(self):
        schd, done = _no_ticks(), []
        agent = SimpleNamespace(alive=True)

        def die(an_agent):
            an_agent.alive = False

        schd.schedule_at(1, die, agent=agent)
        schd.schedule_at(2, lambda a: done.append(a), agent=agent)
        schd.execute("scn", "step", 1, 10, 0)
        assert done == []


class TestHorizonAndRuns:
    def test_horizon(self):
        schd, done = _no_ticks(), []
        for time in (0, 2.9, 3, 4):
            schd.schedule_at(time, done.append, time)
        schd.execute("scn", "step", 1, 3, 0)
        assert done == [0, 2.9]

    def test_events_beyond_horizon_are_discarded(self):
        schd, done = _no_ticks(), []
        schd.schedule_at(5, done.append, "late")
        schd.execute("scn", "step", 1, 3, 0)
        assert schd.events == {} and schd.pending() == []
        schd.execute("scn", "step", 1, 10, 1)
        assert done == []

    def test_now_is_reset_after_and_before_each_run(self):
        schd, seen = _no_ticks(), []
        schd.schedule_at(2, lambda: seen.append(schd.now))
        schd.execute("scn", "step", 1, 10, 0)
        assert schd.now == 0
        # an event scheduled between runs is executed in the next run
        schd.schedule_at(1, lambda: seen.append(schd.now))
        schd.execute("scn", "step", 1, 10, 1)
        assert seen == [2, 1]

    def test_queue_cleared_after_an_error(self):
        schd = _no_ticks()

        def fail():
            raise RuntimeError("boom")

        schd.schedule_at(1, fail)
        schd.schedule_at(2, print)
        with pytest.raises(RuntimeError, match="boom"):
            schd.execute("scn", "step", 1, 10, 0)
        assert schd.events == {} and schd.now == 0 and not schd.running

    def test_ticks_restart_in_each_run(self):
        model = _model(n_agents=1, n_spaces=0)
        schd = EventSchedule("E", model)
        schd.execute("scn", "step", 1, 2, 0)
        schd.execute("scn", "step", 1, 3, 1)
        assert _steps(model.agents["a0"].dev_step) == [0, 1, 0, 1, 2]

    def test_step_without_ticks(self):
        schd, steps = _no_ticks(), []
        for time in (0.5, 2, 3.7):
            schd.schedule_at(time, lambda: steps.append(schd.step))
        schd.execute("scn", "step", 1, 10, 0)
        assert steps == [0, 2, 3]

    def test_run_until(self):
        schd, done = _no_ticks(), []
        for time in (1, 2, 3):
            schd.schedule_at(time, done.append, time)
        assert schd.run_until(2.5) == 2
        assert done == [1, 2] and schd.now == 2
        assert [e.time for e in schd.pending()] == [3]

    def test_current_event(self):
        schd, seen = _no_ticks(), []
        an_event = schd.schedule_at(1, lambda: seen.append(schd.current_event))
        schd.execute("scn", "step", 1, 10, 0)
        assert seen == [an_event] and schd.current_event is None


# ===========================================================================
# Phase 1 - equivalence with MixedSchedule (golden simulation)
# ===========================================================================

class TestEquivalenceWithMixedSchedule:
    def test_event_schedule_reproduces_mixed_schedule(self, golden_observations,
                                                      run_observations):
        events = run_observations(
            schedule={"Schd": {"schedule_type": "EventSchedule"}}, name="events")
        assert "sim_time" not in golden_observations["Firm_obs1"]
        _assert_same_observations(golden_observations, _without_sim_time(events))

    def test_step_interval(self, run_observations):
        mixed = run_observations(name="mixed2", step_interval=2, no_of_steps=7)
        events = run_observations(
            schedule={"Schd": {"schedule_type": "EventSchedule"}},
            name="events2", step_interval=2, no_of_steps=7)
        _assert_same_observations(mixed, _without_sim_time(events))
        assert sorted(events["Firm_obs1"]["step"].unique()) == [0, 2, 4, 6]

    def test_observers_get_run_and_scenario(self, run_observations):
        events = run_observations(
            schedule={"Schd": {"schedule_type": "EventSchedule"}}, name="events3")
        firms = events["Firm_obs1"]
        assert set(firms["run"]) == {0, 1}
        assert set(firms["scenario"]) == {"S1"}


# ===========================================================================
# Phase 2 - sampling, on_start, continuous time
# ===========================================================================

def _sampled_agent(log, name):
    agent = SimpleNamespace(sampled_observation=True, alive=True, my_step=None)
    agent.inform_observers = lambda: log.append((name, agent.my_step))
    return agent


class TestSampling:
    def test_samples_event_agents_after_every_event_of_the_time(self):
        log = []
        model = _model(n_agents=0, n_spaces=0)
        model.agents = {"e": _sampled_agent(log, "sample"), "d": MagicMock()}
        schd = EventSchedule("E", model)
        schd.schedule_at(1, lambda: log.append(("late event", 1)), priority=500)
        schd.execute("scn", "step", 1, 3, 0)
        assert log == [("sample", 0), ("late event", 1), ("sample", 1), ("sample", 2)]
        # the other agents are observed by their dev_step, not by the sampling
        model.agents["d"].inform_observers.assert_not_called()

    def test_without_ticks_samples_every_agent_and_space(self):
        log = []
        model = _model(n_agents=0, n_spaces=0)
        model.agents = {"a": _sampled_agent(log, "agent")}
        space = SimpleNamespace(my_step=None)
        space.inform_observers = lambda: log.append(("space", space.my_step))
        model.spaces = {"s": space}
        EventSchedule("E", model, ticks=False).execute("scn", "step", 2, 5, 0)
        assert log == [("agent", 0), ("space", 0), ("agent", 2), ("space", 2),
                       ("agent", 4), ("space", 4)]

    def test_no_sampling(self):
        log = []
        model = _model(n_agents=0, n_spaces=0)
        model.agents = {"e": _sampled_agent(log, "sample")}
        EventSchedule("E", model, sampling=False).execute("scn", "step", 1, 3, 0)
        assert log == []

    def test_sampling_param_from_model_json(self):
        schd = ScheduleCreator(None, {"S": {"schedule_type": "EventSchedule",
                                            "sampling": False}}).provided_schedule
        assert schd.sampling is False

    def test_dead_agent_is_not_sampled(self):
        log = []
        model = _model(n_agents=0, n_spaces=0)
        model.agents = {"e": _sampled_agent(log, "sample")}
        schd = EventSchedule("E", model)
        schd.schedule_at(1.5, lambda: model.agents.pop("e"))
        schd.execute("scn", "step", 1, 4, 0)
        assert log == [("sample", 0), ("sample", 1)]


class TestOnStart:
    def test_called_at_each_run_in_agents_order(self):
        calls = []
        model = _model(n_agents=0, n_spaces=0)
        schd = EventSchedule("E", model)
        model.agents = {name: SimpleNamespace(on_start=lambda now, n=name:
                                              calls.append((n, now, schd.running)))
                        for name in ("b", "a")}
        schd.execute("scn", "step", 1, 2, 0)
        schd.execute("scn", "step", 1, 2, 1)
        assert calls == [("b", 0, True), ("a", 0, True)] * 2

    def test_events_of_on_start_are_executed(self):
        done = []
        model = _model(n_agents=0, n_spaces=0)
        schd = EventSchedule("E", model, ticks=False, sampling=False)
        model.agents = {"a": SimpleNamespace(
            on_start=lambda now: schd.schedule_in(2.5, done.append, now))}
        schd.execute("scn", "time", 1, 10, 0)
        assert done == [0]

    def test_not_called_without_model_or_steps(self):
        agent = MagicMock()
        model = _model(n_agents=0)
        model.agents = {"a": agent}
        EventSchedule("E", model).execute("scn", "step", 1, 0, 0)
        agent.on_start.assert_not_called()

    def test_on_start_does_not_draw_random_numbers(self):
        # on_start uses simulation.agents (not mixed_agents): the random
        # stream is the one of MixedSchedule
        model = _model()
        EventSchedule("E", model).execute("scn", "step", 1, 3, 0)
        assert model.mixed_agents.call_count == 3


class TestContinuousTime:
    def test_fractional_step_interval(self):
        model = _model(n_agents=1, n_spaces=0)
        schd = EventSchedule("E", model)
        times = []
        model.agents["a0"].dev_step.side_effect = lambda s: times.append((s, schd.now))
        schd.execute("scn", "time", 0.25, 1, 0)
        # the step of a tick is its index; now is its time
        assert times == [(0, 0), (1, 0.25), (2, 0.5), (3, 0.75)]

    def test_step_of_events_is_the_tick_index(self):
        schd, steps = _no_ticks(sampling=False), []
        for time in (0.1, 0.6, 2.4):
            schd.schedule_at(time, lambda: steps.append((schd.step, schd.now)))
        schd.execute("scn", "time", 0.5, 3, 0)
        assert steps == [(0, 0.1), (1, 0.6), (4, 2.4)]

    def test_step_unit_step_requires_whole_interval(self):
        with pytest.raises(ValueError, match="whole number"):
            EventSchedule("E", _model()).execute("scn", "step", 0.5, 3, 0)

    def test_whole_float_interval_is_accepted(self):
        model = _model(n_agents=1, n_spaces=0)
        EventSchedule("E", model).execute("scn", "step", 2.0, 5, 0)
        assert _steps(model.agents["a0"].dev_step) == [0, 2, 4]

    @pytest.mark.parametrize("interval", [0, -1])
    def test_interval_must_be_positive(self, interval):
        with pytest.raises(ValueError, match="positive"):
            EventSchedule("E", _model()).execute("scn", "time", interval, 3, 0)

    def test_no_float_drift_in_tick_times(self):
        model = _model(n_agents=1, n_spaces=0)
        schd = EventSchedule("E", model)
        times = []
        model.agents["a0"].dev_step.side_effect = lambda s: times.append(schd.now)
        schd.execute("scn", "time", 0.1, 1, 0)
        assert times == [k * 0.1 for k in range(10)]


class TestPendingFilters:
    def test_by_agent_and_tag(self):
        schd = _no_ticks()
        agent = SimpleNamespace(alive=True)
        mine = schd.schedule_at(1, print, agent=agent, tag="buy")
        schd.schedule_at(2, print, tag="buy")
        schd.schedule_at(3, print, agent=agent, tag="sell")
        assert schd.pending(agent=agent, tag="buy") == [mine]
        assert len(schd.pending(tag="buy")) == 2
        assert len(schd.pending(agent=agent)) == 2

    def test_tick_events_have_tags(self):
        model = _model(n_agents=0, n_spaces=0)
        model.agents = {}
        schd = EventSchedule("E", model)
        tags = []
        schd.schedule_at(0, lambda: tags.extend(e.tag for e in schd.pending()),
                         priority=-1)
        schd.execute("scn", "step", 1, 2, 0)
        assert tags == ["agents_tick", "spaces_tick", "sampling_tick"]
