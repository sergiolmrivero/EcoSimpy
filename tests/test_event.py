# -*- coding: utf-8 -*-
"""
Tests for EcoSimpy.event

Unit : Event (both constructor signatures, validation, ordering,
       cancel, set_status, execute)
       Integration with EventAgent / EventSchedule
"""

import heapq
from unittest.mock import MagicMock

import pytest

from EcoSimpy.event import Event


def _action(*args, **kwargs):
    return args, kwargs


# ===========================================================================
# Construction
# ===========================================================================

class TestEventInit:
    def test_defaults(self):
        event = Event(1.5, _action)
        assert event.time == 1.5
        assert event.action is _action
        assert event.priority == 0
        assert event.agent is None
        assert event.args == ()
        assert event.kwargs == {}
        assert event.cancelled is False
        assert event.status == "active"

    def test_signature_time_action_priority(self):
        event = Event(2, _action, 3)
        assert (event.action, event.priority) == (_action, 3)

    def test_signature_time_priority_action(self):
        event = Event(2, 3, _action)
        assert (event.action, event.priority) == (_action, 3)

    def test_keywords(self):
        agent = object()
        event = Event(0, action=_action, priority=1, agent=agent,
                      args=[1, 2], kwargs={"x": 3}, cancelled=1, status="inactive")
        assert event.agent is agent
        assert event.args == (1, 2)
        assert event.kwargs == {"x": 3}
        assert event.cancelled is True
        assert event.status == "inactive"

    def test_priority_converted_to_int(self):
        assert Event(0, _action, "4").priority == 4
        assert Event(0, _action, 2.9).priority == 2

    def test_both_callable_uses_action_and_priority_zero(self):
        other = MagicMock()
        event = Event(0, _action, other)
        assert event.action is _action and event.priority == 0

    def test_args_and_kwargs_are_copied(self):
        args, kwargs = [1], {"x": 1}
        event = Event(0, _action, args=args, kwargs=kwargs)
        args.append(2)
        kwargs["y"] = 2
        assert event.args == (1,) and event.kwargs == {"x": 1}

    @pytest.mark.parametrize("action, priority", [(5, 3), ("a", 0), (None, None)])
    def test_no_callable_action(self, action, priority):
        with pytest.raises(TypeError, match="callable action"):
            Event(0, action, priority)

    def test_invalid_priority(self):
        with pytest.raises(ValueError):
            Event(0, _action, "high")

    def test_invalid_status(self):
        with pytest.raises(ValueError, match="status"):
            Event(0, _action, status="done")


class TestEventId:
    def test_automatic_ids_are_unique_and_increasing(self):
        events = [Event(0, _action) for _ in range(5)]
        ids = [e.event_id for e in events]
        assert len(set(ids)) == 5
        assert ids == sorted(ids)

    def test_explicit_id(self):
        assert Event(0, _action, event_id=42).event_id == 42

    def test_id_not_used_in_comparison(self):
        assert Event(1, _action, event_id=1) == Event(1, _action, event_id=2)
        assert not Event(1, _action, event_id=1) < Event(1, _action, event_id=2)


# ===========================================================================
# Ordering
# ===========================================================================

class TestEventOrdering:
    def test_ordered_by_time(self):
        assert Event(1, _action) < Event(2, _action)

    def test_same_time_ordered_by_priority(self):
        assert Event(1, _action, 0) < Event(1, _action, 1)

    def test_time_before_priority(self):
        assert Event(1, _action, 9) < Event(2, _action, 0)

    def test_sorted(self):
        events = [Event(2, _action, 0), Event(1, _action, 5), Event(1, _action, 1)]
        assert [(e.time, e.priority) for e in sorted(events)] == [(1, 1), (1, 5), (2, 0)]

    def test_heap(self):
        heap = []
        for time in (3, 1, 2):
            heapq.heappush(heap, Event(time, _action))
        assert [heapq.heappop(heap).time for _ in range(3)] == [1, 2, 3]

    def test_equality_ignores_action_and_agent(self):
        assert Event(1, _action, 2, agent="a") == Event(1, print, 2, agent="b")

    def test_not_hashable(self):
        with pytest.raises(TypeError):
            hash(Event(0, _action))


# ===========================================================================
# State and execution
# ===========================================================================

class TestEventExecution:
    def test_execute_without_agent(self):
        event = Event(0, _action, args=(1, 2), kwargs={"x": 3})
        assert event.execute() == ((1, 2), {"x": 3})

    def test_execute_passes_agent_first(self):
        agent = object()
        event = Event(0, _action, agent=agent, args=(1,))
        assert event.execute() == ((agent, 1), {})

    def test_execute_returns_action_result(self):
        assert Event(0, lambda: 42).execute() == 42

    def test_cancel(self):
        action = MagicMock()
        event = Event(0, action)
        event.cancel()
        assert event.cancelled is True
        assert event.execute() is None
        action.assert_not_called()

    def test_inactive_is_not_executed(self):
        action = MagicMock()
        event = Event(0, action)
        event.set_status("inactive")
        assert event.execute() is None
        action.assert_not_called()

    def test_reactivated_is_executed(self):
        action = MagicMock(return_value=1)
        event = Event(0, action, status="inactive")
        event.set_status("active")
        assert event.execute() == 1

    def test_set_invalid_status(self):
        event = Event(0, _action)
        with pytest.raises(ValueError):
            event.set_status("paused")
        assert event.status == "active"

    def test_action_exception_propagates(self):
        def fail():
            raise RuntimeError("boom")
        with pytest.raises(RuntimeError, match="boom"):
            Event(0, fail).execute()


# ===========================================================================
# Integration with EventAgent / EventSchedule
# ===========================================================================

class TestEventWithSchedule:
    def _agent(self):
        from EcoSimpy.agent import EventAgent
        from EcoSimpy.schedule import EventSchedule
        sim = MagicMock()
        market = MagicMock()
        market.actions = {"buy": MagicMock(return_value="bought")}
        market.schedule = EventSchedule("E", sim)
        sim.spaces = {"Market": market}
        agent = EventAgent(sim, None, 0, {"agent_type": "Trader",
                                          "agent_spaces": ["Market"]})
        return agent, market

    def test_event_agent_step_collects_in_event_schedule(self):
        agent, market = self._agent()
        agent.step(3)
        (event,) = market.schedule.events.values()
        assert market.schedule.events == {event.event_id: event}
        assert event.time == 3 and event.agent is agent
        assert event.execute() == "bought"

    def test_events_with_same_time_are_all_collected(self):
        from EcoSimpy.schedule import EventSchedule
        schedule = EventSchedule("E", None)
        events = [Event(1, _action) for _ in range(3)]
        for event in events:
            schedule.collect_event(event)
        assert list(schedule.events.values()) == events

    def test_several_steps_collect_several_events(self):
        agent, market = self._agent()
        agent.step(1)
        agent.step(2)
        assert sorted(e.time for e in market.schedule.events.values()) == [1, 2]
