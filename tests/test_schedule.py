# -*- coding: utf-8 -*-
"""
Hybrid tests for src/EcoSimpy/schedule.py
  - Smoke: importability and interface surface
  - Unit: Schedule, EventSchedule, PoolSchedule, MixedSchedule, ScheduleCreator
"""

import pytest
from unittest.mock import MagicMock, call, patch

from EcoSimpy.schedule import (
    Schedule,
    EventSchedule,
    PoolSchedule,
    MixedSchedule,
    ScheduleCreator,
)


# ── helpers ────────────────────────────────────────────────────────────────────


def _make_model(agents=None, spaces=None, observers=None):
    m = MagicMock()
    m.agents = agents if agents is not None else {}
    m.spaces = spaces if spaces is not None else {}
    m.agent_observers = observers if observers is not None else {}
    return m


def _pool_schedule(name="sched", model=None):
    return PoolSchedule(name, model or _make_model())


def _mixed_schedule(name="sched", model=None):
    return MixedSchedule(name, model or _make_model())


def _schedule_def(sched_type="PoolSchedule", sched_name="s1"):
    return [{"schedule_type": sched_type, "schedule_name": sched_name}]


# ── TestSmoke ──────────────────────────────────────────────────────────────────


class TestSmoke:
    def test_import_schedule(self):
        from EcoSimpy.schedule import Schedule
        assert Schedule is not None

    def test_import_event_schedule(self):
        from EcoSimpy.schedule import EventSchedule
        assert EventSchedule is not None

    def test_import_pool_schedule(self):
        from EcoSimpy.schedule import PoolSchedule
        assert PoolSchedule is not None

    def test_import_mixed_schedule(self):
        from EcoSimpy.schedule import MixedSchedule
        assert MixedSchedule is not None

    def test_import_schedule_creator(self):
        from EcoSimpy.schedule import ScheduleCreator
        assert ScheduleCreator is not None

    def test_all_classes_callable(self):
        for cls in (Schedule, EventSchedule, PoolSchedule, MixedSchedule, ScheduleCreator):
            assert callable(cls)

    def test_schedule_has_execute(self):
        assert hasattr(Schedule, "execute")


# ── TestScheduleBase ───────────────────────────────────────────────────────────


class TestScheduleBase:
    def _concrete(self):
        """Use PoolSchedule as a concrete stand-in for base Schedule tests."""
        return PoolSchedule("base", _make_model())

    def test_name_stored(self):
        s = _pool_schedule(name="my_sched")
        assert s.name == "my_sched"

    def test_model_stored(self):
        model = _make_model()
        s = _pool_schedule(model=model)
        assert s.model is model

    def test_scenario_name_default(self):
        s = _pool_schedule()
        assert s.scenario_name == " "

    def test_base_execute_raises_not_implemented(self):
        model = _make_model()
        # Instantiate Schedule directly via __new__ to bypass ABC concerns
        s = Schedule.__new__(Schedule)
        Schedule.__init__(s, "raw", model)
        with pytest.raises(NotImplementedError):
            s.execute("sc", "step", 1, 1, 0)


# ── TestEventSchedule ──────────────────────────────────────────────────────────


class TestEventSchedule:
    def test_init_creates_empty_events(self):
        s = EventSchedule("ev", _make_model())
        assert s.events == {}

    def test_collect_event_stores_event(self):
        s = EventSchedule("ev", _make_model())
        event = MagicMock()
        event.event_id = "e1"
        s.collect_event(event)
        assert "e1" in s.events
        assert s.events["e1"] is event

    def test_collect_multiple_events(self):
        s = EventSchedule("ev", _make_model())
        for i in range(3):
            ev = MagicMock()
            ev.event_id = f"e{i}"
            s.collect_event(ev)
        assert len(s.events) == 3

    def test_execute_returns_none(self):
        s = EventSchedule("ev", _make_model())
        result = s.execute("Sc", "step", 1, 5, 0)
        assert result is None

    def test_inherits_from_schedule(self):
        assert issubclass(EventSchedule, Schedule)


# ── TestPoolSchedule ───────────────────────────────────────────────────────────


class TestPoolSchedule:
    def test_inherits_from_schedule(self):
        assert issubclass(PoolSchedule, Schedule)

    def test_run_nr_initial_value(self):
        s = _pool_schedule()
        assert s.run_nr == " "

    def test_step_initial_value(self):
        s = _pool_schedule()
        assert s.step == 0

    def test_execute_sets_run_nr(self):
        s = _pool_schedule()
        s.execute("ScA", "step", 1, 0, 7)
        assert s.run_nr == 7

    def test_execute_sets_scenario_name(self):
        s = _pool_schedule()
        s.execute("MyScenario", "step", 1, 0, 0)
        assert s.scenario_name == "MyScenario"

    def test_execute_invalid_step_unit_raises(self):
        s = _pool_schedule()
        with pytest.raises(Exception):
            s.execute("Sc", "minute", 1, 3, 0)

    def test_execute_calls_agent_dev_step_for_each_step(self):
        agent = MagicMock()
        model = _make_model(agents={"a1": agent})
        s = PoolSchedule("s", model)
        s.execute("Sc", "step", 1, 3, 0)
        assert agent.dev_step.call_count == 3

    def test_execute_calls_space_update_for_each_step(self):
        space = MagicMock()
        model = _make_model(spaces={"sp1": space})
        s = PoolSchedule("s", model)
        s.execute("Sc", "step", 1, 3, 0)
        assert space.update.call_count == 3

    def test_execute_calls_observer_observe_for_each_step(self):
        observer = MagicMock()
        model = _make_model(observers={"obs1": observer})
        s = PoolSchedule("s", model)
        s.execute("Sc", "step", 1, 3, 0)
        assert observer.observe.call_count == 3

    def test_execute_passes_step_number_to_observer(self):
        observer = MagicMock()
        model = _make_model(observers={"obs1": observer})
        s = PoolSchedule("s", model)
        s.execute("Sc", "step", 1, 3, 0)
        observed_steps = [c[0][0] for c in observer.observe.call_args_list]
        assert observed_steps == [0, 1, 2]

    def test_execute_step_interval_skips_steps(self):
        agent = MagicMock()
        model = _make_model(agents={"a1": agent})
        s = PoolSchedule("s", model)
        # step_interval=2 over 6 steps -> 3 iterations (0, 2, 4)
        s.execute("Sc", "step", 2, 6, 0)
        assert agent.dev_step.call_count == 3

    def test_execute_zero_steps_no_agent_calls(self):
        agent = MagicMock()
        model = _make_model(agents={"a1": agent})
        s = PoolSchedule("s", model)
        s.execute("Sc", "step", 1, 0, 0)
        agent.dev_step.assert_not_called()

    def test_execute_multiple_agents_all_stepped(self):
        a1, a2 = MagicMock(), MagicMock()
        model = _make_model(agents={"a1": a1, "a2": a2})
        s = PoolSchedule("s", model)
        s.execute("Sc", "step", 1, 1, 0)
        a1.dev_step.assert_called_once()
        a2.dev_step.assert_called_once()


# ── TestMixedSchedule ─────────────────────────────────────────────────────────


class TestMixedSchedule:
    def test_inherits_from_schedule(self):
        assert issubclass(MixedSchedule, Schedule)

    def test_run_nr_initial_value(self):
        s = _mixed_schedule()
        assert s.run_nr == " "

    def test_execute_sets_run_nr(self):
        s = _mixed_schedule()
        s.execute("Sc", "step", 1, 0, 5)
        assert s.run_nr == 5

    def test_execute_sets_scenario_name(self):
        s = _mixed_schedule()
        s.execute("Mixed", "step", 1, 0, 0)
        assert s.scenario_name == "Mixed"

    def test_execute_invalid_step_unit_raises(self):
        s = _mixed_schedule()
        with pytest.raises(Exception):
            s.execute("Sc", "hour", 1, 3, 0)

    def test_execute_calls_mixed_agents(self):
        model = _make_model()
        model.mixed_agents.return_value = iter([])
        model.mixed_spaces.return_value = iter([])
        s = MixedSchedule("s", model)
        s.execute("Sc", "step", 1, 2, 0)
        assert model.mixed_agents.call_count == 2

    def test_execute_calls_mixed_spaces(self):
        model = _make_model()
        model.mixed_agents.return_value = iter([])
        model.mixed_spaces.return_value = iter([])
        s = MixedSchedule("s", model)
        s.execute("Sc", "step", 1, 2, 0)
        assert model.mixed_spaces.call_count == 2

    def test_execute_calls_agent_dev_step_via_mixed_agents(self):
        agent = MagicMock()
        model = _make_model()
        model.mixed_agents.side_effect = lambda: iter([agent])
        model.mixed_spaces.return_value = iter([])
        s = MixedSchedule("s", model)
        s.execute("Sc", "step", 1, 3, 0)
        assert agent.dev_step.call_count == 3

    def test_execute_calls_space_update_via_mixed_spaces(self):
        space = MagicMock()
        model = _make_model()
        model.mixed_agents.return_value = iter([])
        model.mixed_spaces.side_effect = lambda: iter([space])
        s = MixedSchedule("s", model)
        s.execute("Sc", "step", 1, 3, 0)
        assert space.update.call_count == 3

    def test_execute_calls_observer_observe(self):
        observer = MagicMock()
        model = _make_model(observers={"obs1": observer})
        model.mixed_agents.return_value = iter([])
        model.mixed_spaces.return_value = iter([])
        s = MixedSchedule("s", model)
        s.execute("Sc", "step", 1, 2, 0)
        assert observer.observe.call_count == 2

    def test_execute_zero_steps_no_calls(self):
        model = _make_model()
        model.mixed_agents.return_value = iter([])
        model.mixed_spaces.return_value = iter([])
        s = MixedSchedule("s", model)
        s.execute("Sc", "step", 1, 0, 0)
        model.mixed_agents.assert_not_called()


# ── TestScheduleCreator ────────────────────────────────────────────────────────


class TestScheduleCreator:
    def test_model_stored(self):
        model = _make_model()
        creator = ScheduleCreator(model, _schedule_def("PoolSchedule"))
        assert creator.model is model

    def test_creates_pool_schedule(self):
        model = _make_model()
        creator = ScheduleCreator(model, _schedule_def("PoolSchedule", "ps1"))
        assert isinstance(creator.provided_schedule, PoolSchedule)

    def test_creates_mixed_schedule(self):
        model = _make_model()
        creator = ScheduleCreator(model, _schedule_def("MixedSchedule", "ms1"))
        assert isinstance(creator.provided_schedule, MixedSchedule)

    def test_creates_event_schedule(self):
        model = _make_model()
        creator = ScheduleCreator(model, _schedule_def("EventSchedule", "es1"))
        assert isinstance(creator.provided_schedule, EventSchedule)

    def test_schedule_name_set_correctly(self):
        model = _make_model()
        creator = ScheduleCreator(model, _schedule_def("PoolSchedule", "named_sched"))
        assert creator.provided_schedule.name == "named_sched"

    def test_schedule_model_is_model(self):
        model = _make_model()
        creator = ScheduleCreator(model, _schedule_def("PoolSchedule"))
        assert creator.provided_schedule.model is model

    def test_unknown_schedule_type_raises_attribute_error(self):
        """NameError from eval() is caught and printed, but second try block
        still references self.schedule_class (never assigned) → AttributeError."""
        model = _make_model()
        with pytest.raises(AttributeError):
            ScheduleCreator(model, _schedule_def("NoSuchSchedule999"))
