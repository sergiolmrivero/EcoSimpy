
#!/usr/bin/env python
# -*- coding: utf-8 -


# This will be used to eval the distributions 
# **** DO NOT REMOVE ***
import numpy as np

from .scenarioFormat import normalize_entities_init
from . import probDistributions


class EntityVarsCreator(object):
    """
        This is the class responsible to create the agent vars.
        It receives the agent vars definitions 
        and create the vars for each scenario.
        This class is controlled by the scenario
    """

    def __init__(self, schedule_name, simulation, scenario, entities_init) -> None:
        self.schedule_name = schedule_name
        self.simulation = simulation   
        self.scenario = scenario
        # Accepts both the old (lists) and the new (dicts) format
        self.entities_init = normalize_entities_init(entities_init)
        self._vars_by_entity_type = dict()
        

    def initialize_entities_vars(self, entities):
        """
        The scenario object initializes the 
        variables dict from the yaml agent
        variables  definition (for each scenario)
        """


        for entity_type, vars_list in self.entities_init.items():
            if entity_type in entities.keys():
                self._vars_by_entity_type[entity_type] = {} 
                for var_name, var in vars_list.items():
                        self._vars_by_entity_type[entity_type][var_name] = EntityVar(
                                                    var_name,
                                                    var.get('var_type', 'deterministic'),
                                                    var.get('var_dist'),
                                                    var.get('var_value')
                                            )
            else:
                print(f"There is no agent of type {entity_type} in the Simulation (entityVars.py)")
        return self._vars_by_entity_type
    
    def set_agent_var(self, entity_type, var_name):
        """ Set an agent variable value """
        try:
            var_value = self._vars_by_entity_type[entity_type][var_name].generate_value()
            return var_value
        except KeyError:
            print(f"There is no variable called {var_name} for agent type {entity_type} (entityVars.py)")

    
    def set_entities_vars(self):
        """ Set the agents variables values """
        for entity_type, entity_vars in self._vars_by_entity_type.items():
            for var_name, var in entity_vars.items():
                var_value = var.generate_value()

                ######## Aqui precisa de um completo refactoring pra o codigo ficar genérico.
                for agent in self.simulation.agents_of_type(entity_type).values():
                    agent.create_var(var_name, var_value)

    def vars_by_entity_type(self, entity_type):
        """ Returns a dict with the agent variables by agent type """
        return self._vars_by_entity_type.get(entity_type, {})  

class EntityVar(object):
    """ An agent var """
    def __init__(self, name, var_type, var_dist=None, value=None):
        self.name = name
        self.var_type = var_type
        self.dist = var_dist
        self.value = value
        self.generate_value()

    def generate_value(self):
        """ Generates the value of the variable and returns it.

            deterministic: the value of the definition (var_value).
            stochastic: a draw of the distribution (var_dist), described as
              - a dict {"distribution": name, "parameters": dict | list}:
                the value is drawn by the function of the distribution in
                probDistributions (no code is evaluated);
              - a string, e.g. "np.random.uniform(0, 1)" (old format):
                the expression is evaluated with numpy as np.
            If the distribution cannot be drawn, the value is None.
        """
        if self.var_type == 'stochastic':
            try:
                if isinstance(self.dist, dict):
                    self.value = probDistributions.generate_value(self.dist)
                elif isinstance(self.dist, str):
                    self.value = eval(self.dist)
                else:
                    raise TypeError("distribution must be a dict or a string")
            except Exception as e:
                print(f"Error evaluating distribution {self.dist} for variable {self.name}: {e}")
                self.value = None

        return self.value
