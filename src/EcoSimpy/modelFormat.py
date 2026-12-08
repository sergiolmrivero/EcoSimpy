#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Normalization of model definitions (model.json).

Two formats are accepted:

Old format (lists):

    {"simulation_name": "KlSch",
     "simulation_parameters": [],
     "model_name": "Kaldor_Schumpeter",
     "schedule": [{"schedule_type": "MixedSchedule",
                   "schedule_name": "MyMxSchd"}],
     "spaces": [{"space_type": "Market", "space_name": "Market",
                 "has_observer": true}],
     "agents_classes": ["Firm"],
     "agents": [{"agent_type": "Firm", "agent_prefix": "Firm",
                 "agent_spaces": ["Market"],
                 "no_of_agents": 100, "has_observer": true}]}

New format (dicts only, names are the keys):

    {"simulation_name": "KlSch",
     "model_name": "Kaldor_Schumpeter",
     "simulation_parameters": {},
     "schedule": {"MyMxSchd": {"schedule_type": "MixedSchedule"}},
     "spaces": {"Market": {"space_type": "Market", "has_observer": true}},
     "agents": {"Firm": {"agent_type": "Firm",
                         "agent_role": "producer",
                         "agent_spaces": {"Market": true},
                         "no_of_agents": 100, "has_observer": true}}}

In the new format the key of "schedule" is the schedule_name, the key of
"spaces" is the space_name and the key of "agents" is the agent_prefix.
"agent_type" and "space_type" default to the key when omitted.

"agent_role" (optional, both formats) is the role of the agents of a
population. When omitted it is DEFAULT_ROLE. Populations with the same
agent_type and different roles are kept apart by group_agents_by_type_and_role.

Every function here accepts either format and returns the new (dict)
format. The functions are idempotent. In the returned definitions each
entry also carries its own name (schedule_name, space_name, agent_prefix),
so code that reads those fields keeps working.
"""

DEFAULT_ROLE = 'default'


def _by_name(defs, name_field, what):
    """ Converts a list of definitions into {name: definition} """
    if not defs:
        return {}
    if isinstance(defs, dict):
        return {name: {**a_def, name_field: name} for name, a_def in defs.items()}
    normalized = {}
    for a_def in defs:
        name = a_def[name_field]
        if name in normalized:
            print(f"{what} {name} is defined more than once; "
                  "the last definition is used (modelFormat.py)")
        normalized[name] = dict(a_def)
    return normalized


def normalize_simulation_parameters(parameters):
    """ Returns the simulation parameters as {parameter_name: value} """
    if not parameters:
        return {}
    if isinstance(parameters, dict):
        return dict(parameters)
    return {param['parameter_name']: param['parameter_value']
            for param in parameters}


def normalize_schedule(schedule_def):
    """ Returns {schedule_name: schedule_def} """
    if isinstance(schedule_def, dict) and 'schedule_type' in schedule_def:
        # a single schedule given directly (not keyed by name)
        schedule_def = [schedule_def]
    return _by_name(schedule_def, 'schedule_name', 'Schedule')


def normalize_spaces(spaces_def):
    """ Returns {space_name: space_def} """
    spaces = _by_name(spaces_def, 'space_name', 'Space')
    for name, space_def in spaces.items():
        space_def.setdefault('space_type', name)
    return spaces


def normalize_agent_spaces(agent_spaces):
    """ Returns {space_name: True} from a list or a dict of spaces """
    if not agent_spaces:
        return {}
    if isinstance(agent_spaces, str):
        return {agent_spaces: True}
    if isinstance(agent_spaces, dict):
        return dict(agent_spaces)
    return {space_name: True for space_name in agent_spaces}


def normalize_agent_def(agent_def, agent_prefix=None):
    """ Returns one agent definition in the dict format """
    normalized = dict(agent_def)
    if agent_prefix is not None:
        normalized['agent_prefix'] = agent_prefix
    normalized.setdefault('agent_type', normalized.get('agent_prefix'))
    normalized.setdefault('agent_prefix', normalized.get('agent_type'))
    normalized['agent_role'] = normalized.get('agent_role') or DEFAULT_ROLE
    normalized['agent_spaces'] = normalize_agent_spaces(normalized.get('agent_spaces'))
    return normalized


def normalize_agents(agents_def):
    """ Returns {agent_prefix: agent_def} """
    if not agents_def:
        return {}
    if isinstance(agents_def, dict):
        return {prefix: normalize_agent_def(a_def, prefix)
                for prefix, a_def in agents_def.items()}
    agents = _by_name([normalize_agent_def(a_def) for a_def in agents_def],
                      'agent_prefix', 'Agent population')
    return agents


def group_agents_by_type_and_role(agents_def):
    """ Returns {agent_type: {agent_role: {agent_prefix: agent_def}}}

    The order of the definitions is kept: the types appear in the order of
    their first population, and the roles of a type in the same way.
    """
    groups = {}
    for agent_prefix, agent_def in normalize_agents(agents_def).items():
        (groups.setdefault(agent_def['agent_type'], {})
               .setdefault(agent_def['agent_role'], {}))[agent_prefix] = agent_def
    return groups


def active_spaces(agent_spaces):
    """ Names of the spaces an agent enters (values set to false are skipped) """
    return [name for name, active in normalize_agent_spaces(agent_spaces).items()
            if active]


def normalize_model_defs(model_defs):
    """ Normalizes the whole content of a model json file """
    if not isinstance(model_defs, dict):
        return model_defs
    normalized = dict(model_defs)
    # agents_classes only repeated the agent types of "agents"
    normalized.pop('agents_classes', None)
    normalized['simulation_parameters'] = normalize_simulation_parameters(
        model_defs.get('simulation_parameters'))
    normalized['schedule'] = normalize_schedule(model_defs.get('schedule'))
    normalized['spaces'] = normalize_spaces(model_defs.get('spaces'))
    normalized['agents'] = normalize_agents(model_defs.get('agents'))
    return normalized
