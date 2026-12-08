# -*- coding: utf-8 -*-
"""
Tests for EcoSimpy.schedule

Unit : Schedule, EventSchedule, PoolSchedule, MixedSchedule, ScheduleCreator
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from EcoSimpy.schedule import (Schedule, EventSchedule, PoolSchedule,
                               MixedSchedule, ScheduleCreator)


def _model(n_agents=2, n_spaces=1):
    model = MagicMock()
    model.agents = {f"a{i}": MagicMock() for i in range(n_agents)}
    model.spaces = {f"s{i}": MagicMock() for i in range(n_spaces)}
    model.mixed_agents.side_effect = lambda: iter(list(model.agents.values()))
    model.mixed_spaces.side_effect = lambda: iter(list(model.spaces.values()))
    return model


def _steps(mock_method):
    return [c.args[0] for c in mock_method.call_args_list]


# ===========================================================================
# Schedule / EventSchedule
# ===========================================================================

class TestSchedule:
    def test_init(self):
        model = object()
        schd = Schedule("S", model)
        assert (schd.name, schd.model, schd.scenario_name) == ("S", model, " ")

    def test_execute_not_implemented(self):
        with pytest.raises(NotImplementedError):
            Schedule("S", None).execute("scn", "step", 1, 1, 0)


class TestEventSchedule:
    def test_init(self):
        schd = EventSchedule("E", None)
        assert isinstance(schd, Schedule)
        assert schd.events == {}

    def test_collect_event(self):
        schd, event = EventSchedule("E", None), SimpleNamespace(event_id=7)
        schd.collect_event(event)
        assert schd.events == {7: event}

    def test_collect_real_events(self):
        from EcoSimpy.event import Event
        schd = EventSchedule("E", None)
        first, second = Event(0, print), Event(0, print)
        schd.collect_event(first)
        schd.collect_event(second)
        assert schd.events == {first.event_id: first, second.event_id: second}

    def test_execute_does_nothing(self):
        assert EventSchedule("E", None).execute("scn", "step", 1, 1, 0) is None


# ===========================================================================
# PoolSchedule / MixedSchedule
# ===========================================================================

@pytest.mark.parametrize("cls", [PoolSchedule, MixedSchedule])
class TestStepSchedules:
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
        assert schd.status == "Scenario: scn Run nr.: 5"

    def test_zero_steps(self, cls):
        model = _model()
        cls("P", model).execute("scn", "step", 1, 0, 0)
        model.agents["a0"].dev_step.assert_not_called()

    def test_invalid_step_unit(self, cls):
        with pytest.raises(Exception, match="is not valid as step unity"):
            cls("P", _model()).execute("scn", "day", 1, 3, 0)


class TestMixedSchedule:
    def test_uses_model_shuffled_generators(self):
        model = _model()
        MixedSchedule("M", model).execute("scn", "step", 1, 3, 0)
        assert model.mixed_agents.call_count == 3
        assert model.mixed_spaces.call_count == 3

    def test_get_step(self):
        schd = MixedSchedule("M", _model())
        schd.execute("scn", "step", 1, 4, 0)
        assert schd.get_step() == 3


# ===========================================================================
# ScheduleCreator
# ===========================================================================

class TestScheduleCreator:
    @pytest.mark.parametrize("schedule_def", [
        {"schedule_type": "MixedSchedule", "schedule_name": "S"},
        [{"schedule_type": "MixedSchedule", "schedule_name": "S"}],
        {"S": {"schedule_type": "MixedSchedule"}},
    ], ids=["single-dict", "old-list", "new-dict"])
    def test_formats(self, schedule_def):
        model = object()
        schd = ScheduleCreator(model, schedule_def).provided_schedule
        assert isinstance(schd, MixedSchedule)
        assert schd.name == "S"
        assert schd.model is model

    @pytest.mark.parametrize("cls", [PoolSchedule, MixedSchedule, EventSchedule])
    def test_each_type(self, cls):
        creator = ScheduleCreator(None, {"S": {"schedule_type": cls.__name__}})
        assert type(creator.provided_schedule) is cls

    def test_last_schedule_is_provided(self):
        creator = ScheduleCreator(None, {"A": {"schedule_type": "PoolSchedule"},
                                         "B": {"schedule_type": "MixedSchedule"}})
        assert creator.provided_schedule.name == "B"

    def test_unknown_type_fails(self, capsys):
        with pytest.raises(Exception):
            ScheduleCreator(None, {"S": {"schedule_type": "GhostSchedule"}})
        assert "GhostSchedule" in capsys.readouterr().out
