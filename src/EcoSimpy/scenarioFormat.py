#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Normalization of scenario definitions.

Two formats are accepted for the scenarios json file:

Old format (lists):

    {"scenarios": [
        {"scenario_type": "Scenario",
         "scenario_name": "Scenario1",
         "scenario_parameters": [{"parameter_name": "no_of_runs",
                                  "parameter_value": 3}],
         "scenario_variables": {"Scenario": [{"var_name": "omega", ...}]},
         "spaces_init": {"Market": [{"var_name": "D_t", ...}]},
         "agents_init": {"Firm": [{"var_name": "c", ...}]}}
    ]}

New format (dicts only):

    {"scenarios": {
        "Scenario1": {
            "scenario_type": "Scenario",
            "scenario_parameters": {"no_of_runs": 3},
            "scenario_variables": {"Scenario": {"omega": {...}}},
            "spaces_init": {"Market": {"D_t": {...}}},
            "agents_init": {"Firm": {"c": {...}}}}
    }}

Every function here accepts either format and returns the new (dict)
format, so the rest of the code only deals with dicts. The functions are
idempotent: normalizing data that is already normalized changes nothing.
In the returned variable definitions, each one also carries its own
"var_name", so code that reads var["var_name"] keeps working.
"""


def normalize_parameters(parameters):
    """ Returns the scenario parameters as {parameter_name: value} """
    if not parameters:
        return {}
    if isinstance(parameters, dict):
        return dict(parameters)
    return {param['parameter_name']: param['parameter_value']
            for param in parameters}


def normalize_vars(vars_def, owner=""):
    """ Returns the variables of one entity as {var_name: var_def} """
    if not vars_def:
        return {}
    normalized = {}
    if isinstance(vars_def, dict):
        for var_name, var in vars_def.items():
            normalized[var_name] = {**var, 'var_name': var_name}
    else:
        for var in vars_def:
            var_name = var['var_name']
            if var_name in normalized:
                print(f"Variable {var_name} is defined more than once for {owner}; "
                      "the last definition is used (scenarioFormat.py)")
            normalized[var_name] = dict(var)
    return normalized


def normalize_entities_init(entities_init):
    """ Returns {entity_type: {var_name: var_def}} """
    if not entities_init:
        return {}
    return {entity_type: normalize_vars(vars_def, entity_type)
            for entity_type, vars_def in entities_init.items()}


def normalize_scenario(scenario_def):
    """ Returns one scenario definition in the dict format """
    return {
        'scenario_type': scenario_def.get('scenario_type', 'Scenario'),
        'scenario_parameters': normalize_parameters(
            scenario_def.get('scenario_parameters')),
        'scenario_variables': normalize_entities_init(
            scenario_def.get('scenario_variables')),
        'spaces_init': normalize_entities_init(
            scenario_def.get('spaces_init')),
        'agents_init': normalize_entities_init(
            scenario_def.get('agents_init')),
    }


def normalize_scenarios(scenarios):
    """
    Returns {scenario_name: scenario_def} from either the old list
    of scenarios or the new dict of scenarios
    """
    if not scenarios:
        return {}
    if isinstance(scenarios, dict):
        return {name: normalize_scenario(scenario_def)
                for name, scenario_def in scenarios.items()}
    normalized = {}
    for scenario_def in scenarios:
        name = scenario_def['scenario_name']
        if name in normalized:
            print(f"Scenario {name} is defined more than once; "
                  "the last definition is used (scenarioFormat.py)")
        normalized[name] = normalize_scenario(scenario_def)
    return normalized


def normalize_scenarios_defs(scenarios_defs):
    """ Normalizes the whole content of a scenarios json file """
    if not isinstance(scenarios_defs, dict):
        return scenarios_defs
    normalized = dict(scenarios_defs)
    normalized['scenarios'] = normalize_scenarios(scenarios_defs.get('scenarios'))
    return normalized
