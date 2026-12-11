# -*- coding: utf-8 -*-
"""
Definition of the class Observer

The observations are written to a parquet file while the simulation runs:
the observer keeps only a buffer of rows in memory (column lists) and writes
it as a row group when it reaches flush_rows. In the file, repeated text
columns (simulation, observer, scenario, time, agent/space name, agent
role) are
dictionary encoded and everything is compressed (zstd), so the file is
small and fast to write.
"""

import datetime as dt
import os

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .modelFormat import DEFAULT_ROLE


class Observer(object):
    """
    The observer classs - This class observe the agents (or the spaces)
    and collects data.

    entity_kind is 'agent' (observes the agents of the type entity_class
    with the role entity_role, the observation file has the agent_name and
    agent_role columns)
    or 'space' (observes the space named entity_class, the observation file
    has a space_name column; entity_role is not used).

    The observations go to path_to_results/<simulation>_<observer>_<time>.parquet
    (self.filename). Call close() at the end of the simulation to write the
    rows still in the buffer and close the file.
    """

    ENTITY_KINDS = ('agent', 'space')
    DEFAULT_FLUSH_ROWS = 100_000
    COMPRESSION = 'zstd'

    def __init__(self, name, simulation, entity_class, agent_vars, path_to_results,
                 entity_kind='agent', flush_rows=None, entity_role=None):
        """ Initialize the observer class """
        if entity_kind not in self.ENTITY_KINDS:
            raise ValueError(f"entity_kind must be one of {self.ENTITY_KINDS} (observer.py)")
        self.name = name
        self.simulation = simulation
        self.schedule = simulation.schedule
        self.observable_entity = entity_class
        self.entity_kind = entity_kind
        # the role of the observed agents (None for space observers)
        self.observable_role = ((entity_role or DEFAULT_ROLE)
                                if entity_kind == 'agent' else None)
        self.entity_name_key = entity_kind + '_name'
        self.agent_vars = list(agent_vars)
        self.path_to_results = path_to_results
        self.flush_rows = int(flush_rows or self.DEFAULT_FLUSH_ROWS)

        # the schedules of the event-driven simulation (EventSchedule) also
        # give the simulation time (now) of the observation: column sim_time
        self.has_sim_time = getattr(self.schedule, 'has_sim_time', False) is True
        self.keys_columns = ['simulation', 'observer', 'scenario', 'run', 'step']
        if self.has_sim_time:
            self.keys_columns.append('sim_time')
        self.keys_columns += ['time', self.entity_name_key]
        if entity_kind == 'agent':
            self.keys_columns.append('agent_role')
        self.columns = self.keys_columns + self.agent_vars
        self.buffer = {column: [] for column in self.columns}
        self.buffered_rows = 0
        self.obs_no = 0
        self.step = 0
        self._time_step = None
        self._time = None

        now = dt.datetime.now().isoformat(timespec='minutes').replace(":", "_")
        self.filename = os.path.join(path_to_results,
                                     f"{simulation.name}_{name}_{now}.parquet")
        self.writer = None
        self.schema = None
        self.closed = False
        self.observations = None

    def define_observable_entity(self, entity_class):
        """ Defines the type of agent that will be observed by this observer """
        if entity_class not in dir(self.simulation):
            raise ValueError('{entity_class} not defined in the current scope (observer.py)')
        self.observable_entity = entity_class

    def observation_time(self):
        """ Wall-clock time of the observation, computed once per step """
        if self._time_step != self.step:
            self._time_step = self.step
            self._time = dt.datetime.now().isoformat(timespec='minutes')
        return self._time

    def basic_observation(self, entity):
        """ Observe the variables of an entity (agent or space) """
        buffer = self.buffer
        buffer['simulation'].append(self.simulation.name)
        buffer['observer'].append(self.name)
        buffer['scenario'].append(self.schedule.scenario_name)
        buffer['run'].append(self.schedule.run_nr)
        buffer['step'].append(self.step)
        if self.has_sim_time:
            buffer['sim_time'].append(float(self.schedule.now))
        buffer['time'].append(self.observation_time())
        buffer[self.entity_name_key].append(entity.name)
        if self.entity_kind == 'agent':
            buffer['agent_role'].append(getattr(entity, 'role', self.observable_role))
        for var_name in self.agent_vars:
            # a variable not (yet) created in the entity is recorded as null
            buffer[var_name].append(getattr(entity, var_name, None))
        self.buffered_rows += 1
        self.obs_no += 1
        if self.buffered_rows >= self.flush_rows:
            self.flush()

    def observe(self, step, entity):
        """ Observe the variables of an agent or of a space """
        self.step = step
        self.basic_observation(entity)

    # ---------------------------------------------------------------- file

    def _column_array(self, column, values):
        """ Builds the arrow array of one column of the buffer """
        if column in self.keys_columns and column not in ('run', 'step', 'sim_time'):
            return pa.array(values, type=pa.string())
        array = pa.array(values, from_pandas=True)
        if pa.types.is_null(array.type) or pa.types.is_integer(array.type) \
                or pa.types.is_floating(array.type):
            if column in ('run', 'step'):
                return array.cast(pa.int64())
            # numeric variables are stored as float64, so a variable that is
            # an int (or null) in one block and a float in another keeps one type
            return array.cast(pa.float64())
        if pa.types.is_string(array.type) or pa.types.is_large_string(array.type):
            return array.cast(pa.string())
        return array

    def _buffer_table(self):
        """ Arrow table with the rows in the buffer """
        arrays = [self._column_array(column, self.buffer[column]) for column in self.columns]
        return pa.Table.from_arrays(arrays, names=self.columns)

    def flush(self):
        """ Writes the rows in the buffer to the parquet file and empties it """
        if self.buffered_rows == 0:
            return
        if self.closed:
            raise RuntimeError(f"Observer {self.name} is closed; its file is {self.filename}")
        table = self._buffer_table()
        if self.writer is None:
            self.schema = table.schema
            self.writer = pq.ParquetWriter(self.filename, self.schema,
                                           compression=self.COMPRESSION)
        elif table.schema != self.schema:
            try:
                table = table.cast(self.schema)
            except (pa.ArrowInvalid, pa.ArrowNotImplementedError, pa.ArrowTypeError) as error:
                raise TypeError(f"Observer {self.name}: the observed variables changed type "
                                f"between blocks ({error}) (observer.py)") from error
        self.writer.write_table(table)
        self.buffer = {column: [] for column in self.columns}
        self.buffered_rows = 0

    def append_file(self, filename):
        """ Appends the rows of a parquet file of an observer of the same
        model (e.g. of a run executed in another process) to this observer's
        file, after the rows already observed. Returns the number of rows """
        self.flush()
        if self.closed:
            raise RuntimeError(f"Observer {self.name} is closed; its file is {self.filename}")
        table = pq.read_table(filename)
        if self.writer is None:
            self.schema = table.schema
            self.writer = pq.ParquetWriter(self.filename, self.schema,
                                           compression=self.COMPRESSION)
        elif table.schema != self.schema:
            try:
                table = table.cast(self.schema)
            except (pa.ArrowInvalid, pa.ArrowNotImplementedError, pa.ArrowTypeError) as error:
                raise TypeError(f"Observer {self.name}: the file {filename} has other "
                                f"types ({error}) (observer.py)") from error
        self.writer.write_table(table)
        self.obs_no += table.num_rows
        return table.num_rows

    def close(self):
        """ Writes the remaining rows and closes the parquet file.
        Returns the file name (None if nothing was observed) """
        if self.closed:
            return self.filename if self.writer is not None else None
        self.flush()
        self.closed = True
        if self.writer is None:
            return None
        self.writer.close()
        return self.filename

    # ------------------------------------------------ compatibility methods

    def save_dataframe(self, df_name=None):
        """ Closes the observation file (the data is already saved).
        df_name is kept for compatibility and is not used """
        return self.close()

    def create_dataframe(self):
        """ Returns (and keeps in self.observations) a pandas DataFrame with the
        observations. It reads the whole file into memory: use it only for
        small results; prefer pandas.read_parquet(observer.filename, columns=...) """
        self.close()
        if self.writer is None:
            self.observations = pd.DataFrame(columns=self.columns)
        else:
            self.observations = pd.read_parquet(self.filename)
        return self.observations


"""
Definition of the class Observer
Inspired on datacollection.py from mesa abm
https://mesa.readthedocs.io/en/master/
"""


class ObserverCreator(object):
    """ Observer Generator - Observer Implemented Subclass must be used"""
    def __init__(self, simulation, observer_def, path_to_results):
        self.simulation = simulation
        self.path_to_results = path_to_results
        self.observers = {}
        self.observers_by_agent = {}   # {agent_type: {observer_name: observer}}
        self.observers_by_role = {}    # {agent_type: {agent_role: {observer_name: observer}}}
        self.observers_by_space = {}
        self.agent_observers = {}
        self.space_observers = {}

        for observer in observer_def:
            self.observer_type = observer['observer_type']
            self.observer_name = observer['observer_name']
            # 'observer_space' defines a space observer, 'observer_agent' an agent
            # observer (of the agents with role 'observer_role', default role if absent)
            if 'observer_space' in observer:
                self.entity_kind = 'space'
                self.observer_agent = observer['observer_space']
                self.observer_role = None
            else:
                self.entity_kind = 'agent'
                self.observer_agent = observer['observer_agent']
                self.observer_role = observer.get('observer_role') or DEFAULT_ROLE
            self.observable_vars = observer['observable_vars']

            self.observer_simulation = self.simulation

            try:
                an_observer = self.observer_type
                self.observer_class = eval(an_observer)
            except NameError:
                print("class ", self.observer_type, " is not defined")
            try:
                self.new_observer = self.observer_class(self.observer_name,
                                            self.observer_simulation,
                                            self.observer_agent,
                                            self.observable_vars,
                                            self.path_to_results,
                                            self.entity_kind,
                                            entity_role=self.observer_role)
                self.observers[self.observer_name] = self.new_observer
                if self.entity_kind == 'space':
                    by_entity, by_kind = self.observers_by_space, self.space_observers
                else:
                    by_entity, by_kind = self.observers_by_agent, self.agent_observers
                by_kind[self.observer_name] = self.new_observer
                by_entity.setdefault(self.observer_agent, {})[self.observer_name] = self.new_observer
                if self.entity_kind == 'agent':
                    (self.observers_by_role.setdefault(self.observer_agent, {})
                                           .setdefault(self.observer_role, {})
                     )[self.observer_name] = self.new_observer
            except NameError:
                print("Class ", self.observer_type, " does not know ", self.observer_class)

