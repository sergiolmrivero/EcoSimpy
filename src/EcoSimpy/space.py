# -*- coding: utf-8 -*-
"""
The space class and the associated classes
"""
from collections import OrderedDict
from .entityVars import EntityVarsCreator
from .modelFormat import normalize_spaces
from .schedule import deferred

class Space(object):
    """ The space class """

    # actions offered to the agents of the space ({name: function(agent)}),
    # scheduled by EventAgent.collect_space_actions
    actions = {}
    def __init__(self, simulation, name):
        """ Initialize Space Class """

        self.simulation = simulation
        self.model = simulation 
        self.name = name
        self.type = type(self).__name__
        self.agents = OrderedDict()
        self.my_step = 0


    def enter(self, agent_name, agent):
        """ An agent enter the a space object (in the decision phase of a
        two-phase batch, at the end of the batch) """
        if deferred(self.simulation, self.enter, agent_name, agent):
            return
        if agent_name not in self.agents:
            self.agents[agent_name] = agent

    def exit(self, agent_name):
        """ An agent exits a space object (in the decision phase of a
        two-phase batch, at the end of the batch) """
        if deferred(self.simulation, self.exit, agent_name):
            return
        if agent_name in self.agents:
            del self.agents[agent_name]

    def update(self):
        """
        A Space updates its values and execute methods
        This method is impmented by space subclass
        """
        pass

    def dev_update(self, this_step):
        """ Discrete Event Update - Updates the space and informs its observers.

        Called by the schedule at each step, after the agents act
        (the space counterpart of Agent.dev_step).
        """
        self.my_step = this_step
        self.update()
        self.inform_observers()

    def inform_observers(self):
        """ Inform the observers of the space (observation of the space variables) """
        observers_by_space = getattr(self.simulation, 'observers_by_space', {})
        for observer in observers_by_space.get(self.name, {}).values():
            observer.observe(self.my_step, self)

    def create_var(self, a_var_name, a_var_value):
        """ Create a space variable """
        self.__setattr__(a_var_name, a_var_value)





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
    def __init__(self, simulation, spaces_def,):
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
        # Accepts the old list of spaces or the new dict {name: space}
        for space_name, space_def in normalize_spaces(spaces_def).items():
            self.space_type = space_def['space_type']
            self.space_name = space_name
            try:
                a_space = "self.sps" + "." + self.space_type
                self.space_class = eval(a_space)
                self.new_space = self.space_class(self.spaces_simulation,
                                                  self.space_name)
                self.spaces[self.space_name] = self.new_space
            except NameError:
                print("Class Space does not know ", self.space_class)