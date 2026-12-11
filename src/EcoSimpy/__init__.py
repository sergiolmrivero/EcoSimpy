# -*- coding: utf-8 -*-
"""
EcoSimpy - ABM engine for economic simulation in Python

EcoSimpy runs batch agent-based simulations (ABM). A model is described in
JSON files and implemented in two user modules (agents.py and spaces.py);
the engine creates the agents and spaces, runs the scenarios step by step
and writes the observed variables to parquet files.

Simulation application
----------------------
A simulation is a directory (the "app") with:

    config.json                 paths of the app (generate it with make_config_json)
    agents.py                   agent classes (subclasses of DiscreteEventAgent, ...)
    spaces.py                   space classes (subclasses of Space)
    models/model.json           simulation name, schedule, spaces and agent populations
    scenarios/scenarios.json    scenarios: parameters and variables of the
                                scenario, of the spaces and of the agents
    runs/                       observation files (parquet) of the runs

Classes are found by name: "agent_type" in model.json is a class of
agents.py and "space_type" a class of spaces.py. model.json and
scenarios.json accept an old format (lists) and a new one (dicts keyed by
name); both are normalized to the new format when they are read.

Running a simulation
--------------------
    from EcoSimpy import Simulation, make_config_json

    make_config_json("path/to/app")     # once, writes path/to/app/config.json
    sim = Simulation("path/to/app")     # reads config, model and scenarios
    sim.execute_simulation()            # initialize_simulation() + run_simulation()

initialize_simulation creates, in this order, the observers definitions,
the schedule, the scenarios, the spaces, the agents and the observers.
Only the agent types that have variables in "agents_init" (first scenario)
are created. run_simulation executes every scenario: for each scenario the
spaces and agents variables are initialized, then the schedule runs
"no_of_runs" runs of "no_of_steps" steps. In each step every agent acts
(dev_step: step() and its observers) and then every space is updated
(dev_update: update() and its observers). At the end the observers close
their files. With a seed, the random generators are seeded again at the
start of each scenario and run (Simulation.seed_run).
execute_simulation(parallel_runs=N) / run_simulation(parallel_runs=N)
executes the runs of the scenarios with reset_each_run in N processes and
gives the same observation files as the serial execution with the same
seed (the main script must be under if __name__ == "__main__":).

Modules
-------
simulation      Simulation: reads config.json, model.json and scenarios.json,
                creates all components, runs the scenarios and keeps the
                agents by name, by type and by role (agents_of_type,
                agents_of_role, enter_simulation, exit_simulation,
                mixed_agents, mixed_spaces, ...).
schedule        Schedule (interface) and its implementations:
                MixedSchedule (agents and spaces in random order each step)
                and EventSchedule (discrete events in a priority queue,
                step_unit "step" or "time"; step ticks run the
                MixedSchedule models unchanged; periodic sampling observes
                the EventAgents; observers get a sim_time column;
                execution "serial", "two_phase" (batches executed in a
                decision phase and a commit phase) or "threads" (the
                decision phase in a thread pool); check_parallel warns
                (ParallelOrderWarning) when a batch depends on its order). ScheduleCreator builds the schedule of
                model.json.
scenario        Scenario: parameters (no_of_runs, no_of_steps, step_unit,
                step_interval, reset_each_run, reset_spaces_each_run, and any
                other) and variables of
                a scenario; initializes the spaces variables (spaces_init, by
                space name or type) and the agents variables (agents_init, by
                agent type) and executes the runs. ScenarioCreator builds the
                scenarios of scenarios.json.
agent           Agent (name, type, role, spaces, alive state, variables),
                DiscreteEventAgent (acts once per step and informs the
                observers of its type and role) and EventAgent (acts
                through the events it schedules: on_start, schedule,
                schedule_at; observed by the sampling of EventSchedule).
                AgentPopulationCreator creates the populations of model.json,
                grouped by agent_type and agent_role; AgentCreator creates a
                single agent.
space           Space: where agents interact (enter, exit, update, variables
                and observers). SpaceCreator builds the spaces of model.json.
event           Event: a scheduled action (time, priority, action, agent,
                args, kwargs), ordered by time and priority, with a unique
                event_id; can be cancelled, deactivated and executed.
entityVars      EntityVar: a variable definition, deterministic ("var_value")
                or stochastic ("var_dist": a dict {"distribution": name,
                "parameters": {...}} drawn by probDistributions, or, in the
                old format, an expression evaluated with numpy as np, e.g.
                "np.random.uniform(0, 1)"). EntityVarsCreator creates the
                variables of a scenario for each entity type.
probDistributions
                The distributions of var_dist as functions (normal, uniform,
                lognormal, exponential, beta, gamma, triangular, bernoulli,
                binomial, poisson, randint, choice, multinomial), with the
                parameters of np.random; generate_value draws one value.
observer        Observer: records the observed variables of the agents of a
                type and role, or of a space, in a zstd-compressed parquet
                file (runs/<simulation>_<observer>_<time>.parquet), written in
                blocks while the simulation runs. ObserverCreator builds the
                observers: one per agent_type + agent_role and one per space
                with "has_observer" true; the observed variables are those
                with "observed" true in scenarios.json.
modelFormat     Normalization of model.json (schedule, spaces, agents and
                simulation parameters) to the dict format; default agent role
                (DEFAULT_ROLE) and grouping of agents by type and role.
scenarioFormat  Normalization of scenarios.json (parameters and variables of
                scenarios, spaces and agents) to the dict format.
make_config_json
                make_config_json and generate_config_file: write the
                config.json of an app (paths of runs, results, analisys,
                models and scenarios).
"""
import datetime

__title__ = 'EcoSimpy'
__version__ = '0.2.0'
__license__ = 'GPL-3.0'
__copyright__ = 'Copyright %s Sergio Rivero' % datetime.date.today().year


# Simulation class
from .simulation import Simulation

# Schedule-related classes
from .schedule import (Schedule, EventSchedule, MixedSchedule, ScheduleCreator,
                       ParallelOrderWarning, gil_enabled)

# Scenario-related classes
from .scenario import Scenario, ScenarioCreator

# Agent-related classes
from .agent import Agent, DiscreteEventAgent, EventAgent, AgentPopulationCreator, AgentCreator

# Space-related classes
from .space import Space, SpaceCreator

# Events
from .event import Event

# Entity variables (agents, spaces and scenarios)
from .entityVars import EntityVarsCreator, EntityVar
from .scenarioFormat import normalize_scenarios_defs, normalize_scenarios
from .modelFormat import normalize_model_defs, DEFAULT_ROLE

# Observer-related classes
from .observer import Observer, ObserverCreator

# Utils
from .make_config_json import make_config_json, generate_config_file
