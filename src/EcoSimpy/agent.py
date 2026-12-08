# -*- coding: utf-8 -*-
"""
Definition of the class Agent
"""
import importlib

from .modelFormat import normalize_agent_def, normalize_agents, active_spaces

class Agent(object):
    """Basic agent class that represents an entity within a simulation.
    
    The Agent class provides core functionality for agents to interact with
    simulation spaces, manage attributes, and execute behavior through step methods.
    """
    def __init__(self, simulation, scenario=None, agent_number=None, agent_def=None):
        """ Agent Initialization from the yaml file
        """
        agent_def = normalize_agent_def(agent_def)
        self.type = agent_def['agent_type']
        self.name = agent_def['agent_prefix'] + '_' + str(agent_number)
        self.simulation = simulation
        self.model = simulation 
        self.active_scenario = scenario
        self.spaces = dict()
        self.alive = True
        self.simulation.enter_simulation(self.name, self)
        for space_name in active_spaces(agent_def['agent_spaces']):
            try:
                self.enter_space(space_name)
            except KeyError:
                print("There is no space called ", space_name,
                      " in this simulation (agent.py)")

    def enter_space(self, space_name):
        """ Agent enter space """
        self.simulation.spaces[space_name]
        self.spaces[space_name] = self.simulation.spaces[space_name]
        self.spaces[space_name].enter(self.name, self)

    def get_a_space(self, space_name):
        """If space_name exists in spaces dictionary
           return space
        """
        try:
            return self.spaces[space_name]
        except KeyError:
            raise KeyError("There is no space called " + space_name + 
                           " in this agent's spaces dictionary (agent.py)")
        
    def get_attribute(self, attribute_name):
        """ Get an agent attribute"""
        try:
            this_attribute = None
            this_attribute = self.__getattribute__(attribute_name)
        except AttributeError:
            print("There is no attribute called ", attribute_name,
                  " in agent ", self.name, " (agent.py)")
        else:
            return this_attribute
        
    def create_var(self, a_var_name, a_var_value):
        """ Create an agent variable """
        self.__setattr__(a_var_name, a_var_value)

    def set_active_scenario(self, a_scenario):
        """ Set the active scenario for the agent """
        self.active_scenario = a_scenario

    def alive(self):
        """ Agent set to alive """
        self.alive = True

    def dead(self):
        """ Agent set to dead """
        self.alive = False
        self.simulation.exit_simulation(self.name)

    def executionLoop(self):
        """ An Agent execution loop """
        while self.alive:
            self.step()

    def step(self):
         """ Agent standard step - can be specialized by subclass """
         pass


class DiscreteEventAgent(Agent):

    def __init__(self, simulation, scenario, agent_number, agent_def):
        """ Discrete Event Agent Initialization
        """
        super().__init__(simulation, scenario, agent_number, agent_def)
        self.my_step = 0

    def my_step(self):
        """ Returns the agent step """
        return self.my_step

    def dev_step(self, this_step):
        """ Discrete Event Step - Updates the step for the agent """
        self.my_step = this_step
        if self.alive:
            self.step()
            self.inform_observers()


    def inform_observers(self):
        """ Inform the observers of the agent """
        for observer in self.simulation.observers_by_agent.get(self.type, {}).values():
            observer.observe(self.my_step, self)
    


       
    def step(self):
        """ Dev Agent standard step - can be specialized by subclass
            -- The code below is only an example
        """
        # Implemented by subclass
        # self.my_step = this_step
        # for action in self.actions.values():
        #     action(self.my_step)
        pass


class EventAgent(Agent):

    def __init__(self, simulation, scenario, agent_number, agent_def):
        """ Agent Initialization """
        super().__init__(simulation, scenario, agent_number, agent_def)
        self.my_step = 0
        self.an_event = None

    def step(self, this_step):
        """ Agent standard step - can be specialized by subclass ]
            -- The code below is only an example
        """
        self.my_step = this_step
        for a_space in self.spaces.values():
            for action in a_space.actions.values():
                self.an_event = Event(self, self, action)
                self.an_event.set_status('active')
                a_space.schedule.collect_event(self.an_event)

    #  action(self.my_step)

    # def set_memory(self, a_memory=None):
    #     if a_memory is None:
    #         self.memory = Memory(self)
    #     else:
    #         self.memory = a_memory

    # def set_decision_mechanism(self, a_decision_mechanism=None):
    #     if a_decision_mechanism is None:
    #         self.decision_mechanism = Decision_Mechanism(self)
    #     else:
    #         self.decision_mechanism = a_decision_mechanism

    # def update_event(self, event):
    #     """ Update agent memory """
    #     self.memory.update_event(event)

    # def acts(self, an_event):
    #     # Precisa reduzir o acoplamento aqui
    #     an_event.set_status('active')
    #     self.spaces[an_event.space_name].collect_event(an_event)

    # def create_event(self, an_action):
    #     return Event(self, self.a_space, an_action)




class AgentPopulationCreator(object):
    """Creates and manages a population of agents from simulation configuration.
    
    This class generates multiple agent instances based on agent definitions
    from the simulation configuration and organizes them by type for easy access.
    Agent implementation subclasses must be properly defined in the agents module.
    """
    def __init__(self, simulation, scenario, agents_def):
        self.agents_module = simulation.path_to_simulation + "agents"
        self.ag = importlib.import_module("agents")
        self.agents = dict()
        self.agents_by_type = dict()
        self.agents_simulation = simulation
        self.scenario = scenario
        # Accepts the old list of agents or the new dict {agent_prefix: agent}
        for agent_prefix, agent_def in normalize_agents(agents_def).items():
            self.agent_type = agent_def['agent_type']
            self.agent_prefix = agent_prefix
            self.agent_population_size = int(agent_def['no_of_agents'])
            try:
                an_agent = "self.ag" + "." + self.agent_type
                self.agent_class = eval(an_agent)
                self.agents_by_type[self.agent_type] = dict()
            except NameError:
                print("class ", self.agent_type, " is not defined (agent.py)")
            for agent_number in range(self.agent_population_size):
                try:
                    self.agent_name = self.agent_prefix + '_' + str(agent_number)
                    self.new_agent = self.agent_class(self.agents_simulation,
                                                    self.scenario,
                                                    agent_number,
                                                    agent_def)
                    self.agents[self.agent_name] = self.new_agent
                    self.agents_by_type[self.agent_type][self.agent_name] = self.new_agent
                except NameError:
                    print("Class ", self.ag, " does not know", self.agent_class, " (agent.py)")

    def get_agents(self):
        """ Returns the agents of the simulation """
        return self.agents
    
    def get_agents_by_type(self, agent_type):
        """ Returns the agents of a given type in the simulation """
        try:
            return self.agents_by_type[agent_type]
        except KeyError:
            print(f"There is no agent of type {agent_type} in the Simulation (agent.py)")

    def get_all_agents_by_type(self):
        """ Returns a dict with the agents of each type in the simulation """
        return self.agents_by_type
class AgentCreator(object):
    """Creates a single agent instance from simulation configuration.
    
    This class generates an individual agent based on agent definition
    from the simulation configuration. Agent implementation subclass must 
    be properly defined in the agents module.
    """
    def __init__(self, simulation, scenario, an_agent_def, agent_number):
        self.ag = importlib.import_module("agents")
        self.an_agent_simulation = simulation
        self.active_scenario = scenario
        
        an_agent_def = normalize_agent_def(an_agent_def)
        self.agent_type = an_agent_def['agent_type']
        self.agent_prefix = an_agent_def['agent_prefix']
        try:
            an_agent = "self.ag" + "." + self.agent_type
            self.agent_class = eval(an_agent)
        except NameError:
            print("class ", self.agent_type, " is not defined (agent.py)")
        try:
            self.agent_name = self.agent_prefix + '_' + str(agent_number)
            self.new_agent =  self.agent_class(self.an_agent_simulation,
                                               self.active_scenario,
                                               agent_number,
                                               an_agent_def)
        except NameError:
            print("Class ", self.ag, " does not know", self.agent_class, " (agent.py)")


