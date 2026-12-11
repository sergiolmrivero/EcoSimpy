# -*- coding: utf-8 -*-
"""
Definition of the class Agent
"""
import importlib

from .modelFormat import (normalize_agent_def, group_agents_by_type_and_role,
                          active_spaces, DEFAULT_ROLE)
from .schedule import deferred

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
        self.role = agent_def['agent_role']
        self.name = agent_def['agent_prefix'] + '_' + str(agent_number)
        self.simulation = simulation
        self.model = simulation 
        self.active_scenario = scenario
        self.spaces = dict()
        self.simulation.enter_simulation(self.name, self)
        for space_name in active_spaces(agent_def['agent_spaces']):
            try:
                self.enter_space(space_name)
            except KeyError:
                print("There is no space called ", space_name,
                      " in this simulation (agent.py)")
        self.set_alive()
        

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

    def set_alive(self):
        """ Agent set to alive """
        self.alive = True

    def set_dead(self):
        """ Agent set to dead (in the decision phase of a two-phase batch,
        at the end of the batch) """
        if deferred(self.simulation, self.set_dead):
            return
        self.alive = False
        self.simulation.exit_simulation(self.name)

    @property
    def rng(self):
        """ The random generator (numpy Generator) of the agent.

        Its stream depends only on the simulation seed, the agent name, the
        scenario and the run (not on the order in which the agents are
        created or act), so the agent draws the same numbers in any
        execution order - use it in the decision phase of a two-phase
        batch instead of random / np.random / simulation.random. A new
        stream starts at each run. """
        schedule = getattr(self.simulation, 'schedule', None)
        key = (str(getattr(schedule, 'scenario_name', '')),
               str(getattr(schedule, 'run_nr', '')))
        if getattr(self, '_rng_key', None) != key:
            self._rng = self.simulation.agent_rng(self.name, *key)
            self._rng_key = key
        return self._rng

    def is_alive(self):
        """ Check if the agent is alive """
        return self.alive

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

    def get_my_step(self):
        """ Returns the agent step """
        return self.my_step

    def dev_step(self, this_step):
        """ Discrete Event Step - Updates the step for the agent

        It is _dev_decide (the step) followed by _dev_commit (the
        observation); the two-phase execution of EventSchedule calls them
        separately (decision phase, then commit phase). """
        self._dev_decide(this_step)
        self._dev_commit(this_step)

    def _dev_decide(self, this_step):
        """ Decision part of dev_step: updates the step and calls step() """
        self.my_step = this_step
        self._acted = self.alive
        if self._acted:
            self.step()

    def _dev_commit(self, this_step):
        """ Commit part of dev_step: informs the observers (if the agent
        acted in the decision part) """
        if getattr(self, '_acted', False):
            self.inform_observers()

    def _splits_dev_step(self):
        """ True when dev_step is the standard one (_dev_decide then
        _dev_commit), so the schedule can call the two parts separately """
        return type(self).dev_step is DiscreteEventAgent.dev_step


    def inform_observers(self):
        """ Inform the observers of the agent (of its type and role) """
        observers = self.simulation.observers_by_role.get(self.type, {}).get(self.role, {})
        for observer in observers.values():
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


class EventAgent(DiscreteEventAgent):
    """ An agent of the event-driven simulation (EventSchedule).

    The agent acts through events: on_start(now) is called by the schedule
    at the start of each run and schedules the first events; each action
    may schedule the next ones (schedule, schedule_at). step() is optional:
    with the ticks of EventSchedule (or with MixedSchedule) it is called at
    each step, as in DiscreteEventAgent.

    Observation: with an EventSchedule that samples (sampling true, the
    default), the agent is observed by the sampling of the schedule, once
    per step, after all the events of that time; otherwise (MixedSchedule,
    or sampling false) it is observed in dev_step, as DiscreteEventAgent.

    When the agent dies (set_dead), its pending events are cancelled. An
    EventAgent created during a run must have its on_start called by its
    creator (agent.on_start(agent.now)) if it has initial events.
    """

    # observed by the sampling of EventSchedule (not in dev_step)
    sampled_observation = True

    def __init__(self, simulation, scenario, agent_number, agent_def):
        """ Agent Initialization """
        super().__init__(simulation, scenario, agent_number, agent_def)

    # ---------------------------------------------------------- schedule

    @property
    def event_schedule(self):
        """ The schedule of the simulation """
        return getattr(self.simulation, 'schedule', None)

    @property
    def now(self):
        """ The current simulation time (of the schedule) """
        return getattr(self.event_schedule, 'now', self.my_step)

    def _action(self, action):
        """ action may be a callable or the name of a method of the agent """
        return getattr(self, action) if isinstance(action, str) else action

    def schedule(self, delay, action, *args, priority=0, parallel=False, tag=None,
                 **kwargs):
        """ Schedules action delay time units from now, for this agent.

        action is a method of the agent (or its name), called with args and
        kwargs, or a function, called with (agent, *args, **kwargs).
        Returns the Event. """
        action = self._action(action)
        return self.event_schedule.schedule_in(delay, action, *args,
                                               priority=priority, agent=self,
                                               parallel=parallel,
                                               tag=tag or _action_name(action),
                                               **kwargs)

    def schedule_at(self, time, action, *args, priority=0, parallel=False, tag=None,
                    **kwargs):
        """ Schedules action at the time given, for this agent (see schedule) """
        action = self._action(action)
        return self.event_schedule.schedule_at(time, action, *args,
                                               priority=priority, agent=self,
                                               parallel=parallel,
                                               tag=tag or _action_name(action),
                                               **kwargs)

    def pending_events(self):
        """ The pending events of this agent, in the order of execution """
        return self.event_schedule.pending(agent=self)

    def cancel_events(self):
        """ Cancels the pending events of this agent. Returns how many """
        cancel_agent_events = getattr(self.event_schedule, 'cancel_agent_events', None)
        if cancel_agent_events is None:
            return 0
        return cancel_agent_events(self)

    def set_dead(self):
        """ Agent set to dead: its pending events are cancelled (in the
        decision phase of a two-phase batch, at the end of the batch) """
        if deferred(self.simulation, self.set_dead):
            return
        self.cancel_events()
        super().set_dead()

    # ------------------------------------------------------------ hooks

    def on_start(self, now):
        """ Called by EventSchedule at the start of each run: schedules the
        first events of the agent - implemented by subclass """
        pass

    def step(self):
        """ Periodic behavior, called at each step by the ticks (optional) -
        implemented by subclass """
        pass

    def decide(self, now):
        """ Decision phase of the step (reads the shared state, writes only
        the agent's own state). By default it calls step() """
        self.step()

    def commit(self, now):
        """ Commit phase of the step (after every agent of the batch has
        decided): the effects on the shared state. Does nothing by default -
        implemented by subclass """
        pass

    def _dev_decide(self, this_step):
        """ Decision part of dev_step: updates the step and calls decide() """
        self.my_step = this_step
        self._acted = self.alive
        if self._acted:
            self.decide(self.now)

    def _dev_commit(self, this_step):
        """ Commit part of dev_step: calls commit(); the observation is made
        here only when the schedule does not sample """
        if getattr(self, '_acted', False):
            self.commit(self.now)
            if not self._sampled():
                self.inform_observers()

    def _sampled(self):
        """ True when the schedule observes this agent by sampling """
        return getattr(self.event_schedule, 'sampling', False) is True

    def collect_space_actions(self, now=None):
        """ Schedules, at now, one event for each action of the spaces of the
        agent (the dict actions of the space: {name: function(agent)}).
        Returns the events. """
        now = self.now if now is None else now
        events = []
        for a_space in self.spaces.values():
            for action_name, action in getattr(a_space, 'actions', {}).items():
                events.append(self.schedule_at(now, action, tag=action_name))
        return events


def _action_name(action):
    return getattr(action, '__name__', None)


class AgentPopulationCreator(object):
    """Creates and manages a population of agents from simulation configuration.
    
    This class generates multiple agent instances based on agent definitions
    from the simulation configuration and organizes them by type and by role
    for easy access. The definitions are processed by agent_type and, inside
    each type, by role (agent_role, DEFAULT_ROLE when omitted), so several
    populations of the same type, with the same or different roles, are kept.
    Agent implementation subclasses must be properly defined in the agents module.
    """
    def __init__(self, simulation, scenario, agents_def):
        self.agents_module = simulation.path_to_simulation + "agents"
        self.ag = importlib.import_module("agents")
        self.agents = dict()
        self.agents_by_type = dict()   # {agent_type: {agent_name: agent}}
        self.agents_by_role = dict()   # {agent_type: {agent_role: {agent_name: agent}}}
        self.agents_simulation = simulation
        self.scenario = scenario
        # Accepts the old list of agents or the new dict {agent_prefix: agent}
        for agent_type, roles in group_agents_by_type_and_role(agents_def).items():
            self.agent_type = agent_type
            self.agent_class = self.get_agent_class(agent_type)
            agents_of_type = self.agents_by_type.setdefault(agent_type, dict())
            roles_of_type = self.agents_by_role.setdefault(agent_type, dict())
            for agent_role, populations in roles.items():
                self.agent_role = agent_role
                agents_of_role = roles_of_type.setdefault(agent_role, dict())
                for agent_prefix, agent_def in populations.items():
                    self.agent_prefix = agent_prefix
                    self.agent_population_size = int(agent_def['no_of_agents'])
                    for agent_number in range(self.agent_population_size):
                        self.new_agent = self.agent_class(self.agents_simulation,
                                                          self.scenario,
                                                          agent_number,
                                                          agent_def)
                        self.agent_name = self.new_agent.name
                        self.agents[self.agent_name] = self.new_agent
                        agents_of_type[self.agent_name] = self.new_agent
                        agents_of_role[self.agent_name] = self.new_agent

    def get_agent_class(self, agent_type):
        """ Returns the class agent_type of the agents module """
        try:
            return getattr(self.ag, agent_type)
        except AttributeError:
            raise AttributeError(f"class {agent_type} is not defined in the "
                                 "agents module (agent.py)") from None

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

    def get_agents_by_role(self, agent_type, agent_role=DEFAULT_ROLE):
        """ Returns the agents of a given type and role in the simulation """
        try:
            return self.agents_by_role[agent_type][agent_role]
        except KeyError:
            print(f"There is no agent of type {agent_type} with role "
                  f"{agent_role} in the Simulation (agent.py)")

    def get_all_agents_by_role(self):
        """ Returns {agent_type: {agent_role: {agent_name: agent}}} """
        return self.agents_by_role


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


