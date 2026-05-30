# -*- coding: utf-8 -*-
"""
Definition of the class Observer
"""

import datetime as dt

import pandas as pd


class Observer(object):
    """
    The observer classs - This class observe the agents and collects data
    """

    def __init__(self, name, simulation, entity_class, agent_vars, path_to_results):
        """ Initialize the observer class """
        self.name = name
        self.simulation = simulation
        self.schedule = simulation.schedule
        self.observable_entity = entity_class
        self.agent_observables = {}
        self.agent_observation = {}
        self.observables_keys = {}
        self.observation_keys = {}
        self.obs_no = 0
        self.filename = None
        self.add_observables_keys()
        self.observation = None
        self.agent_vars = agent_vars
        self.define_observable_vars()
        self.observables = None
        self.create_observables()
        self.path_to_results = path_to_results
        self.first = True

    def define_observable_entity(self, entity_class):
        """ Defines the type of agent that will be observed by this observer """
        if entity_class not in dir(self.simulation):
            raise ValueError('{entity_class} not defined in the current scope (observer.py)')
        self.observable_entity = entity_class

    def add_observables_keys(self):
        """
        Add general observable variables from the agent (simulation, scenario, run, step, time, agent_name)
        """
        self.observables_keys = {'simulation': [self.simulation.name],
                                 'observer':[self.name],
                                 'scenario': [self.schedule.scenario_name],
                                 'run': [0],
                                 'step': [0],
                                 'time': [dt.datetime.now().isoformat(timespec='minutes')],
                                 'agent_name': [' ']}

    def update_observation_keys(self):
        """ Updates the general observable variables at each observation (step) """
        self.observation_keys['simulation'] = self.simulation.name
        self.observation_keys['observer'] = self.name
        self.observation_keys['scenario'] = self.schedule.scenario_name
        self.observation_keys['run'] = self.schedule.run_nr
        self.observation_keys['step'] = self.step
        self.observation_keys['time'] = dt.datetime.now().isoformat(timespec='minutes')

    def define_observable_vars(self):
        """ Define the variables that observe will update in the observation (defined in the yaml file) """
        if self.observable_entity is not None:
            for var in self.agent_vars:
                self.agent_observables[var] = [0]
                self.agent_observation[var] = " "
        else:
            raise ValueError('{observable_entity} not defined (observer.py)')

    def basic_observation(self, agent):
        """ Observer the agent variables """
        ## Needs update  to observe one agent.
        self.observation = None
        #agents_to_observe = self.simulation.agents_of_type(self.observable_entity)
        self.update_observation_keys()
        self.observation_keys['agent_name'] = agent.name
        for agent_var_name in self.agent_observables.keys():
            self.agent_observation[agent_var_name] = getattr(agent, agent_var_name)
        self.observation = {**self.observation_keys, **self.agent_observation}
        if self.first:
            self.set_observation()
            self.first = False
        else:
            self.append_observation()

    def create_observables(self):
        """ Create the dictionary of observable variables (for the observation file) """
        self.observables = {**self.observables_keys, **self.agent_observables}

    def append_observation(self):
        """ Append an observation in the observables dictionary """
        for var, value in self.observables.items():
            value.append(self.observation[var])
    
    def set_observation(self):
        """ Set an observation in the observables dictionary """
        for var, value in self.observables.items():
            value[0] = self.observation[var]


    def create_dataframe(self):
        self.observations = pd.DataFrame(self.observables)

    def save_dataframe(self, df_name):
        """  Create a dataframe to update the observations """
        self.filename = self.path_to_results + df_name
        self.observations.to_csv(self.filename, index_label='index_no')

    def observe(self, step, agent):
        """ Observe the variables """
        self.step = step
        self.basic_observation(agent)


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
        self.observers_by_agent = {}

        for observer in observer_def:
            self.observer_type = observer['observer_type']
            self.observer_name = observer['observer_name']
            self.observer_agent = observer['observer_agent']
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
                                            self.path_to_results)
                self.observers[self.observer_name] = self.new_observer
                if self.observer_agent not in self.observers_by_agent:
                    self.observers_by_agent[self.observer_agent] = {}
                self.observers_by_agent[self.observer_agent][self.observer_name] = self.new_observer
            except NameError:
                print("Class ", self.observer_type, " does not know ", self.observer_class)

