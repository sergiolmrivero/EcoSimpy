# -*- coding: utf-8 -*-
"""
Definition of the class Schedule
"""
import concurrent.futures
import copy
import functools
import heapq
import itertools
import math
import os
import random
import sys
import threading
import warnings

import numpy as np
from tqdm import tqdm, trange

from .event import Event
from .modelFormat import normalize_schedule


class Schedule(object):
    """ Schedule Class """

    def __init__(self, name, model, **params):
        """ Initialize the schedule

        params are the other keys of the schedule definition in model.json
        (besides schedule_type and schedule_name). They are kept in
        self.params; each subclass uses the ones it knows.
        """
        self.name = name
        self.model = model
        self.params = dict(params)
        self.scenario_name = " "

    def execute(self, scenario_name,
                step_unit,
                step_interval,
                no_of_steps,
                run_nr):
        """ Interface for executing methods of schedule objects
            Implemented by subclass
        """
        raise NotImplementedError("Must subclass me")


class EventSchedule(Schedule):
    """ An Event Schedule: a discrete event simulator.

    The pending events are kept in a priority queue (heapq) ordered by
    (time, priority, tie, seq): the earliest event first; at the same time,
    the lowest priority first; at the same time and priority, the order of
    scheduling (tie_break "fifo") or a random order (tie_break "random",
    drawn from the simulation's random generator). The comparison of the
    Event objects themselves is not used.

    events is the dict {event_id: event} of the pending events.

    Each run (execute) consumes the queue until the horizon (no_of_steps):
    the events with time < no_of_steps are executed; the ones left at the end
    of the run are discarded. The events scheduled before execute (between
    runs) are executed in the run. At the start of each run, after the ticks
    and the sampling are scheduled, the schedule calls on_start(now) of the
    agents that have it (EventAgent), in the order of simulation.agents.

    The steps (ticks) of a run are the times k * step_interval < no_of_steps,
    k = 0, 1, ... With step_unit "step" (step_interval must be a whole
    number) the step of tick k is its time, k * step_interval, as in
    MixedSchedule; with step_unit "time" (continuous time, step_interval may
    be fractional) the step is the index k. now is the simulation time.

    Ticks (parameter ticks, default true): at each step the schedule executes
    an agents tick (priority AGENTS_TICK_PRIORITY: dev_step(step) of each
    agent, in the random order of simulation.mixed_agents) and a spaces tick
    (priority SPACES_TICK_PRIORITY: dev_update(step) of each space, in the
    random order of simulation.mixed_spaces). So the models made for
    MixedSchedule run the same way with EventSchedule. The events of the
    user at the time of a tick are ordered by priority: < 0 before the agents
    tick, 0 (the default) with the agents tick (in scheduling order), between
    1 and 99 after the agents and before the spaces, > 100 after the spaces.

    Sampling (parameter sampling, default true): at each step, after every
    other event of that time (priority SAMPLING_PRIORITY), the schedule
    observes the entities that the ticks do not observe: with ticks, the
    agents with sampled_observation true (EventAgent); without ticks, every
    agent and every space. The observers of an EventSchedule simulation have
    a sim_time column (the value of now).

    Execution (parameter execution): "serial" (default) executes every
    event in turn. "two_phase" executes the batches in two phases: the
    agents tick, and every group of events with parallel true at the same
    time and priority, is a batch. In the decision phase every item of the
    batch acts (dev_step -> _dev_decide, i.e. step(); an event -> its
    action), in the batch order; the events it schedules are kept in a
    buffer and the structural changes (enter_simulation, exit_simulation,
    set_dead, Space.enter, Space.exit) are deferred. Then (after the
    barrier) the buffered events are scheduled, in the batch order; the
    commit phase runs (dev_step -> _dev_commit, i.e. the observation; the
    commit(now) of the EventAgents of an events batch); and the deferred
    changes are applied, in the order they were made. An agent whose class
    overrides dev_step runs its whole dev_step in the decision phase.
    The contract of a batch item: in the decision phase it only reads the
    shared state (spaces, other agents) and only writes its own state. A
    model that follows it gives the same results with any order of the
    batch (and, in the parallel execution, with any number of threads).

    model.json:
        "schedule": {"MySchd": {"schedule_type": "EventSchedule",
                                "ticks": true, "sampling": true,
                                "tie_break": "fifo", "execution": "serial"}}
    """

    STEP_UNITS = ('step', 'time')
    TIE_BREAKS = ('fifo', 'random')
    EXECUTIONS = ('serial', 'two_phase', 'threads')
    DEFAULT_MIN_PARALLEL_BATCH = 64
    CHECK_MODES = ('writes', 'replay')
    AGENTS_TICK_PRIORITY = 0
    SPACES_TICK_PRIORITY = 100
    SAMPLING_PRIORITY = sys.maxsize
    # the observers of this schedule record the simulation time (sim_time)
    has_sim_time = True

    def __init__(self, name, model, ticks=True, tie_break='fifo', sampling=True,
                 execution='serial', max_workers=None, min_parallel_batch=None,
                 check_parallel=False, check_mode='writes', **params):
        """ EventSchedule initialization """
        super().__init__(name, model, ticks=ticks, tie_break=tie_break,
                         sampling=sampling, execution=execution,
                         max_workers=max_workers,
                         min_parallel_batch=min_parallel_batch,
                         check_parallel=check_parallel, check_mode=check_mode,
                         **params)
        if tie_break not in self.TIE_BREAKS:
            raise ValueError(f"tie_break must be one of {self.TIE_BREAKS}, "
                             f"not {tie_break!r} (schedule.py)")
        if execution not in self.EXECUTIONS:
            raise ValueError(f"execution must be one of {self.EXECUTIONS}, "
                             f"not {execution!r} (schedule.py)")
        self.execution = execution
        self.max_workers = _positive_int(
            (os.cpu_count() or 1) if max_workers is None else max_workers, 'max_workers')
        self.min_parallel_batch = _positive_int(
            self.DEFAULT_MIN_PARALLEL_BATCH if min_parallel_batch is None
            else min_parallel_batch, 'min_parallel_batch')
        # True: every batch; an int N: the first N batches of each run (the
        # check copies the state of the agents and spaces: costly in big models)
        if isinstance(check_parallel, bool) or check_parallel is None:
            self.check_parallel = bool(check_parallel)
        else:
            self.check_parallel = _positive_int(check_parallel, 'check_parallel')
        if check_mode not in self.CHECK_MODES:
            raise ValueError(f"check_mode must be one of {self.CHECK_MODES}, "
                             f"not {check_mode!r} (schedule.py)")
        self.check_mode = check_mode
        self._checked_batches = 0
        self._owners = None
        # [(time, step, [findings])] of the batches found to depend on the order
        self.order_dependent = []
        # two-phase batches: decision phase flag, buffered events and deferred
        # changes (one list per item of the batch), the thread of each item
        self.deciding = False
        self._item_buffers = [[]]
        self._item_deferred = [[]]
        self._local = threading.local()
        self._splits_by_class = {}
        self._executor = None
        self._gil_reported = False
        self.ticks = bool(ticks)
        self.sampling = bool(sampling)
        self.tie_break = tie_break
        self.events = dict()
        self._queue = []
        self._seq = itertools.count()
        self.now = 0
        self.horizon = None
        self.step_unit = 'step'
        self.step_interval = 1
        self.run_nr = " "
        self.step = 0
        self.status = ""
        self.running = False
        self._progress = None

    # ------------------------------------------------------------ queue

    def schedule_event(self, an_event):
        """ Puts an event in the queue. Returns the event.

        The event time cannot be before the current time (now).
        """
        time = getattr(an_event, 'time', self.now)
        if time < self.now:
            raise ValueError(f"Event {an_event.event_id} at time {time} is in the "
                             f"past (now = {self.now}) (schedule.py)")
        if self.deciding:
            # decision phase of a batch: scheduled after the barrier
            self._item_list(self._item_buffers).append(an_event)
            return an_event
        priority = getattr(an_event, 'priority', 0)
        tie = self._random().random() if self.tie_break == 'random' else 0
        self.events[an_event.event_id] = an_event
        heapq.heappush(self._queue, (time, priority, tie, next(self._seq), an_event))
        return an_event

    def collect_event(self, an_event):
        """ Puts an event in the queue (the same as schedule_event) """
        return self.schedule_event(an_event)

    def schedule_at(self, time, action, *args, priority=0, agent=None,
                    parallel=False, tag=None, **kwargs):
        """ Creates and schedules an Event at the time given. Returns the event """
        return self.schedule_event(Event(time, action, priority=priority,
                                         agent=agent, args=args, kwargs=kwargs,
                                         parallel=parallel, tag=tag))

    def schedule_in(self, delay, action, *args, priority=0, agent=None,
                    parallel=False, tag=None, **kwargs):
        """ Creates and schedules an Event delay time units after now """
        if delay < 0:
            raise ValueError(f"delay must not be negative, not {delay} (schedule.py)")
        return self.schedule_at(self.now + delay, action, *args,
                                priority=priority, agent=agent,
                                parallel=parallel, tag=tag, **kwargs)

    def cancel(self, an_event):
        """ Cancels a pending event (it stays in the queue and is skipped).
        In the decision phase of a batch the event is marked at once and
        removed from events at the end of the batch """
        an_event.cancel()
        if self.deciding:
            self.defer(self.events.pop, an_event.event_id, None)
            return
        self.events.pop(an_event.event_id, None)

    def cancel_agent_events(self, agent):
        """ Cancels the pending events of an agent. Returns how many """
        agent_events = [an_event for an_event in list(self.events.values())
                        if getattr(an_event, 'agent', None) is agent]
        for an_event in agent_events:
            self.cancel(an_event)
        return len(agent_events)

    def pending(self, agent=None, tag=None):
        """ The pending events in the order of execution
        (only the ones of agent and/or with tag, when given) """
        return [entry[-1] for entry in sorted(self._queue, key=lambda e: e[:4])
                if self._is_pending(entry[-1])
                and (agent is None or getattr(entry[-1], 'agent', None) is agent)
                and (tag is None or getattr(entry[-1], 'tag', None) == tag)]

    def peek_time(self):
        """ The time of the next pending event (None if there is none) """
        self._drop_cancelled()
        return self._queue[0][0] if self._queue else None

    def clear(self):
        """ Discards all the pending events """
        self.events.clear()
        self._queue.clear()

    def _is_pending(self, an_event):
        return (self.events.get(an_event.event_id) is an_event
                and not getattr(an_event, 'cancelled', False))

    def _drop_cancelled(self):
        while self._queue and not self._is_pending(self._queue[0][-1]):
            heapq.heappop(self._queue)

    def _random(self):
        """ The random generator of the simulation (or the random module) """
        return getattr(self.model, 'random', None) or random

    # -------------------------------------------------------- execution

    def run_until(self, end_time):
        """ Executes the pending events with time < end_time (in order).
        Returns how many events were executed. """
        executed = 0
        while True:
            self._drop_cancelled()
            if not self._queue or self._queue[0][0] >= end_time:
                return executed
            time, priority, _, _, an_event = heapq.heappop(self._queue)
            del self.events[an_event.event_id]
            self.now = time
            if not self.ticks:
                self.step = self._step_of(time)
            if self.execution != 'serial' and getattr(an_event, 'parallel', False) is True:
                executed += self._run_events_batch(
                    [an_event] + self._pop_batch(time, priority))
                continue
            if not self._can_act(an_event):
                continue
            self._execute_event(an_event)
            executed += 1

    @staticmethod
    def _can_act(an_event):
        """ An event of an agent that left the simulation is not executed """
        return getattr(getattr(an_event, 'agent', None), 'alive', True) is not False

    @property
    def current_event(self):
        """ The event being executed (by this thread) """
        return getattr(self._local, 'current_event', None)

    def _execute_event(self, an_event):
        self._local.current_event = an_event
        try:
            return an_event.execute()
        finally:
            self._local.current_event = None

    # -------------------------------------------------- two-phase batches

    def defer(self, action, *args):
        """ Defers action(*args) to the end of the commit phase of the batch """
        self._item_list(self._item_deferred).append((action, args))

    def _item_list(self, per_item):
        """ The list of the batch item being decided by this thread (the last
        one, for the calls outside an item) """
        index = getattr(self._local, 'item', None)
        return per_item[-1 if index is None else index]

    def run_batch(self, decisions, commits=()):
        """ Executes a batch in two phases: the decisions (callables, in
        order) with the scheduling buffered and the structural changes
        deferred; then the buffered events are scheduled, the commits
        (callables, in order) are called and the deferred changes applied.
        With execution "threads" the decisions run in the thread pool. """
        self._two_phase(decisions, _call, commits, _call)

    def _two_phase(self, items, decide, commit_items, commit, labels=None,
                   serial_items=(), targets=(), owners=None):
        """ run_batch with decide(item) for each item and commit(item) for
        each commit item (avoids creating a callable per item).

        labels[i] names item i in the error messages; serial_items are the
        indexes of the items that must be decided in the main thread;
        targets are the objects whose state check_parallel compares (mode
        "replay"); owners[i] is the agent of item i (mode "writes"). """
        items = list(items)
        size = len(items)
        # one buffer of events and one list of deferred changes per item:
        # merged in the batch order, whatever the order the threads finish
        self._item_buffers = [[] for _ in range(size + 1)]
        self._item_deferred = [[] for _ in range(size + 1)]
        check = None
        if size > 1 and self._check_this_batch():
            check = self._check_start(owners or [None] * size, targets)
        self._owners = owners
        self.deciding = True
        try:
            # a checked batch is decided in this thread, in the batch order:
            # the check is deterministic and, if the model breaks the
            # contract, the checked batch has no race (without the GIL, two
            # threads writing the same attribute lose updates)
            self._decide(items, decide, labels, serial_items, threads=check is None)
            if check is not None:
                context, check = check, None
                self._check_end(context, items, decide, targets)
        except BaseException:
            self._check_abort(check)
            self._item_buffers, self._item_deferred = [[]], [[]]
            raise
        finally:
            self.deciding = False
            self._owners = None
            self._local.item = None
            self._local.owner = None
        buffers, deferred = self._item_buffers, self._item_deferred
        self._item_buffers, self._item_deferred = [[]], [[]]
        for buffer in buffers:
            for an_event in buffer:
                self.schedule_event(an_event)
        for item in commit_items:
            commit(item)
        for item_deferred in deferred:
            for action, args in item_deferred:
                action(*args)

    def _check_this_batch(self):
        """ check_parallel: True for every batch, or for the first N of the run """
        if self.check_parallel is False:
            return False
        if self.check_parallel is True:
            return True
        self._checked_batches += 1
        return self._checked_batches <= self.check_parallel

    def _decide_item(self, items, decide, index):
        self._local.item = index
        self._local.owner = self._owners[index] if self._owners else None
        try:
            decide(items[index])
        finally:
            self._local.item = None
            self._local.owner = None

    def _decide(self, items, decide, labels, serial_items, threads=True):
        """ The decision phase: in the thread pool (execution "threads", a
        batch of min_parallel_batch items or more, threads true) or in this
        thread """
        size = len(items)
        if not threads or self._executor is None or size < self.min_parallel_batch:
            for index in range(size):
                self._decide_item(items, decide, index)
            return
        serial = set(serial_items)
        parallel = [index for index in range(size) if index not in serial]
        chunks = _chunks(parallel, self.max_workers)
        futures = [self._executor.submit(self._decide_chunk, items, decide, chunk)
                   for chunk in chunks]
        errors = []
        try:
            # the items that cannot run in a thread (e.g. agents that
            # override dev_step) are decided here, meanwhile
            for index in sorted(serial):
                self._decide_item(items, decide, index)
        except BaseException as error:
            errors.append((index, error))
        for future in futures:
            error = future.result()
            if error is not None:
                errors.append(error)
        if errors:
            index, error = min(errors, key=lambda e: e[0])
            label = labels[index] if labels else index
            error.add_note(f"in the decision of {label} (parallel batch of "
                           f"{size} items, schedule.py)")
            raise error

    def _decide_chunk(self, items, decide, chunk):
        """ Decides a chunk of items in a worker thread; returns the first
        (index, error), or None """
        for index in chunk:
            try:
                self._decide_item(items, decide, index)
            except BaseException as error:
                return index, error
        return None

    # ----------------------------------------------------- check_parallel
    #
    # mode "writes" (default): no copy, no second execution. During the
    # decision phase the schedule records (1) the attribute writes made by
    # the agent of an item on any other agent, on a space or on the
    # simulation (the __setattr__ of their classes is wrapped while the batch
    # is decided), (2) the in-place changes of the containers (list, dict,
    # set) of the spaces and of the simulation and their rebound attributes,
    # (3) the draws from the shared generators (random, np.random,
    # Simulation.random).
    #
    # mode "replay": decides the batch in the reversed order, restores the
    # state, decides it in the batch order and compares the two states.
    # Exact for models whose state is in the agents and spaces, but costly
    # (copy.deepcopy) and unsafe when other objects keep references to the
    # state of the agents.

    def _check_start(self, owners, targets):
        """ Starts the check of a batch; returns the context of _check_end """
        if self.check_mode == 'replay':
            return ('replay', self._snapshot(targets))
        tracked = [*getattr(self.model, 'agents', {}).values(),
                   *getattr(self.model, 'spaces', {}).values(), self.model]
        tracked_ids = {id(obj) for obj in tracked}
        found, lock, local = [], threading.Lock(), self._local

        def record(owner, obj, name):
            with lock:
                found.append(f"{_label(owner)} wrote {_label(obj)}.{name}")

        patched = []
        classes = {type(obj) for obj in tracked if not _is_mock(obj)}
        originals = {cls: cls.__setattr__ for cls in classes}
        for cls in classes:
            def tracking_setattr(obj, name, value, _original=originals[cls]):
                owner = getattr(local, 'owner', None)
                if owner is not None and obj is not owner and id(obj) in tracked_ids:
                    record(owner, obj, name)
                _original(obj, name, value)
            own = cls.__dict__.get('__setattr__')
            try:
                cls.__setattr__ = tracking_setattr
            except TypeError:
                continue
            patched.append((cls, own))
        shared = [obj for obj in (*getattr(self.model, 'spaces', {}).values(), self.model)
                  if hasattr(obj, '__dict__') and not _is_mock(obj)]
        return ('writes', (owners, found, patched,
                           [(obj, _fingerprint(obj)) for obj in shared],
                           _generators_state(self.model)))

    def _check_end(self, context, items, decide, targets):
        """ Ends the check of a batch: warns when the decisions depend on
        the order (mode "replay") or write the shared state ("writes") """
        mode, data = context
        if mode == 'replay':
            found = self._replay(items, decide, targets, data)
        else:
            owners, found, patched, fingerprints, generators = data
            self._unpatch(patched)
            for obj, fingerprint in fingerprints:
                found += [f"{_label(obj)}.{name} {change} in the decision phase"
                          for name, change in _changes(fingerprint, _fingerprint(obj))]
            found += [f"the decisions drew from the shared generator {name}"
                      for name in _generators_changed(generators,
                                                      _generators_state(self.model))]
        found = list(dict.fromkeys(found))
        if found:
            self.order_dependent.append((self.now, self.step, found))
            warnings.warn(f"EventSchedule {self.name}: the decisions of the batch at "
                          f"time {self.now} (step {self.step}) may depend on the order "
                          f"of the batch: {'; '.join(found[:10])}"
                          f"{' ...' if len(found) > 10 else ''}. The model does not "
                          "follow the two-phase contract (schedule.py)",
                          ParallelOrderWarning, stacklevel=2)

    @staticmethod
    def _unpatch(patched):
        for cls, own in patched:
            if own is None:
                del cls.__setattr__
            else:
                cls.__setattr__ = own

    def _check_abort(self, context):
        if context is not None and context[0] == 'writes':
            self._unpatch(context[1][2])

    def _snapshot(self, targets):
        """ replay: one copy of the state (__dict__) of all the targets (one
        deepcopy memo, so an object shared by two targets stays shared) and
        of the random generators """
        memo = {id(obj): obj for obj in (self, self.model, *targets,
                                         *getattr(self.model, 'agents', {}).values(),
                                         *getattr(self.model, 'spaces', {}).values())}
        with_state = [t for t in targets if hasattr(t, '__dict__')]
        states = copy.deepcopy([vars(t) for t in with_state], memo)
        return ({id(t): state for t, state in zip(with_state, states)},
                _generators_state(self.model))

    def _restore(self, targets, snapshot):
        states, generators = snapshot
        for target in targets:
            if id(target) in states:
                vars(target).clear()
                vars(target).update(states[id(target)])
        _set_generators_state(self.model, generators)

    def _replay(self, items, decide, targets, before):
        """ replay: the state after the decisions in the batch order (already
        made) is compared with the one in the reversed order """
        forward = self._snapshot(targets)
        restore_forward = self._snapshot(targets)
        buffers, deferred = self._item_buffers, self._item_deferred
        try:
            self._restore(targets, before)
            self._item_buffers = [[] for _ in buffers]
            self._item_deferred = [[] for _ in deferred]
            self.deciding = True
            for index in reversed(range(len(items))):
                self._decide_item(items, decide, index)
            backward = self._snapshot(targets)[0]
        finally:
            # the run goes on with the state of the batch order
            self._restore(targets, restore_forward)
            self._item_buffers, self._item_deferred = buffers, deferred
        return [_label(t) for t in targets if id(t) in forward[0]
                and not _same_state(forward[0][id(t)], backward[id(t)])]

    # ------------------------------------------------------------ batches

    def _pop_batch(self, time, priority):
        """ Pops the pending parallel events at (time, priority) """
        batch = []
        while True:
            self._drop_cancelled()
            if not self._queue:
                return batch
            top_time, top_priority, _, _, top_event = self._queue[0]
            if (top_time, top_priority) != (time, priority) \
                    or getattr(top_event, 'parallel', False) is not True:
                return batch
            heapq.heappop(self._queue)
            del self.events[top_event.event_id]
            batch.append(top_event)

    def _run_events_batch(self, batch):
        """ A batch of parallel events: their actions are the decisions; the
        commit(now) of their agents (once per agent) are the commits """
        batch = [an_event for an_event in batch if self._can_act(an_event)]
        agents = []
        for an_event in batch:
            agent = getattr(an_event, 'agent', None)
            if agent is not None and all(agent is not a for a in agents):
                agents.append(agent)
        commits = [functools.partial(agent.commit, self.now) for agent in agents
                   if callable(getattr(agent, 'commit', None))]
        labels = [_label(getattr(an_event, 'agent', None) or an_event)
                  for an_event in batch]
        targets = agents + list(getattr(self.model, 'spaces', {}).values())
        self._two_phase(batch, self._execute_event, commits, _call,
                        labels=labels, targets=targets,
                        owners=[getattr(an_event, 'agent', None) for an_event in batch])
        return len(batch)

    def _splits(self, agent):
        """ True when the schedule can call _dev_decide and _dev_commit of
        the agent separately (its class does not override dev_step);
        cached by class """
        cls = type(agent)
        splits = self._splits_by_class.get(cls)
        if splits is None:
            method = getattr(agent, '_splits_dev_step', None)
            splits = callable(method) and method() is True
            self._splits_by_class[cls] = splits
        return splits

    def _agents_two_phase(self, this_step):
        """ The agents tick as a two-phase batch. The agents whose class
        overrides dev_step run it whole, in the main thread (it observes) """
        agents = [agent for agent in self.model.mixed_agents()
                  if getattr(agent, 'dev_step', None) is not None]
        splits = [self._splits(agent) for agent in agents]

        def decide(index):
            if splits[index]:
                agents[index]._dev_decide(this_step)
            else:
                agents[index].dev_step(this_step)

        self._two_phase(range(len(agents)), decide,
                        [agent for agent, split in zip(agents, splits) if split],
                        lambda agent: agent._dev_commit(this_step),
                        labels=[_label(agent) for agent in agents],
                        serial_items=[i for i, split in enumerate(splits) if not split],
                        targets=agents + list(getattr(self.model, 'spaces', {}).values()),
                        owners=agents)

    def execute(self, scenario_name,
                step_unit,
                step_interval,
                no_of_steps,
                run_nr):
        """ Executes one run: the events until the horizon (no_of_steps) """
        if step_unit not in self.STEP_UNITS:
            raise Exception(step_unit,
                            "is not valid as step unity")
        if not step_interval > 0:
            raise ValueError(f"step_interval must be positive, not {step_interval} "
                             "(schedule.py)")
        if step_unit == 'step' and not float(step_interval).is_integer():
            raise ValueError(f"with step_unit 'step', step_interval must be a whole "
                             f"number, not {step_interval}; use step_unit 'time' "
                             "(schedule.py)")
        self.run_nr = run_nr
        self.scenario_name = scenario_name
        self.status = "Scenario: " + self.scenario_name + " Run nr.: " + str(self.run_nr)
        self.step_unit = step_unit
        self.step_interval = step_interval
        self.horizon = no_of_steps
        self.now = 0
        self.step = 0
        self.running = True
        self._checked_batches = 0
        try:
            if self.execution == 'threads':
                self._start_executor()
            if self.model is not None and no_of_steps > 0:
                self._start_run()
            self.run_until(no_of_steps)
        finally:
            # the events beyond the horizon do not go to the next run
            self.clear()
            self.deciding = False
            self._item_buffers, self._item_deferred = [[]], [[]]
            if self._executor is not None:
                self._executor.shutdown(wait=True, cancel_futures=True)
                self._executor = None
            self.now = 0
            self.running = False
            if self._progress is not None:
                self._progress.close()
                self._progress = None

    def _start_executor(self):
        """ The thread pool of the run (execution "threads") """
        self._executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=self.max_workers, thread_name_prefix=f"EcoSimpy-{self.name}")
        if not self._gil_reported:
            self._gil_reported = True
            gil = gil_enabled()
            print(f"EventSchedule {self.name}: execution 'threads' with "
                  f"{self.max_workers} workers; the GIL is "
                  f"{'enabled' if gil else 'disabled'}"
                  f"{' (the decisions in Python do not run at the same time)' if gil else ''}"
                  " (schedule.py)")

    def _start_run(self):
        """ Schedules the ticks and the sampling of the run and calls the
        on_start of the agents """
        if self.ticks or self.sampling:
            self._progress = tqdm(total=self._no_of_ticks(), desc=self.status)
        if self.ticks:
            self.schedule_event(self._tick_event(0, self._agents_tick,
                                                 self.AGENTS_TICK_PRIORITY))
            self.schedule_event(self._tick_event(0, self._spaces_tick,
                                                 self.SPACES_TICK_PRIORITY))
        if self.sampling:
            self.schedule_event(self._tick_event(0, self._sampling_tick,
                                                 self.SAMPLING_PRIORITY))
        for agent in list(getattr(self.model, 'agents', {}).values()):
            on_start = getattr(agent, 'on_start', None)
            if callable(on_start):
                on_start(self.now)

    # ------------------------------------------------------------ ticks

    def _tick_time(self, index):
        return index * self.step_interval

    def _no_of_ticks(self):
        return sum(1 for _ in itertools.takewhile(
            lambda index: self._tick_time(index) < self.horizon, itertools.count()))

    def _step_label(self, index):
        """ The step of tick index: its time (step_unit 'step') or index ('time') """
        if self.step_unit == 'time':
            return index
        return int(self._tick_time(index))

    def _step_of(self, time):
        """ The step of a time: the one of the last tick <= time """
        return self._step_label(math.floor(time / self.step_interval + 1e-9))

    def _tick_event(self, index, tick_action, priority):
        return Event(self._tick_time(index), tick_action, priority=priority,
                     args=(index,), tag=tick_action.__name__.strip('_'))

    def _next_tick(self, index, tick_action, priority):
        if self._tick_time(index + 1) < self.horizon:
            self.schedule_event(self._tick_event(index + 1, tick_action, priority))

    def _advance_progress(self):
        if self._progress is not None:
            self._progress.update()

    def _agents_tick(self, index):
        """ dev_step of every agent (random order), then the next agents tick """
        this_step = self.step = self._step_label(index)
        if self.execution == 'serial':
            for agent in self.model.mixed_agents():
                dev_step = getattr(agent, 'dev_step', None)
                if dev_step is not None:
                    dev_step(this_step)
        else:
            self._agents_two_phase(this_step)
        self._next_tick(index, self._agents_tick, self.AGENTS_TICK_PRIORITY)
        if not self.sampling:
            self._advance_progress()

    def _spaces_tick(self, index):
        """ dev_update of every space (random order), then the next spaces tick """
        this_step = self.step = self._step_label(index)
        for space in self.model.mixed_spaces():
            space.dev_update(this_step)
        self._next_tick(index, self._spaces_tick, self.SPACES_TICK_PRIORITY)

    def _sampling_tick(self, index):
        """ Observes the entities that the ticks do not observe, then the
        next sampling """
        this_step = self.step = self._step_label(index)
        for agent in list(getattr(self.model, 'agents', {}).values()):
            if not self.ticks or getattr(agent, 'sampled_observation', False) is True:
                self._inform_observers(agent, this_step)
        if not self.ticks:
            for space in list(getattr(self.model, 'spaces', {}).values()):
                self._inform_observers(space, this_step)
        self._next_tick(index, self._sampling_tick, self.SAMPLING_PRIORITY)
        self._advance_progress()

    @staticmethod
    def _inform_observers(entity, this_step):
        inform_observers = getattr(entity, 'inform_observers', None)
        if inform_observers is not None:
            entity.my_step = this_step
            inform_observers()

    def get_step(self):
        """ Returns the step (tick) of the schedule """
        return self.step


class MixedSchedule(Schedule):
    """ A mixed schedule for random execution"""
    def __init__(self, name, model, **params):
        """ Mixed schedule initialization """
        super().__init__(name, model, **params)
        self.run_nr = " "
        self.step = 0

    def get_step(self):
        """ Returns the step of the schedule """
        return self.step

    def execute(self, scenario_name,
                step_unit,
                step_interval,
                no_of_steps,
                run_nr):
        """ Executes the Mixed Schedule """
        self.run_nr = run_nr
        self.scenario_name = scenario_name
        self.status = "Scenario: " + self.scenario_name + " Run nr.: " + str(self.run_nr)
        if step_unit == 'step':
            for this_step in trange(0, no_of_steps, step_interval, desc=self.status):
                self.step = this_step
                for agent in self.model.mixed_agents():
                    agent.dev_step(this_step)
                for space in self.model.mixed_spaces():
                    space.dev_update(this_step)
        else:
            raise Exception(step_unit,
                            "is not valid as step unity")



"""
Schedule Creation

The schedule is created using dependency injection
The definition of the schedule that will be used in the simulation is in the json file

"""


class ScheduleCreator(object):
    """ Schedule Generator - Schedule Implemented Subclass must be used

    The keys of the schedule definition besides schedule_type and
    schedule_name are passed to the schedule class as keyword arguments.
    """
    def __init__(self, model, schedule_def):
        self.model = model
        # Accepts the old list of schedules or the new dict {name: schedule}
        for schedule_name, schedule in normalize_schedule(schedule_def).items():
            self.schedule_type = schedule['schedule_type']
            self.schedule_name = schedule_name
            self.schedule_model = self.model
            self.schedule_params = {key: value for key, value in schedule.items()
                                    if key not in ('schedule_type', 'schedule_name')}
            try:
                a_schedule = self.schedule_type
                self.schedule_class = eval(a_schedule)
            except NameError:
                print("class ", self.schedule_type, " is not defined")
            try:
                self.new_schedule = self.schedule_class(self.schedule_name,
                                                        self.schedule_model,
                                                        **self.schedule_params)
            except NameError:
                print("Class Schedule does not know ", self.schedule_class)
            self.provided_schedule = self.new_schedule


class ParallelOrderWarning(RuntimeWarning):
    """ check_parallel: the decisions of a batch depend on its order """


def gil_enabled():
    """ True when the GIL of the interpreter is enabled """
    is_gil_enabled = getattr(sys, '_is_gil_enabled', None)
    return True if is_gil_enabled is None else bool(is_gil_enabled())


def _call(function):
    return function()


def _positive_int(value, name):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive int, not {value!r} (schedule.py)")
    return value


def _chunks(indexes, how_many):
    """ indexes split in how_many contiguous chunks (at most), in order """
    how_many = max(1, min(how_many, len(indexes)))
    size, extra = divmod(len(indexes), how_many)
    chunks, start = [], 0
    for chunk in range(how_many):
        end = start + size + (1 if chunk < extra else 0)
        chunks.append(indexes[start:end])
        start = end
    return [chunk for chunk in chunks if chunk]


def _label(entity):
    """ The name of an entity for the messages """
    return str(getattr(entity, 'name', None) or getattr(entity, 'tag', None) or entity)


def _is_mock(obj):
    return type(obj).__module__.startswith('unittest.mock')


_CONTAINERS = (list, dict, set, bytearray)


def _fingerprint(obj):
    """ check "writes": the attributes of an object (identity, and length of
    the containers) """
    return {name: (value, len(value) if isinstance(value, _CONTAINERS) else None)
            for name, value in vars(obj).items()}


def _changes(before, after):
    """ check "writes": [(attribute, change)] between two fingerprints """
    changes = []
    for name in before.keys() | after.keys():
        if name not in after:
            changes.append((name, "was deleted"))
        elif name not in before:
            changes.append((name, "was created"))
        else:
            (old, old_len), (new, new_len) = before[name], after[name]
            if old is not new:
                try:
                    same = (not isinstance(old, _CONTAINERS)
                            and type(old) is type(new) and bool(old == new))
                except Exception:
                    same = False
                if not same:
                    changes.append((name, "was set"))
            elif old_len != new_len:
                changes.append((name, "changed in place"))
    return sorted(changes)


def _generators_state(model):
    model_random = getattr(model, 'random', None)
    return (random.getstate(), np.random.get_state(),
            model_random.getstate() if isinstance(model_random, random.Random) else None)


def _set_generators_state(model, state):
    random_state, np_state, model_state = state
    random.setstate(random_state)
    np.random.set_state(np_state)
    if model_state is not None:
        model.random.setstate(model_state)


def _generators_changed(before, after):
    names = []
    if before[0] != after[0]:
        names.append("random")
    if not (before[1][2:] == after[1][2:] and np.array_equal(before[1][1], after[1][1])):
        names.append("np.random")
    if before[2] != after[2]:
        names.append("Simulation.random")
    return names


def _same_state(first, second, _seen=None):
    """ True when two copies of a state are equal (dicts, lists, numpy
    arrays and generators, objects by their __dict__); cycles are followed
    once """
    if first is second:
        return True
    if type(first) is not type(second):
        return False
    if _seen is None:
        _seen = set()
    pair = (id(first), id(second))
    if pair in _seen:
        return True
    _seen.add(pair)
    if isinstance(first, dict):
        return (first.keys() == second.keys()
                and all(_same_state(first[k], second[k], _seen) for k in first))
    if isinstance(first, (list, tuple)):
        return (len(first) == len(second)
                and all(_same_state(a, b, _seen) for a, b in zip(first, second)))
    if isinstance(first, np.ndarray):
        return first.shape == second.shape and np.array_equal(first, second,
                                                              equal_nan=first.dtype.kind in 'fc')
    if isinstance(first, np.random.Generator):
        return _same_state(first.bit_generator.state, second.bit_generator.state, _seen)
    if isinstance(first, float) and first != first:
        return second != second
    if hasattr(first, '__dict__'):
        # by the attributes (with the cycles control), not by ==, which may
        # recurse without it (dataclasses, SimpleNamespace)
        return _same_state(vars(first), vars(second), _seen)
    try:
        equal = first == second
        return bool(equal) if isinstance(equal, (bool, np.bool_)) else False
    except Exception:
        return False


def deferred(simulation, action, *args):
    """ When the schedule of the simulation is in the decision phase of a
    batch, defers action(*args) to the end of the batch and returns True;
    otherwise returns False (the caller acts now). Used by the structural
    changes (enter_simulation, exit_simulation, set_dead, Space.enter,
    Space.exit). """
    schedule = getattr(simulation, 'schedule', None)
    if getattr(schedule, 'deciding', False) is True:
        schedule.defer(action, *args)
        return True
    return False
