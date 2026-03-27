# -*- coding: utf-8 -*-

"""
Simulation Class (This implements a batch simulation)

"""

import os
import json
import sys
import datetime as dt
from .model import Model
from .scenario import Scenario, ScenarioCreator




class Simulation(object):
    """This class implements a simulation"""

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
            print(f"Simulation config file path: {self.simulation_config_file}")

        with open(self.simulation_config_file) as read_file:
            self.simulation_config = json.load(read_file)

        self.json_model_defs = None
        self.json_scenarios_defs = None 
        self.active_scenario = None


        # Get Simulation Paths
        self.path_to_app = self.simulation_config['paths']['app']
        self.path_to_model = self.simulation_config['paths']['models']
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
                    if file.endswith(".csv"):
                        os.remove(os.path.join(self.path_to_runs, file))

        # Initialize the model from a json file
        with open(self.model_file) as read_file:
            self.json_model_defs = json.load(read_file)

        # Initialize the simulation from a json file
        with open(self.scenarios_file) as read_file:
            self.json_scenarios_defs = json.load(read_file)


        sys.path.insert(0, self.path_to_app)
        self.initialize_simulation()
     
    def initialize_simulation(self):
        """ Factory pattern to create a simulation"""

        # Simulation Name
        self.name = self.json_model_defs["simulation_name"]
        self.agents_list = self.json_model_defs['agents']
        self.agents_init_dict = self.json_scenarios_defs["scenarios"][0]["agents_init"]


        # Generates the observers definition list
        self.generate_observers_def()

        # Select from the scenario file the agents that will be created
        self.generate_agents_to_create()

        # Create Model 
        self.model = Model(self, self.
                           json_model_defs,
                           self.observers_def_list,
                           self.agents_to_create, 
                           self.path_to_runs)
        
        # Create Scenarios
        self.create_scenarios()

    
    def generate_agents_to_create(self):

        self.agents_to_create = []

        for an_agent in self.agents_list:
            agent_class = an_agent["agent_type"]
            if self.agents_init_dict.get(agent_class) is not None:
                self.agents_to_create.append(agent_class)
                


    def generate_observers_def(self):
        """Generates the observers definition list

        """
        self.observers_def_list = []
        self.agent_observable_var = []

        for an_agent in self.agents_list:
            if an_agent["has_observer"]:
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
                    for var in an_agent_obs_vars:
                        if var["observed"]:
                            self.obs_vars.append(var["var_name"])

                    self.an_observer_def = {
                        "observer_type": "Observer",
                        "observer_name": observer_name,
                        "observer_agent": observer_agent,
                        "observable_vars": self.obs_vars
                    }
                    self.observers_def_list.append(self.an_observer_def)




        return self.observers_def_list






    def create_scenarios(self):
        """ Scenario creation """
        self.scenarios_def = self.json_scenarios_defs['scenarios']
        self.scenarios_factory = ScenarioCreator(self, self.model,
                                                 self.scenarios_def)
        self.scenarios = self.scenarios_factory.scenarios

    def execute_simulation(self):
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
        for space in self.model.spaces.values():
            space.create_vars()

    def post_simulation(self):
        """ Executes the routines post simulation """
        for observer_name, observer in self.model.agent_observers.items():
            observer.create_dataframe()
            self.now = dt.datetime.now().isoformat(timespec='minutes').replace(":", "_")
            self.filename = "_".join([self.name,
                                     observer_name,
                                      self.now, '.csv'])
            observer.save_dataframe(self.filename)
            print(f"Observer data saved to {self.filename}")


