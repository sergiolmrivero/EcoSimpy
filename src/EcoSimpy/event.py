# -*- coding: utf-8 -*-
"""
Definition of the class Event (the scheduled actions of EventSchedule)
"""
from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass(order=True, init=False)
class Event:
    """A scheduled event in an agent-based simulation.

    Events are ordered primarily by simulation time. Optional priority and
    agent data can be used to describe the event's scheduling context.

    Each event has a unique event_id (given automatically when not passed),
    used by EventSchedule to keep the pending events. EventSchedule does not
    use the comparison of the events: it orders them by (time, priority) and,
    at a tie, by the order of scheduling (or at random).

    parallel marks an event that may run in a parallel batch (used by the
    parallel execution of EventSchedule; ignored by the serial one).
    tag is a free label (e.g. the name of the action), for debugging and for
    finding events.
    """

    time: float
    action: Callable[..., Any] = field(compare=False)
    priority: int = 0
    agent: Any = field(default=None, compare=False)
    args: tuple[Any, ...] = field(default_factory=tuple, compare=False)
    kwargs: dict[str, Any] = field(default_factory=dict, compare=False)
    cancelled: bool = field(default=False, compare=False)
    status: str = field(default="active", compare=False)
    event_id: int = field(default=0, compare=False)
    parallel: bool = field(default=False, compare=False)
    tag: str | None = field(default=None, compare=False)

    # source of the automatic event ids (class attributes, not fields); the
    # lock keeps the ids unique when events are created by several threads
    _ids = itertools.count(1)
    _ids_lock = threading.Lock()

    def __init__(
        self,
        time: float,
        action: Callable[..., Any] | int,
        priority: int | Callable[..., Any] = 0,
        agent: Any = None,
        args: tuple[Any, ...] | list[Any] | None = None,
        kwargs: dict[str, Any] | None = None,
        cancelled: bool = False,
        status: str = "active",
        event_id: int | None = None,
        parallel: bool = False,
        tag: str | None = None,
    ) -> None:
        """Initialize an event.

        Supports both signatures:
        - Event(time, action, priority=..., agent=..., args=..., kwargs=...)
        - Event(time, priority, action, agent=..., args=..., kwargs=...)
        """
        if callable(action):
            resolved_action = action
            resolved_priority = int(priority) if not callable(priority) else 0
        elif callable(priority):
            resolved_action = priority
            resolved_priority = int(action)
        else:
            raise TypeError("Event requires a callable action")

        self.time = time
        self.action = resolved_action
        self.priority = resolved_priority
        self.agent = agent
        self.args = tuple(args) if args is not None else ()
        self.kwargs = dict(kwargs) if kwargs is not None else {}
        self.cancelled = bool(cancelled)
        self.status = status
        if event_id is None:
            with Event._ids_lock:
                event_id = next(Event._ids)
        self.event_id = event_id
        self.parallel = bool(parallel)
        self.tag = tag

        if self.status not in {"active", "inactive"}:
            raise ValueError("status must be 'active' or 'inactive'")

    

    def cancel(self) -> None:
        """Prevent this event from being executed."""
        self.cancelled = True

    def set_status(self, status: str) -> None:
        """Set event status to either 'active' or 'inactive'."""
        if status not in {"active", "inactive"}:
            raise ValueError("status must be 'active' or 'inactive'")
        self.status = status

    def execute(self) -> Any:
        """Execute the event unless it has been cancelled.

        The agent (when given) is passed as the first argument of the action,
        except when the action is a method bound to the agent itself
        (e.g. agent.buy), which already receives it as self.
        """
        if self.cancelled or self.status == "inactive":
            return None
        pass_agent = (self.agent is not None
                      and getattr(self.action, "__self__", None) is not self.agent)
        arguments = (*((self.agent,) if pass_agent else ()), *self.args)
        return self.action(*arguments, **self.kwargs)


    

    