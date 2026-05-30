# -*- coding: utf-8 -*-
"""
The space class and the associated classes
"""
from collections import OrderedDict


class Space(object):
    """ The space class """
    def __init__(self, simulation, name,
                # actions_set_file,
                # action_class,
                 variables = None):
        """ Initialize Space Class """

        self.simulation = simulation
        self.model = simulation 
        self.name = name
        #self.actions_set_file = actions_set_file
        #self.action_class = action_class
        self.variables = variables
        self.agents = OrderedDict()

    def create_vars(self):
        """Create Space Vars"""
        if self.variables is not None:
            for name, value in self.variables.items():
                self.__setattr__(name, value)

    def enter(self, agent_name, agent):
        """ An agent enter the a space object """
        if agent_name not in self.agents:
            self.agents[agent_name] = agent

    def exit(self, agent_name):
        """ An agent exits a space object """
        if agent_name in self.agents:
            del self.agents[agent_name]

    def update(self):
        """
        A Space updates its values and execute methods
        This method is impmented by space subclass
        """
        pass




"""
Space Creation

The spaces are created using dependency injection
The definition of the spaces that will be used in the simulation is in the yaml file
"""
import importlib

""" Spaces are the user implementation of the spaces """


class SpaceCreator(object):
    """
    Space Creator
    This is the general Space class implementation
    Space implemented subclass must be used
    """
    def __init__(self, simulation, spaces_def):
        """
        The init method for space class creation
        Must be referred in the space subclass creation (using super)
        """
        #self.simulation_folder = simulation_folder
        #sys.path.insert(0, self.simulation_folder)
        self.sps = importlib.import_module("spaces")
        self.spaces = dict()
        self.spaces_simulation = simulation
        self.space_class = ""
        for space_def in spaces_def:
            self.space_type = space_def['space_type']
            self.space_name = space_def['space_name']
            self.space_variables = space_def['space_variables']
            try:
                a_space = "self.sps" + "." + self.space_type
                self.space_class = eval(a_space)
                self.new_space = self.space_class(self.spaces_simulation,
                                                  self.space_name,
                                                  self.space_variables)
                self.spaces[self.space_name] = self.new_space
            except NameError:
                print("Class Space does not know ", self.space_class)