
#!/usr/bin/env python
# -*- coding: utf-8 -


# This will be used to eval the distributions 
# **** DO NOT REMOVE ***
import numpy as np


class AgentVarsCreator(object):
    """
        This is the class responsible to create the agent vars.
        It receives the agent vars definitions 
        and create the vars for each scenario.
        This class is controlled by the scenario
    """

    def __init__(self, schedule_name, simulation, scenario, agents_init) -> None:
        self.schedule_name = schedule_name
        self.simulation = simulation   
        self.scenario = scenario
        self.agents_init = agents_init
        self.vars_by_agent_type = dict()
        

    def initialize_agents_vars(self):
        """
        The scenario object initializes the 
        variables dict from the yaml agent
        variables  definition (for each scenario)
        """
        # TODO: This probably will need revision - Using agent pool and simply
        # resetting the agents variable will be more efficient
        # TODO: This will probably be better to be as a part of the agent class
        # TODO: O agente aqui precisa ser identificado não pelo  "agent-type", que 
        # é sua classe mas por um identificador que seja 
        # relacionado com seu "papel" na simulação.
        # É necessário então criar, no json, um "agent-role" que permita 
        # identificar diferentes instanciações de
        # agentes de mesma classe que tenham papéis diferentes.
        #TODO: Esta função não funciona porque o agente não é referenciado 
        # pelo "agent-type" mas por um identificador relacionado 
        # com seu papel na simulação.
        # O ideal seria criar um "agent-role" no json que permita identificar 
        # diferentes instanciações de agentes de mesma classe que 
        # tenham papéis diferentes.
        # TODO: Esta função provavelmente será melhor implementada como 
        # parte da classe do agente,  

        self.vars_by_agent_type = {}
        #print("Initializing agent variables for scenario ", self.schedule_name)

        for agent_type, vars_list in self.agents_init.items():
            #print(f"Processing agent type {agent_type} with vars {vars_list} - agentVars.py")
            if self.simulation.agents_of_type(agent_type) is not None:
                self.vars_by_agent_type[agent_type] = {}
                #print(f"Initializing variables for agent type {agent_type} - agentVars.py")
                for var in vars_list:
                    #print(f"Initializing variable {var['var_name']} for agent type {agent_type} - agentVars.py")
                    self.vars_by_agent_type[agent_type][var['var_name']] = AgentVar(
                                                    var['var_name'],
                                                    var['var_type'],
                                                    var['var_dist'],
                                                    var['var_value']
                                            )
            else:
                print(f"There is no agent of type {agent_type} in the Simulation (agentVars.py)")
        return self.vars_by_agent_type
    
    def set_agent_var(self, agent_type, var_name):
        """ Set an agent variable value """
        try:
            var_value = self.vars_by_agent_type[agent_type][var_name].generate_value()
            return var_value
        except KeyError:
            print(f"There is no variable called {var_name} for agent type {agent_type} (agentVars.py)")

    
    def set_agents_vars(self):
        """ Set the agents variables values """
        for agent_type, agent_vars in self.vars_by_agent_type.items():
            for var_name, var in agent_vars.items():
                var_value = var.generate_value()
                for agent in self.simulation.agents_of_type(agent_type).values():
                    agent.create_var(var_name, var_value)

    def vars_by_agent_type(self, agent_type):
        """ Returns a dict with the agent variables by agent type """
        return self.vars_by_agent_type.get(agent_type, {})  

class AgentVar(object):
    """ An agent var """
    def __init__(self, name, var_type, var_dist=None, value=None):
        self.name = name
        self.var_type = var_type
        self.dist = var_dist
        self.value = value
        self.generate_value()

    def generate_value(self):
        """ Generates the value for the 
            agent  stochastic variable 
            using the definition 
            in the variable object 
        """
        if self.var_type == 'stochastic':
            try:
                self.value = eval(self.dist)
            except Exception as e:
                print(f"Error evaluating distribution {self.dist} for variable {self.name}: {e}")
                self.value = None
             
        return self.value
    
 


