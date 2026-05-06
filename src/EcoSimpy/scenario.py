#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Definition of the class Scenario
"""
import datetime as dt
import concurrent.futures
import numpy as np

from .agentVars import AgentVarsCreator


class Scenario(object):
    """
    Class that contains the definitions of a scenario.
    
    Manages scenario execution, parameters, variables, and agent initialization.
    """
    def __init__(self, simulation, name,
                 parameters, variables, agents_init):
        """Initialize a Scenario (with yaml definitions) """
        self.simulation = simulation
        self.name = name
        self.parameters = parameters
        self.variables = variables
        self.agents_init = agents_init
        
        self.initialize_parameters()
        self.initialize_variables()

        self.vars_generator = AgentVarsCreator(self.name,
                                         self.simulation,
                                         self,
                                         self.agents_init)
        

    def initialize_parameters(self):
        """
        Initialize the scenario parameters
        The parameters (names and values) 
        come from scenario json definition
        """
        for parameter in self.parameters:
            self.parameter_name = parameter['parameter_name']
            self.parameter_value = parameter['parameter_value']
            setattr(self, self.parameter_name, self.parameter_value)

    def initialize_variables(self):
        """
        Initialize scenario variables
        The scenario variables come from the yaml scenario definition
        """
        for variable in self.variables:
            self.variable_name = variable['var_name']
            self.variable_value = variable['var_init_value']
            setattr(self, self.variable_name, self.variable_value)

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
            if self.reset_each_run:
                self.pre_run()
            self.run(run_nr)
        self.post_scenario()

    def pre_scenario(self):
        """ Initializes the scenario parameters, 
        variable, schedule, agents vars etc. """
        #print(f"Initializing scenario {self.name} wwith parameters {self.parameters} and variables {self.variables} (scenario.py)")
        self.initialize_parameters()
        self.initialize_variables()
        self.initialize_schedule()
        self.initialize_agents()

    def pre_run(self):
        """ Initializes the scenario parameters, 
            variable, schedule, agents vars etc. 
        """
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
    
    def initialize_agents(self):
        """Initialize the agents """
        
        self.agents_vars = self.vars_generator.initialize_agents_vars()
        for agent_type, agent_vars in self.agents_vars.items():
            for agent  in self.simulation.agents_of_type(agent_type).values():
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
        for scenario_def in scenarios_def:
            self.scenario_type = scenario_def['scenario_type']
            self.scenario_name = scenario_def['scenario_name']
            self.scenario_parameters = scenario_def['scenario_parameters']
            self.scenario_variables = scenario_def['scenario_variables']
            self.agents_init = scenario_def['agents_init']
            try:
                a_scenario = self.scenario_type
                self.scenario_class = eval(a_scenario)
                self.new_scenario = self.scenario_class(self.simulation,
                                                        self.scenario_name,
                                                        self.scenario_parameters,
                                                        self.scenario_variables,
                                                        self.agents_init)            
                self.scenarios[self.scenario_name] = self.new_scenario
            except NameError:
                print("Class does not know ", self.scenario_name, " (scenario.py)")
