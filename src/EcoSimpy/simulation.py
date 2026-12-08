# -*- coding: utf-8 -*-

"""
Simulation Class (This implements a batch simulation)

"""

import os
import json
import sys
import random as rnd
import datetime as dt
import time

from .schedule import ScheduleCreator
from .scenario import ScenarioCreator
from .modelFormat import (normalize_model_defs, normalize_agents,
                          normalize_spaces)
from .scenarioFormat import (normalize_scenarios_defs, normalize_scenarios,
                             normalize_vars)
from .agent import AgentPopulationCreator
from .space import SpaceCreator
from .observer import ObserverCreator
from EcoSimpy import agent



class Simulation(object):
    """
    Simulation class that implements a batch simulation framework.
    
    This class manages the complete lifecycle of simulations, including:
    - Initialization from configuration files (config.json, model.json, scenarios.json)
    - Creation and management of agents, spaces, schedules, and observers
    - Execution of simulation runs with multiple scenarios
    - Data collection and output
    
    The Simulation class uses a factory pattern to create simulation components
    and supports cross-platform compatibility (Windows and Unix-like systems).
    
    Attributes:
        simulation_config (dict): Configuration loaded from config.json
        json_model_defs (dict): Model definitions loaded from model.json
        json_scenarios_defs (dict): Scenario definitions loaded from scenarios.json
        path_to_app (str): Path to the application directory
        path_to_simulation (str): Path to simulation models directory
        path_to_scenarios (str): Path to scenarios directory
        path_to_runs (str): Path to output runs directory
        agents (dict): Dictionary of active agents in the simulation
        agents_by_type (dict): Dictionary of agents organized by type
        spaces (dict): Dictionary of space objects in the simulation
        schedule (Schedule): The simulation schedule
        scenarios (dict): Dictionary of scenario objects
        agent_observers (dict): Dictionary of observer objects
        seed (float): Random seed for reproducibility
        random (Random): Random number generator instance
    """
 
    def __init__(self, 
                 app_dir, 
                 config_file="config.json", 
                 model_file="model.json", 
                 scenarios_file="scenarios.json", 
                 clean_run=True):

        """ Initialize a Simulation """
        if os.name == 'nt':
            self.simulation_config_file = app_dir + config_file
        else:
            self.simulation_config_file = app_dir + "/" + config_file
            print(f"Simulation config file path: {self.simulation_config_file} (simulation.py)")

        with open(self.simulation_config_file) as read_file:
            self.simulation_config = json.load(read_file)

        self.json_model_defs = None
        self.json_scenarios_defs = None 
        self.active_scenario = None


        # Get Simulation Paths
        self.path_to_app = self.simulation_config['paths']['app']
        self.path_to_simulation = self.simulation_config['paths']['models']
        self.path_to_scenarios = self.simulation_config['paths']['scenarios']
        self.path_to_runs = self.simulation_config['paths']['runs']
        self.model_path = self.simulation_config["paths"]["models"]
        self.scenarios_path = self.simulation_config["paths"]["scenarios"]


        # Handle Windows and Unix-like systems (Linux/MacOS)
        if os.name == 'nt':  # Windows
            self.model_file = os.path.join(self.model_path, model_file)
            self.scenarios_file = os.path.join(self.scenarios_path, scenarios_file)
        else:  # Linux/MacOS
            self.model_file = self.model_path + model_file
            self.scenarios_file = self.scenarios_path + scenarios_file


        # Remove CSV files in the 'runs' directory
        if clean_run:
            if os.path.exists(self.path_to_runs):
                for file in os.listdir(self.path_to_runs):
                    if file.endswith((".csv", ".parquet")):
                        os.remove(os.path.join(self.path_to_runs, file))

        # Initialize the model from a json file
        # Both the old (lists) and the new (dicts) formats are accepted;
        # the definitions are kept in the new format from here on
        with open(self.model_file) as read_file:
            self.json_model_defs = normalize_model_defs(json.load(read_file))

        # Initialize the simulation from a json file
        # Both the old (lists) and the new (dicts) formats are accepted;
        # the definitions are kept in the new format from here on
        with open(self.scenarios_file) as read_file:
            self.json_scenarios_defs = normalize_scenarios_defs(json.load(read_file))


        sys.path.insert(0, self.path_to_app)

        self.seed = time.time()
        self.random = rnd.Random(self.seed)


    def execute_simulation(self):
        """
        Execute the complete simulation workflow.
        
        Initializes the simulation environment and then runs the simulation.
        """
        self.initialize_simulation()
        self.run_simulation()

     
    def initialize_simulation(self):
        """Initialize the simulation environment by 
        setting up agents, spaces, and schedule.
        
        Loads model definitions, creates agents, 
        initializes observers, and establishes the 
        simulation schedule using the factory pattern.
        """

        if not isinstance(self.json_model_defs, dict):
            raise ValueError("Model definitions are not loaded or invalid.")

        if not isinstance(self.json_scenarios_defs, dict):
            raise ValueError("Scenario definitions are not loaded or invalid.")

        # Simulation Name
        self.name = self.json_model_defs.get("simulation_name")
        self.agents_list = list(normalize_agents(self.json_model_defs.get('agents')).values())

        scenarios = normalize_scenarios(self.json_scenarios_defs.get("scenarios"))
        if not scenarios:
            raise ValueError("No scenarios found in scenario definitions.")
        first_scenario = next(iter(scenarios.values()))
        self.agents_init_dict = first_scenario.get("agents_init", {})

        self.spaces_init = first_scenario.get('spaces_init', {})

        self.model_name = self.json_model_defs.get('model_name')
        self.schedule_def = self.json_model_defs.get('schedule')




        # Create Control dicts
        self.spaces = dict()
        self.agents = dict()
        self.agents_by_type = dict()
        self.observers = dict()
        self.agent_observers = dict()
        self.space_observers = dict()
        self.observers_by_agent = dict()
        self.observers_by_space = dict()

        # Generates the observers definition list
        self.generate_observers_def()

        # Select from the scenario file the agents that will be created
        self.generate_agents_to_create()

        # Create Schedule
        self.create_schedule(self.schedule_def)

        # Create Scenarios
        self.create_scenarios()

        # Create Spaces
        self.create_spaces()

        # Create Agents
        self.create_agents()

        # Create Observers
        self.create_observers(self.observers_def_list, self.path_to_runs)


    

    def create_schedule(self, schedule_def):
        """ Creates the simulation schedule 
        using the json schedule definition
        """
        self.schedule_factory = ScheduleCreator(self,
                                                schedule_def)
        self.schedule = self.schedule_factory.provided_schedule




#### Observer Creation
    def create_observers(self, observers_def, path_to_runs):
        """
        Access the ObserverFactory (ObserverCreator).
        Create the Observers
        """
        self.observers_def = observers_def
        self.observers_pop = ObserverCreator(self,
                                             self.observers_def,
                                             path_to_runs)
        self.observers = self.observers_pop.observers
        self.agent_observers = self.observers_pop.agent_observers
        self.space_observers = self.observers_pop.space_observers
        self.observers_by_agent = self.observers_pop.observers_by_agent
        self.observers_by_space = self.observers_pop.observers_by_space
        # kept for compatibility with code that used the old attribute names
        self.agent_observers_def = self.observers_def
        self.agent_observers_pop = self.observers_pop



    def generate_observers_def(self):
        """Generates the observers definition list
        """
        self.observers_def_list = []
        self.agent_observable_var = []

        for an_agent in self.agents_list:
            if an_agent.get("has_observer", False):
                observer_agent = an_agent["agent_type"]
                existing_observers = [
                    obs for obs in self.observers_def_list 
                    if obs["observer_name"].startswith(observer_agent + "_obs")
                ]

                if existing_observers:
                    n = len(existing_observers) + 1
                else:
                    n = 1

                observer_name = f"{observer_agent}_obs{n}"
                an_agent_obs_vars = self.agents_init_dict.get(observer_agent)
                self.obs_vars = []

                if an_agent_obs_vars is not None:
                    for var_name, var in normalize_vars(an_agent_obs_vars,
                                                        observer_agent).items():
                        if var.get("observed", False):
                            self.obs_vars.append(var_name)

                    self.an_observer_def = {
                        "observer_type": "Observer",
                        "observer_name": observer_name,
                        "observer_agent": observer_agent,
                        "observable_vars": self.obs_vars
                    }
                    self.observers_def_list.append(self.an_observer_def)

        self.generate_space_observers_def()

        return self.observers_def_list

    def generate_space_observers_def(self):
        """Adds to the observers definition list one observer for each space
        with has_observer true in model.json. The observed variables are the
        ones with observed true in spaces_init (scenarios.json), found by the
        space name or, if absent, by the space type.
        """
        spaces_def = normalize_spaces(self.json_model_defs.get('spaces'))
        for space_name, space_def in spaces_def.items():
            if not space_def.get("has_observer", False):
                continue
            space_vars = self.spaces_init.get(space_name)
            if space_vars is None:
                space_vars = self.spaces_init.get(space_def.get("space_type"))
            if space_vars is None:
                print(f"Space {space_name} has an observer but no variables "
                      "in spaces_init (simulation.py)")
                continue
            obs_vars = [var_name
                        for var_name, var in normalize_vars(space_vars, space_name).items()
                        if var.get("observed", False)]
            self.observers_def_list.append({
                "observer_type": "Observer",
                "observer_name": f"{space_name}_obs1",
                "observer_space": space_name,
                "observable_vars": obs_vars
            })


### Scenario
    def create_scenarios(self):
        """ Scenario creation """
        self.scenarios_def = []
        if self.json_scenarios_defs is not None:
            self.scenarios_def = self.json_scenarios_defs.get('scenarios') or {}

        self.scenarios_factory = ScenarioCreator(self,
                                                 self.scenarios_def)
        self.scenarios = self.scenarios_factory.scenarios
        if self.scenarios:
            self.active_scenario = next(iter(self.scenarios.values()))
            print(f"Active scenario set to {self.active_scenario.name} (simulation.py)")
        else:
            self.active_scenario = None
            print("No scenarios were defined (simulation.py)")



### Simulation Execution
    def run_simulation(self):
        """
        Executes a Simulation.

        This method gets all scenarios in the json definition and executes
        the defined number of runs for each scenario
        """
        self.pre_simulation()

        for scenario in self.scenarios.values():
            self.active_scenario = scenario
            scenario.execute_scenario()
        
        self.post_simulation()

    def pre_simulation(self):
        """ Executes routines pre simulation"""
        pass

    def post_simulation(self):
        """ Executes the routines post simulation """
        # The observers write their parquet files during the simulation;
        # closing them writes the last rows of each buffer.
        for observer_name, observer in self.observers.items():
            self.filename = observer.close()
            if self.filename is None:
                print(f"Observer {observer_name} made no observations (simulation.py)")
            else:
                print(f"Observer data saved to {self.filename} (simulation.py)")





###### Agents 

    def generate_agents_to_create(self):
        """
        Generates a list of agent types to create.
        
        Iterates through the agents list and identifies which agent types
        should be created based on the agents_init_dict configuration.
        Populates self.agents_to_create with the agent classes to instantiate.
        """
        self.agents_to_create = []

        for an_agent in self.agents_list:
            agent_class = an_agent["agent_type"]
            if self.agents_init_dict.get(agent_class) is not None:
                self.agents_to_create.append(agent_class)

                
    def create_agents(self):
        """
        Access the AgentFactory (AgentPopulationCreator).
        Create the agents from the list of agents provided
        The list of agents (agents_to_create) is composed
        by the agents included in the "agents_init" part of 
        the scenarios file
        """
        if self.json_model_defs is None:
            raise RuntimeError("Model definitions have not been loaded")

        self.agents_original_def = normalize_agents(self.json_model_defs.get('agents'))
        self.agents_def = {}

        for agent_prefix, an_agent_def in self.agents_original_def.items():

            agent_class = an_agent_def["agent_type"]
            if agent_class in self.agents_to_create:
                self.agents_def[agent_prefix] = an_agent_def


        self.agents_pop = AgentPopulationCreator(self, 
                                                 self.active_scenario,
                                                 self.agents_def)

        self.agents = self.agents_pop.get_agents()
        self.agents_by_type = self.agents_pop.get_all_agents_by_type()



    def agents_of_type(self, agent_type):
        """ Returns a dict with the agents with an specific type """
        if agent_type in self.agents_by_type:
          return self.agents_by_type[agent_type]
        else:
            print(f"There is no agent of type {agent_type} in the Simulation (simulation.py)")
            return {}

    def agents_number(self):
        """ Returns how many agents we have in the 
        simulation (size of agents dict) 
        """
        return len(self.agents)

    def no_of_agents(self):
        """ Returns how many agents we have in the 
        simulation (size of agents dict) """
        return self.agents_number()

    def agents_of_type_number(self, agent_type):
        """ Returns how many agents of an specific type """
        return len(self.agents_by_type[agent_type])
    
    def check_agent_type(self, agent_type):
        """ Returns true if the agent type exists in the agents_by_type dict """
        return (agent_type in self.agents_by_type)

    def mixed_agents(self):
        """ Returns a randomly shuffled list of agents (from agents dict) """
        agents_names = list(self.agents.keys())
        self.random.shuffle(agents_names)

        for agent_name in agents_names:
            if agent_name in self.agents:
                yield self.agents[agent_name]

    def enter_model(self, agent_name, agent):
            """ An agent enters the model (is included in agents dict) """
            self.agents[agent_name] = agent

            if agent.type not in self.agents_by_type:
                self.agents_by_type[agent.type] = dict()
            self.agents_by_type[agent.type][agent_name] = agent


    def exit_model(self, agent_name):
        """ An agent exits the model (is deleted from agents dict) """
        try:
            agent = self.agents.pop(agent_name)
            del self.agents_by_type[agent.type][agent_name]
        except KeyError:
            print("There is no agent named", agent_name,
                " in the model (simulation.py)")


    def enter_simulation(self, agent_name, agent):
            """ An agent enters the simulation (is included in agents dict) """
            #if agent_name not in self.agents:
            self.agents[agent_name] = agent

            if agent.type not in self.agents_by_type:
                self.agents_by_type[agent.type] = dict()
            self.agents_by_type[agent.type][agent_name] = agent


    def exit_simulation(self, agent_name):
        """ An agent exits the simulation (is deleted from agents dict) """
        try:
            agent = self.agents.pop(agent_name)
            del self.agents_by_type[agent.type][agent_name]
        except KeyError:
            print("There is no agent named", agent_name,
                " in the simulation (simulation.py)")
            


##### Spaces
    def create_spaces(self):
        """ Access SpaceFactory (SpaceCreator) and create space objects
            for the simulation from the json definition
        """
        if self.json_model_defs is None:
            raise RuntimeError("Model definitions have not been loaded")

        self.spaces_def = normalize_spaces(self.json_model_defs.get('spaces'))

        self.spaces_factory = SpaceCreator(self, self.spaces_def)
        self.spaces = self.spaces_factory.spaces


    def mixed_spaces(self):
        """ Returns a randomly shuffled list of spaces (from spaces dict) """
        spaces_names = list(self.spaces.keys())
        self.random.shuffle(spaces_names)

        for space_name in spaces_names:
            if space_name in self.spaces:
                yield self.spaces[space_name]
