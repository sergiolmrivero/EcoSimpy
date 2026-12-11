#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Definition of the class Scenario
"""
import datetime as dt
import concurrent.futures
import numpy as np

from EcoSimpy import agent

from .entityVars import EntityVar, EntityVarsCreator
from .scenarioFormat import (normalize_parameters, normalize_entities_init,
                             normalize_scenarios)



class Scenario(object):
    """
    Class that contains the definitions of a scenario.
    
    Manages scenario execution, parameters, variables, and agent initialization.
    """
    def __init__(self, simulation, name,
                 parameters, variables, agents_init, spaces_init):
        """Initialize a Scenario (with json definitions) """
        self.simulation = simulation
        self.name = name
        # Accepts both the old (lists) and the new (dicts) scenario format
        self.parameters = normalize_parameters(parameters)
        self.variables = normalize_entities_init(variables)
        self.agents_init = normalize_entities_init(agents_init)
        self.spaces_init = normalize_entities_init(spaces_init)

        # Parameters are initialized dynamically from the scenario definition.
        # Declare commonly used parameters here so static type checkers know
        # that they are Scenario attributes.
        self.no_of_runs: int = 1
        self.reset_each_run: bool = False
        # with reset_each_run, also initialize the spaces variables at each run
        self.reset_spaces_each_run: bool = False
        self.step_unit: str = "step"
        self.step_interval: float = 1
        self.no_of_steps: int = 10

        self.agents_vars_generator = EntityVarsCreator(self.name,
                                                self.simulation,
                                                self,
                                                self.agents_init
                                                )

        self.spaces_vars_generator = EntityVarsCreator(self.name,
                                                       self.simulation,
                                                       self,
                                                       self.spaces_init
                                                       )

        self.scenario_vars = {}




        self.initialize_parameters()
        self.create_variables(self.variables)
        self.initialize_variables()




    def initialize_parameters(self): 
        """
        Initialize scenario parameters
        The scenario parameters come from the json scenario definition
        """
        for param_name, param_value in self.parameters.items():
            self.__setattr__(param_name, param_value)


    def create_variables(self, variables):
        """
        Initialize scenario variables
        The scenario variables come from the yaml scenario definition
        """
        for scenario, scenario_vars in normalize_entities_init(variables).items():
            for var_name, scenario_var in scenario_vars.items():
                self.scenario_vars[var_name] = EntityVar(
                                                        var_name,
                                                        scenario_var.get('var_type', 'deterministic'),
                                                        scenario_var.get('var_dist'),
                                                        scenario_var.get('var_value')
                                                )

    def initialize_variables(self):
        """
        Initialize the scenario variables
        The scenario variables come from the yaml scenario definition
        """
        for var_name, var in self.scenario_vars.items():
            var_value = var.generate_value()
            self.__setattr__(var_name, var_value)

    

    def initialize_schedule(self):
        """ Initialize the schedule depending on type of schedule """
        self.schedule = self.simulation.schedule

    def execute_scenario(self):
        """
        Execute the scenario
        The simulation executes an pre-scenario and a post-scenario
        for each scenario
        """
        # yappi.start() # init profiling
        self.pre_scenario()
        for run_nr in range(self.no_of_runs):
            self.execute_run(run_nr)
        self.post_scenario()

    def execute_run(self, run_nr):
        """
        Execute one run of the scenario: the random generators of the
        simulation get the seed of the run (when the simulation has a seed),
        the agents (and spaces) are initialized if reset_each_run is true,
        and the schedule runs.
        """
        self._seed(run_nr)
        if self.reset_each_run:
            self.pre_run()
        self.run(run_nr)

    def _seed(self, run_nr=None):
        """ Seeds the generators for the scenario (run_nr None) or a run """
        seed_run = getattr(self.simulation, 'seed_run', None)
        if callable(seed_run):
            seed_run(self.name, run_nr)

    def pre_scenario(self):
        """ Initializes the scenario parameters, 
        variable, schedule, agents vars etc. """
        self._seed()
        self.initialize_parameters()
        self.initialize_variables()
        self.initialize_schedule()
        self.initialize_spaces()
        self.initialize_agents()

    def pre_run(self):
        """ Initializes the agents variables (and, if reset_spaces_each_run
            is true, the spaces variables) at the start of a run, in the order
        of pre_scenario (spaces first)
        """
        if self.reset_spaces_each_run:
            self.initialize_spaces()
        self.initialize_agents()
            
    def run(self, run_nr):
        """
        Execute a single run of the scenario by executing the schedule.
        
        Args:
            run_nr: The run number to execute
        """
        # Needs to change to be generic and depedent on the type of scheduling
        self.schedule.execute(self.name,
                              self.step_unit,
                              self.step_interval,
                              self.no_of_steps,
                              run_nr)

    def run_threaded(self, run_nr):
        """
        Execute a single run of the scenario using a thread executor.
        
        Args:
            run_nr: The run number to execute
        """
        # Needs to change to be generic and depedent on the type of scheduling
        with concurrent.futures.ThreadPoolExecutor() as executor:
            executor.submit(self.schedule.execute,
                            self.name,
                            self.step_unit,
                            self.step_interval,
                            self.no_of_steps,
                            run_nr)

    def post_scenario(self):
        """
        In post scenario, the  observation dataframe is saved
        """
        # TODO: Review observer dataframe writing methods (big dataframe consume ram)
        #for observer_name, observer in self.simulation.agent_observers.items():
        #    observer.create_dataframe()
        #    self.now = dt.datetime.now().isoformat(timespec='minutes')
        #    self.filename = "_".join([self.simulation.name,
        #                             observer_name,
        #                              self.now, '.csv'])
        #    observer.save_dataframe(self.filename)



    ### Agents and Agent Variables Initialization
    
    def initialize_agents(self):
        """Initialize the agents """
        self.agents_vars = self.agents_vars_generator.initialize_entities_vars(self.simulation.agents_by_type)
        
        for agent_type, agent_vars in self.agents_vars.items():
            for agent in self.simulation.agents_of_type(agent_type).values():
                agent.set_active_scenario(self)
                self.init_an_agent_vars(agent, agent_vars)

    def initialize_one_agent_vars(self, agent):
        """ Initialize the vars of one agent """
        agent_vars = self.agents_vars.get(agent.type)
        self.init_an_agent_vars(agent, agent_vars)
        agent.set_active_scenario(self)

    def initialize_one_var(self, var_name, agent_type, agent):
        """ Initialize the vars of one agent """
        agent_var = self.agents_vars.get(agent_type, {}).get(var_name)
        if agent_var:
            var_value = agent_var.generate_value()
            agent.create_var(agent_var.name, var_value)

    def init_an_agent_vars(self, agent, agent_vars):
        """ Initialize the vars of one agent """
        for var_name, var in agent_vars.items():
            var_value = var.generate_value()
            agent.create_var(var.name, var_value)   


    ### Spaces and Space Variables Initialization

    def initialize_spaces(self):
        """Initialize the spaces variables (spaces_init in scenarios.json).

        A spaces_init entry may be keyed by the space name or by the space
        type (class); the name has precedence.
        """
        spaces = self.simulation.spaces
        spaces_ids = {**{space.type: space for space in spaces.values()}, **spaces}
        self.spaces_vars = self.spaces_vars_generator.initialize_entities_vars(spaces_ids)

        for space in spaces.values():
            space_vars = self.vars_of_space(space)
            if space_vars:
                self.init_a_space_vars(space, space_vars)

    def vars_of_space(self, space):
        """ Returns the variables of a space, by its name or by its type """
        if space.name in self.spaces_vars:
            return self.spaces_vars[space.name]
        return self.spaces_vars.get(space.type, {})

    def initialize_one_space_vars(self, space):
        """ Initialize the vars of one space """
        self.init_a_space_vars(space, self.vars_of_space(space))

    def initialize_one_space_var(self, var_name, space_name, space):
        """ Initialize the vars of one space """
        space_var = self.spaces_vars.get(space_name, self.vars_of_space(space)).get(var_name)
        if space_var:
            var_value = space_var.generate_value()
            space.create_var(space_var.name, var_value)

    def init_a_space_vars(self, space, space_vars):
        """ Initialize the vars of one space """
        for var_name, var in space_vars.items():
            var_value = var.generate_value()
            space.create_var(var.name, var_value)


    
    def get_scenario_variable(self, var_name):
        """ Returns a dict with the scenario variables and their values """
        if hasattr(self, var_name):
            return getattr(self, var_name)
        else:
            print(f"There is no variable called {var_name} in this scenario (scenario.py)")   



"""
Scenario Creation

The Scenarios are created using dependency injection
The definition of the Scenarios that will be used in 
the simulation are in the json file
"""

class ScenarioCreator(object):
    """ Scenario Generator - Scenario Implemented Subclass must be used """
    def __init__(self, simulation, scenarios_def):
        self.scenarios = dict()
        self.simulation = simulation
        # Accepts the old list of scenarios or the new dict {name: scenario}
        for scenario_name, scenario_def in normalize_scenarios(scenarios_def).items():
            self.scenario_type = scenario_def['scenario_type']
            self.scenario_name = scenario_name
            self.scenario_parameters = scenario_def['scenario_parameters']
            self.scenario_variables = scenario_def['scenario_variables']
            self.agents_init = scenario_def['agents_init']
            self.spaces_init = scenario_def['spaces_init']
            try:
                a_scenario = self.scenario_type
                self.scenario_class = eval(a_scenario)
                self.new_scenario = self.scenario_class(self.simulation,
                                                        self.scenario_name,
                                                        self.scenario_parameters,
                                                        self.scenario_variables,
                                                        self.agents_init,
                                                        self.spaces_init)            
                self.scenarios[self.scenario_name] = self.new_scenario
            except NameError:
                print("Class does not know ", self.scenario_name, " (scenario.py)")
