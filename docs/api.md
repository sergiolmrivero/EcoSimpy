# EcoSimpy API Reference

**English** | [Português](api.pt-BR.md)

This reference covers the public API of EcoSimpy **0.3.0**. Items marked
**(new in 0.3.0)** or **(new in 0.2.0)** did not exist in earlier versions.

## Contents

- [Overview](#overview)
  - [Simulation lifecycle](#simulation-lifecycle)
  - [Conventions](#conventions)
- [Application files](#application-files)
  - [config.json](#configjson)
  - [model.json](#modeljson)
  - [scenarios.json](#scenariosjson)
  - [Variable definition](#variable-definition)
- [Writing a model](#writing-a-model)
- [Observation files](#observation-files)
- [Module reference](#module-reference)
  - [EcoSimpy (package)](#ecosimpy-package)
  - [simulation](#simulation)
  - [schedule](#schedule)
  - [scenario](#scenario)
  - [agent](#agent)
  - [space](#space)
  - [event](#event)
  - [entityVars](#entityvars)
  - [probDistributions](#probdistributions)
  - [observer](#observer)
  - [modelFormat](#modelformat)
  - [scenarioFormat](#scenarioformat)
  - [make_config_json](#make_config_json)

---

## Overview

EcoSimpy runs batch agent-based simulations. The engine reads an
*application* directory, builds the model's components and runs every
scenario. It writes the observed variables to parquet files.

```python
from EcoSimpy import Simulation, make_config_json

make_config_json("path/to/app")     # once: writes path/to/app/config.json
sim = Simulation("path/to/app")     # reads config.json, model.json, scenarios.json
sim.execute_simulation()            # initialize_simulation() + run_simulation()
```

The application provides two Python modules:

| Module | Contents |
| ------ | -------- |
| `agents.py` | One class per `agent_type` of `model.json`, a subclass of `DiscreteEventAgent` (or `Agent`). |
| `spaces.py` | One class per `space_type` of `model.json`, a subclass of `Space`. |

### Simulation lifecycle

1. **`Simulation(app_dir)`** reads `config.json`, `model.json` and
   `scenarios.json` and normalizes them to the dict format. It deletes the
   old `.csv` and `.parquet` files in `runs/` (`clean_run=True`) and puts the
   app directory on `sys.path`, so `agents` and `spaces` can be imported.
2. **`initialize_simulation()`** creates the components in this order:
   observer definitions, schedule, scenarios, spaces (with their variables),
   agents (with their variables) and observers. Spaces and agents take
   their initial variables from the **first** scenario.
3. **`run_simulation()`** runs every scenario in the order of the file.
   - `pre_scenario()` sets the scenario's parameters and variables and
     draws the variables of the spaces and of the agents.
   - Then the scenario does `no_of_runs` runs. Before each run, the agents'
     variables (and, with `reset_spaces_each_run`, the spaces' variables)
     are drawn again when `reset_each_run` is true. With a seed, the random
     generators are seeded again at the start of each scenario and of each
     run (`Simulation.seed_run`).
   - With `run_simulation(parallel_runs=N)`, the runs are executed in `N`
     processes (see [Parallel runs](#parallel-runs)).
   - In each run the schedule does `no_of_steps` steps (from `0`, in
     increments of `step_interval`).
   - In each step every agent calls `dev_step(step)`, which runs `step()` and
     records the agent's observation. Then every space calls
     `dev_update(step)`, which runs `update()` and records the space's
     observation.
4. **`post_simulation()`** closes the observers, which write their last rows.

### Conventions

- **Two file formats.** `model.json` and `scenarios.json` accept an old
  format (lists of definitions) and a new format (dicts keyed by name). Every
  reader normalizes to the new format, and the normalization functions are
  idempotent.
- **Classes are found by name.** `agent_type` is a class of `agents.py` and
  `space_type` is a class of `spaces.py`. `schedule_type`, `scenario_type`
  and `observer_type` name classes of EcoSimpy itself.
- **Agent types.** The engine creates only the agent types that have
  variables in `agents_init` of the first scenario.
- **Roles.** Each population of agents has a role (`agent_role`). When none is
  given it is `DEFAULT_ROLE` (`"default"`). Agents and observers are kept by
  type and by role.
- **Missing items.** Most lookups that find nothing (an unknown agent type,
  variable or space) print a message ending with the module name, such as
  `(simulation.py)`, and return `None` or `{}` instead of raising. The
  exceptions are noted below.

---

## Application files

```text
app/
├── config.json               # paths of the app (make_config_json writes it)
├── agents.py                 # agent classes
├── spaces.py                 # space classes
├── models/model.json         # simulation, schedule, spaces and agent populations
├── scenarios/scenarios.json  # parameters and variables of each scenario
└── runs/                     # observation files (parquet)
```

### config.json

[`make_config_json`](#make_config_json) writes this file. Every path is
absolute. The directory paths end with the path separator, because the
engine joins them to file names by string concatenation.

```json
{
  "Description": "Configuration file for EcoSimpy simulation",
  "License": "GPL-3.0",
  "paths": {
    "app": "/home/user/app",
    "runs": "/home/user/app/runs/",
    "results": "/home/user/app/results/",
    "analisys": "/home/user/app/analisys/",
    "models": "/home/user/app/models/",
    "scenarios": "/home/user/app/scenarios/"
  }
}
```

| Key | Used for |
| --- | -------- |
| `paths.app` | Added to `sys.path`; holds `agents.py` and `spaces.py`. |
| `paths.models` | Directory of `model.json`. |
| `paths.scenarios` | Directory of `scenarios.json`. |
| `paths.runs` | Directory of the observation files. |
| `paths.results`, `paths.analisys` | Written for the application's own use; the engine does not read them. |

### model.json

New format:

```json
{
  "simulation_name": "KlSch",
  "model_name": "Kaldor_Schumpeter",
  "simulation_parameters": {},
  "schedule": {"MyMxSchd": {"schedule_type": "MixedSchedule"}},
  "spaces": {
    "Market": {"space_type": "Market", "has_observer": true}
  },
  "agents": {
    "Firm": {
      "agent_type": "Firm",
      "agent_role": "producer",
      "agent_spaces": {"Market": true},
      "no_of_agents": 100,
      "has_observer": true
    }
  }
}
```

| Key | Type | Description |
| --- | ---- | ----------- |
| `simulation_name` | str | Name of the simulation. It is used in the observation file names and in the `simulation` column. |
| `model_name` | str | Name of the model (`Simulation.model_name`). |
| `simulation_parameters` | dict | Kept in `Simulation.json_model_defs`. The engine uses only `seed` (int, optional; see `Simulation.seed`) and `parallel_runs` (int, optional; see `run_simulation`). The old format is a list of `{"parameter_name", "parameter_value"}`. |
| `schedule` | dict | `{schedule_name: {"schedule_type": ...}}`. `schedule_type` is `MixedSchedule` or `EventSchedule`. The other keys are parameters of the schedule (e.g. `ticks`, `tie_break` of `EventSchedule`). If several schedules are given, the last one is used. |
| `spaces` | dict | `{space_name: space_def}`. |
| `spaces.*.space_type` | str | Class of `spaces.py`. Defaults to the space name. |
| `spaces.*.has_observer` | bool | Creates an observer for the space (default `false`). |
| `agents` | dict | `{agent_prefix: population_def}`, one entry per population. |
| `agents.*.agent_type` | str | Class of `agents.py`. Defaults to the prefix. |
| `agents.*.agent_role` | str | Role of the agents of the population. Default `"default"`. |
| `agents.*.agent_spaces` | dict \| list | Spaces the agents enter: `{"Market": true}` or `["Market"]`. Entries set to `false` are skipped. |
| `agents.*.no_of_agents` | int | Population size. The agents are named `<agent_prefix>_<n>`, with `n` from `0`. |
| `agents.*.has_observer` | bool | Creates an observer for the agents of this type and role (default `false`). |

In the old format, `schedule`, `spaces` and `agents` are lists, and each item
carries its name (`schedule_name`, `space_name`, `agent_prefix`). The old
format's `agents_classes` key is ignored.

### scenarios.json

New format:

```json
{
  "scenarios": {
    "Scenario1": {
      "scenario_type": "Scenario",
      "scenario_parameters": {
        "no_of_runs": 3,
        "no_of_steps": 60,
        "step_unit": "step",
        "step_interval": 1,
        "reset_each_run": true
      },
      "scenario_variables": {
        "Scenario": {"omega": {"var_type": "deterministic", "var_value": 0.4}}
      },
      "spaces_init": {
        "Market": {"avg_price": {"var_value": 0.0, "observed": true}}
      },
      "agents_init": {
        "Firm": {
          "cash": {
            "var_type": "stochastic",
            "var_dist": {"distribution": "lognormal",
                         "parameters": {"mean": 6.36, "sigma": 0.05}},
            "observed": true
          }
        }
      }
    }
  }
}
```

| Key | Description |
| --- | ----------- |
| `scenario_type` | Scenario class. Only `"Scenario"` is available (the default). |
| `scenario_parameters` | Each parameter becomes an attribute of the `Scenario`. The engine reads `no_of_runs` (default `1`), `no_of_steps` (`10`), `step_unit` (`"step"`; with `EventSchedule` also `"time"`, continuous time), `step_interval` (`1`), `reset_each_run` (`false`) and `reset_spaces_each_run` **(new in 0.3.0)** (`false`: with `reset_each_run`, also draw the spaces' variables again at each run). Any other parameter is set as well. |
| `scenario_variables` | `{group: {var_name: var_def}}`. Each variable becomes an attribute of the `Scenario`; the group name (e.g. `"Scenario"`) is not used. |
| `spaces_init` | `{space name or space type: {var_name: var_def}}`. An entry for the space name takes precedence over one for its type. |
| `agents_init` | `{agent_type: {var_name: var_def}}`. Every agent of the type gets the variables. A stochastic variable is drawn separately for each agent. |

In the old format, `scenarios` is a list whose items carry `scenario_name`,
`scenario_parameters` is a list of `{"parameter_name", "parameter_value"}`,
and each group of variables is a list of variable definitions, each with its
`var_name`.

### Variable definition

| Key | Description |
| --- | ----------- |
| `var_type` | `"deterministic"` (default) or `"stochastic"`. |
| `var_value` | Value of a deterministic variable. |
| `var_dist` | Distribution of a stochastic variable. See below. |
| `observed` | `true`: the variable is a column of the observer of the agent type or space. Default `false`. |
| `description` | Free text. The engine ignores it. |
| `var_name` | Old format only: the variable name. |

A `var_dist` has one of two forms:

- **Description** **(new in 0.2.0)**: a dict
  `{"distribution": <name>, "parameters": <dict or list>}`. The value is drawn by a
  function of [`probDistributions`](#probdistributions) and no code is
  evaluated:

  ```json
  {"distribution": "lognormal", "parameters": {"mean": 1.608, "sigma": 0.05}}
  {"distribution": "uniform", "parameters": [0, 1]}
  {"distribution": "bernoulli", "parameters": {"p": 0.08}}
  ```

- **Expression** (old format): a Python expression evaluated with `eval`,
  with numpy available as `np`, e.g. `"np.random.uniform(0, 1)"`. Use it
  only with trusted files. `utils/convert_var_dist.py` converts expressions
  to descriptions.

Both forms draw from numpy's global generator (`np.random`), so
`np.random.seed(...)` (or a simulation `seed`) makes the variables reproducible. With the same seed,
both forms give the same values.

---

## Writing a model

Agent classes are built by the engine with
`AgentClass(simulation, scenario, agent_number, agent_def)`. If you override
`__init__`, keep that signature and call `super().__init__`. Space classes
are built with `SpaceClass(simulation, name)`.

```python
# agents.py
from EcoSimpy import DiscreteEventAgent


class Firm(DiscreteEventAgent):
    def step(self):
        # variables of agents_init are attributes of the agent
        market = self.get_a_space("Market")
        omega = self.active_scenario.omega          # scenario variable
        self.cash = self.cash * (1 + omega * market.avg_price)
```

```python
# spaces.py
from EcoSimpy import Space


class Market(Space):
    def update(self):
        # self.agents: {agent_name: agent} of the agents in this space
        prices = [agent.cash for agent in self.agents.values()]
        self.avg_price = sum(prices) / len(prices) if prices else 0.0
```

What an agent can use:

| Attribute or method | Meaning |
| ------------------- | ------- |
| `self.name`, `self.type`, `self.role` | Name (`<prefix>_<n>`), class name and role. |
| `self.simulation` (alias `self.model`) | The `Simulation`, to reach other agents (`agents_of_type`, `agents_of_role`) and spaces (`simulation.spaces`). |
| `self.active_scenario` | The running `Scenario`. Its parameters and variables are attributes. |
| `self.spaces` | `{space_name: space}` of the spaces the agent is in. |
| `self.my_step` | Current step (`DiscreteEventAgent`). |
| `self.set_dead()` | Removes the agent from the simulation. |

---

## Observation files

There is one observer for each agent type and role with `has_observer: true`
in at least one of its populations. There is also one observer for each
space with `has_observer: true`.

| Observer | Name | Records |
| -------- | ---- | ------- |
| Agents of the default role | `<agent_type>_obs1` | One row per agent, after the agent's `step()`. |
| Agents of another role | `<agent_type>_<agent_role>_obs1` | Same. |
| Space | `<space_name>_obs1` | One row per step, after the space's `update()`. |

The observed variables are those with `observed: true` in the first
scenario. Each observer writes
`runs/<simulation_name>_<observer_name>_<YYYY-MM-DDTHH_MM>.parquet`, a
zstd-compressed file written in blocks of `Observer.DEFAULT_FLUSH_ROWS`
(100 000) rows while the simulation runs.

| Column | Type | Content |
| ------ | ---- | ------- |
| `simulation` | string | `simulation_name`. |
| `observer` | string | Observer name. |
| `scenario` | string | Scenario name. |
| `run` | int64 | Run number, from `0`. |
| `step` | int64 | Step. |
| `sim_time` | float64 | Simulation time (`EventSchedule.now`) of the observation. Only with `EventSchedule`. **(new in 0.3.0)** |
| `time` | string | Wall-clock time of the observation (ISO, minutes). |
| `agent_name` / `space_name` | string | Observed entity. |
| `agent_role` | string | Agent observers only. |
| *one column per observed variable* | float64 for numbers; other types as given | A variable the entity does not have is null. |

```python
import pandas as pd
df = pd.read_parquet("runs/KlSch_Firm_obs1_2026-12-11T10_30.parquet",
                     columns=["scenario", "run", "step", "agent_name", "cash"])
```

---

## Module reference

### EcoSimpy (package)

Names importable directly from `EcoSimpy`:

| Name | Defined in |
| ---- | ---------- |
| `Simulation` | [simulation](#simulation) |
| `Schedule`, `EventSchedule`, `MixedSchedule`, `ScheduleCreator` | [schedule](#schedule) |
| `Scenario`, `ScenarioCreator` | [scenario](#scenario) |
| `Agent`, `DiscreteEventAgent`, `EventAgent`, `AgentPopulationCreator`, `AgentCreator` | [agent](#agent) |
| `Space`, `SpaceCreator` | [space](#space) |
| `Event` | [event](#event) |
| `EntityVarsCreator`, `EntityVar` | [entityVars](#entityvars) |
| `normalize_scenarios_defs`, `normalize_scenarios` | [scenarioFormat](#scenarioformat) |
| `normalize_model_defs`, `DEFAULT_ROLE` | [modelFormat](#modelformat) |
| `Observer`, `ObserverCreator` | [observer](#observer) |
| `make_config_json`, `generate_config_file` | [make_config_json](#make_config_json) |

Metadata: `__title__` (`"EcoSimpy"`), `__version__`, `__license__`
(`"GPL-3.0"`), `__copyright__`.

The other modules are imported as `from EcoSimpy import probDistributions`
or `from EcoSimpy.modelFormat import normalize_agents`.

---

### simulation

#### `class Simulation(app_dir, config_file="config.json", model_file="model.json", scenarios_file="scenarios.json", clean_run=True, seed=None)`

A batch simulation. It reads the application files, creates and holds every
component, and runs the scenarios.

**Parameters**

| Name | Type | Default | Description |
| ---- | ---- | ------- | ----------- |
| `app_dir` | str | | Application directory, the one that holds `config_file`. On Windows it is joined to `config_file` without a separator, so end it with `\`. |
| `config_file` | str | `"config.json"` | Configuration file name. |
| `model_file` | str | `"model.json"` | Model file name, in `paths.models`. |
| `scenarios_file` | str | `"scenarios.json"` | Scenarios file name, in `paths.scenarios`. |
| `clean_run` | bool | `True` | Delete the `.csv` and `.parquet` files in `paths.runs` before running. |
| `seed` | int | `None` | Random seed. When `None`, the `seed` of `simulation_parameters` (model.json) is used, if any. **(new in 0.3.0)** |

**Raises:** `FileNotFoundError` if a file does not exist;
`json.JSONDecodeError` if a file is not valid JSON; `KeyError` if
`config.json` lacks a path.

**Attributes set by the constructor**

| Attribute | Description |
| --------- | ----------- |
| `simulation_config` | Content of `config.json`. |
| `json_model_defs`, `json_scenarios_defs` | Model and scenarios, normalized to the dict format. |
| `path_to_app`, `path_to_simulation`, `path_to_scenarios`, `path_to_runs` | Paths from `config.json` (`path_to_simulation` is `paths.models`). |
| `model_file`, `scenarios_file` | Full paths of the model and scenarios files. |
| `seed`, `random`, `seeded` | The seed and the `random.Random` it seeds, used to shuffle agents and spaces in `mixed_agents` and `mixed_spaces`. With a seed (argument or `simulation_parameters`), `random` and `np.random` are also seeded, so the same seed gives the same simulation (`seeded` is `True`), and they are seeded again at the start of each scenario and run (`seed_run`). Without one, the seed is `time.time()` and the global generators are not touched. `set_seed(seed)` changes it. |
| `init_args` | `app_dir`, `config_file`, `model_file` and `scenarios_file` given to the constructor (used to create the simulation again in the processes of the parallel runs). **(new in 0.3.0)** |
| `active_scenario` | Running `Scenario` (`None` until `create_scenarios`). |

**Attributes set by `initialize_simulation`**

| Attribute | Description |
| --------- | ----------- |
| `name`, `model_name` | `simulation_name` and `model_name` of `model.json`. |
| `schedule` | The `Schedule`. |
| `scenarios` | `{scenario_name: Scenario}`. |
| `spaces` | `{space_name: Space}`. |
| `agents` | `{agent_name: agent}` of the agents in the simulation. |
| `agents_by_type` | `{agent_type: {agent_name: agent}}`. |
| `agents_by_role` | `{agent_type: {agent_role: {agent_name: agent}}}`. |
| `observers` | `{observer_name: Observer}`. |
| `agent_observers`, `space_observers` | Observers of agents and of spaces. |
| `observers_by_agent` | `{agent_type: {observer_name: Observer}}`. |
| `observers_by_role` | `{agent_type: {agent_role: {observer_name: Observer}}}`. |
| `observers_by_space` | `{space_name: {observer_name: Observer}}`. |
| `agents_init_dict`, `spaces_init` | `agents_init` and `spaces_init` of the first scenario. |

##### Running

| Method | Description |
| ------ | ----------- |
| `execute_simulation(parallel_runs=None)` | `initialize_simulation()` followed by `run_simulation(parallel_runs)`. **(new in 0.3.0)** |
| `initialize_simulation()` | Creates observer definitions, schedule, scenarios, spaces, agents and observers. Raises `ValueError` if the model or scenarios are not loaded, or if there is no scenario. Raises `ModuleNotFoundError` if `agents.py` or `spaces.py` is missing, and `AttributeError` if an `agent_type` or `space_type` is not a class of them. |
| `run_simulation(parallel_runs=None)` | `pre_simulation()`, then `execute_scenario()` of each scenario, then `post_simulation()`. `parallel_runs` (default: `simulation_parameters.parallel_runs`, else `1`): with `N > 1`, the runs are executed in `N` processes (see [Parallel runs](#parallel-runs)). Raises `ValueError` if it is not a positive int. **(new in 0.3.0)** |
| `seed_run(scenario_name, run_nr=None)` | With a seed, seeds `random`, `np.random` and `random` of the simulation with a seed derived from the seed, the scenario and the run (`run_nr=None`: the start of the scenario), and returns it; without a seed, does nothing and returns `None`. Called by `Scenario` at the start of each scenario and run, so a run draws the same numbers whatever the runs before it (and in any process). **(new in 0.3.0)** |
| `runs_are_independent(scenario)` | Static. `True` if the runs of the scenario can be executed in other processes: `reset_each_run` is true or there is only one run. **(new in 0.3.0)** |
| `pre_simulation()` | Hook run before the first scenario. It does nothing; override it in a subclass. |
| `post_simulation()` | Closes every observer and prints the file it wrote. A subclass that overrides it must call `super().post_simulation()`. |

##### Parallel runs

**(new in 0.3.0)** `run_simulation(parallel_runs=N)` with `N > 1` executes the runs in `N`
processes (`concurrent.futures.ProcessPoolExecutor`, start method
`"spawn"`). Each task is one run `(scenario, run_nr)`: the process creates
its own `Simulation` (same files, `clean_run=False`, same seed), calls
`initialize_simulation()`, `pre_simulation()`, the scenario's
`pre_scenario()`, `execute_run(run_nr)`, `post_scenario()` and
`post_simulation()`; its observers write to a temporary directory in
`runs/`. The main process then appends the files, in the order of the
scenarios and runs, to its own observers (`Observer.append_file`), so each
observer writes one file, with the same name and the same rows as a serial
execution with the same seed (except the wall-clock column `time`). The
temporary directory is removed at the end, also on errors.

- Runs that depend on each other (`reset_each_run` false and more than one
  run) are executed serially, in the main process, with a message.
- Without a seed, a seed is drawn and printed, so the simulation can be
  executed again.
- An error in a run is raised in the main process, with a note naming the
  scenario and the run; the runs not started are cancelled.
- The prints and progress bars of the processes are discarded.
- **The script that runs the simulation must protect its code with
  `if __name__ == "__main__":`**: each process imports it again ("spawn").
- Every run starts from the state of a new simulation. In a serial
  execution, what is not a scenario variable (attributes set in
  `__init__`, histories, the variables of the spaces without
  `reset_spaces_each_run`, the state of the scenario variables) passes
  from a run to the next one; the parallel runs do not see it, so such a
  model gives other (statistically equivalent) results. To get the same
  results, reset that state in `pre_run` or keep it in variables.
- `pre_simulation` and `post_simulation` also run in each process.

##### Agents

| Method | Returns | Description |
| ------ | ------- | ----------- |
| `agents_of_type(agent_type)` | dict | `{agent_name: agent}` of the type; `{}` and a message if unknown. |
| `agents_of_role(agent_type, agent_role=DEFAULT_ROLE)` | dict | `{agent_name: agent}` of the type and role; `{}` and a message if unknown. |
| `agents_roles(agent_type)` | list | Roles of the agents of the type. |
| `agents_number()` / `no_of_agents()` | int | Number of agents in the simulation. |
| `agents_of_type_number(agent_type)` | int | Number of agents of the type. Raises `KeyError` if the type is unknown. |
| `check_agent_type(agent_type)` | bool | Whether the type has agents. |
| `mixed_agents()` | generator | The agents in a random order (`self.random`). An agent removed while iterating is skipped. |
| `enter_simulation(agent_name, agent)` | | Adds the agent to `agents`, `agents_by_type` and `agents_by_role`. Called by `Agent.__init__`. |
| `exit_simulation(agent_name)` | | Removes the agent from the three dicts; prints a message if it is not there. |
| `agent_rng(agent_name, scenario_name="", run_nr="")` | `numpy.random.Generator` | A generator derived from the seed (`seed_sequence`), the agent name, the scenario and the run: the same arguments give the same stream. Used by `Agent.rng`. **(new in 0.3.0)** |

`enter_simulation`, `exit_simulation` (and `enter_model`, `exit_model`) are deferred to the end of the batch when called in the decision phase of a two-phase batch (see `EventSchedule`).
| `enter_model(agent_name, agent)` / `exit_model(agent_name)` | | Aliases of `enter_simulation` / `exit_simulation`. |

##### Spaces

| Method | Returns | Description |
| ------ | ------- | ----------- |
| `mixed_spaces()` | generator | The spaces in a random order. |

##### Building steps (called by `initialize_simulation`)

| Method | Description |
| ------ | ----------- |
| `generate_observers_def()` | Builds and returns `observers_def_list`, one definition per observed agent type and role, plus the spaces' observers. |
| `generate_space_observers_def()` | Adds one definition per space with `has_observer`. |
| `agent_observer_name(agent_type, agent_role=DEFAULT_ROLE)` | *Static.* Observer name: `<type>_obs1` or `<type>_<role>_obs1`. |
| `generate_agents_to_create()` | `agents_to_create`: the agent types with variables in `agents_init`. |
| `create_schedule(schedule_def)` | Creates `schedule` with `ScheduleCreator`. |
| `create_scenarios()` | Creates `scenarios` with `ScenarioCreator` and sets the first one as `active_scenario`. |
| `create_spaces()` | Creates `spaces` with `SpaceCreator`, then `create_spaces_vars()`. |
| `create_spaces_vars()` | Sets each space's variables from `spaces_init` (space name first, then type). |
| `create_agents()` | Creates the populations with `AgentPopulationCreator`, then `create_agents_vars()`. Raises `RuntimeError` if the model is not loaded. |
| `create_agents_vars()` | Sets each agent's variables from `agents_init`, drawing a value for each agent. |
| `create_observers(observers_def, path_to_runs)` | Creates the observers with `ObserverCreator` and fills the `observers*` attributes. |

---

### schedule

#### `class Schedule(name, model)`

Base class of the schedules.

| Parameter | Description |
| --------- | ----------- |
| `name` | Schedule name (key in `model.json`). |
| `model` | The `Simulation`. |

Attributes: `name`, `model`, `scenario_name`. Subclasses also set `run_nr`
and `step`, which observers read.

##### `execute(scenario_name, step_unit, step_interval, no_of_steps, run_nr)`

Runs one run of a scenario. In the base class it raises
`NotImplementedError`.

| Parameter | Description |
| --------- | ----------- |
| `scenario_name` | Name of the running scenario. |
| `step_unit` | `"step"` (`EventSchedule` also accepts `"time"`). Any other value raises `Exception`. |
| `step_interval` | Increment between steps. |
| `no_of_steps` | The steps are `range(0, no_of_steps, step_interval)`. |
| `run_nr` | Run number. |

A progress bar (`tqdm`) shows the scenario and run.

#### `class MixedSchedule(name, model)`

In each step, every agent acts in a random order (`Simulation.mixed_agents`),
then every space updates in a random order (`Simulation.mixed_spaces`).
Agents may enter or leave the simulation during a step.

- `get_step()`: returns the current step.

#### `class EventSchedule(name, model, ticks=True, tie_break="fifo", sampling=True, execution="serial", max_workers=None, min_parallel_batch=None, check_parallel=False, check_mode="writes")` **(new in 0.3.0)**

A discrete event simulator. The pending events are in a priority queue,
executed in the order of `time`, then `priority` (lower first), then the
order of scheduling (`tie_break="fifo"`) or a random order drawn from
`Simulation.random` (`tie_break="random"`). `events` is the dict
`{event_id: Event}` of the pending events.

`execute(...)` runs the events with `time < no_of_steps`; the ones left at
the end are discarded, and `now` returns to 0. Events scheduled before
`execute` (between runs) are executed in the run. An event whose `agent` is
dead (`alive` false) is skipped.

**Steps and time.** The steps (ticks) of a run are at the times
`k * step_interval < no_of_steps`, `k = 0, 1, ...`. With `step_unit: "step"`
(`step_interval` must be a whole number) the step of tick `k` is its time,
as in `MixedSchedule`. With `step_unit: "time"` (continuous time;
`step_interval` may be fractional, e.g. `0.25`) the step is the index `k`.
Events may have any time; `now` is the current time and `step` the step of
the last tick at or before it.

**Start of a run.** After the ticks and the sampling are scheduled, the
schedule calls `on_start(now)` of every agent that has it (`EventAgent`),
in the order of `Simulation.agents`.

**Ticks** (`ticks`, default `true`). At each step the schedule calls
`dev_step(step)` of every agent (random order, priority 0) and then
`dev_update(step)` of every space (random order, priority 100), as
`MixedSchedule` does: a model made for `MixedSchedule` gives the same
results (with the same seed). User events at the time of a step run, by
priority, before the agents (`< 0`), with them (`0`, in the order of
scheduling), between agents and spaces (`1`–`99`) or after the spaces
(`> 100`).

**Sampling** (`sampling`, default `true`). At each step, after every other
event of that time, the schedule observes the entities the ticks do not
observe: with ticks, the agents with `sampled_observation` true
(`EventAgent`); without ticks, every agent and every space. The observers of
an `EventSchedule` simulation have a `sim_time` column.

**Execution** (`execution`). `"serial"` (default) executes every event in
turn. `"two_phase"` executes the *batches* in two phases. A batch is the
agents tick, or a group of events with `parallel` true at the same time and
priority. First every item of the batch decides, in the batch order (the
agents tick calls `_dev_decide`, i.e. `step()` / `decide(now)`; an events
batch executes the actions). Meanwhile, the events scheduled go to a buffer
and the structural changes (`enter_simulation`, `exit_simulation`,
`set_dead`, `Space.enter`, `Space.exit`) are deferred. Then the buffered
events are scheduled (in the batch order), the commits run (`_dev_commit`:
`commit(now)` and the observation; for an events batch, `commit(now)` of
each agent, once), and the deferred changes are applied (in the batch order
and, within an item, in the order they were made). An agent whose class overrides `dev_step` runs its whole
`dev_step` in the decision phase.

The contract of a batch item: in the decision phase it only *reads* the
shared state (spaces, other agents) and only *writes* its own state (and
draws from `agent.rng`). A model that follows it gives the same results in
any order of the batch, which is the condition for the parallel execution.
In `"two_phase"` (and `"threads"`), an agent that dies in its step still
acts until the end of the batch.

`"threads"` is `"two_phase"` with the decision phase in a thread pool
(`concurrent.futures.ThreadPoolExecutor`, created at the start of each run
and closed at its end, also after an error). The items of a batch are split
into `max_workers` contiguous chunks (default: the number of CPUs), one task
per chunk; a batch smaller than `min_parallel_batch` (default 64) is decided
in the main thread. The buffered events and the deferred changes are kept per
item and merged in the batch order, so the result does not depend on the
order in which the threads finish: a model that follows the contract gives
the same results as with `"two_phase"` and `"serial"`. The commits, the
observation, the ticks of the spaces and the sampling run in the main
thread; so do the agents whose class overrides `dev_step` (they observe in
it). An error in a thread is raised in the main thread, with a note naming
the agent (the first error in the batch order). At the first run the schedule
prints whether the GIL is enabled (`gil_enabled()`): with the GIL, the
decisions in Python do not run at the same time, and threads only pay off when
`step()` releases the GIL (I/O, some C extensions); with a free-threaded
interpreter (`python3.13t` or later) they run on several cores.

`check_parallel` (debugging, with `"two_phase"` or `"threads"`) checks the
two-phase contract of the batches. `true` checks every batch; an int `N`, the
first `N` batches of each run. When a batch breaks the contract it emits a
`ParallelOrderWarning` and records `(now, step, findings)` in
`order_dependent`. A checked batch is decided in the main thread, in the
batch order (also with `"threads"`), so the check is deterministic and a
model that breaks the contract has no race in it. There are two modes
(`check_mode`):

- `"writes"` (default; cheap, it neither copies nor re-executes anything).
  During the decision phase it records: the attribute writes made by the agent
  of an item on *another* agent, on a space or on the simulation, with the
  author (`"CG_3 wrote HH_12.unemployed"`; the `__setattr__` of their classes
  is wrapped while the batch is decided); the attributes of the spaces and of
  the simulation that are set or whose containers (list, dict, set) change in
  place (`"Market.orders changed in place"`); and the draws from the shared
  generators `random`, `np.random` and `Simulation.random`. It does not see a
  change inside a container of another agent (e.g. `bank.loans.append(...)`)
  or inside a numpy array.
- `"replay"` decides the batch again, in the reversed order, from a copy of
  the state before (the `__dict__` of the agents of the batch and of the
  spaces, with one `copy.deepcopy`, and the generators), compares the two
  results and goes on with the state of the batch order. It finds any order
  dependence of that state, but it copies the state four times per batch and,
  after it, the agents and spaces hold copies of the objects they referenced:
  use it only in small models whose state is kept in the agents and spaces.

| Member | Description |
| ------ | ----------- |
| `schedule_event(an_event)`, `collect_event(an_event)` | Puts an event in the queue. `ValueError` if its time is before `now`. |
| `schedule_at(time, action, *args, priority=0, agent=None, parallel=False, tag=None, **kwargs)` | Creates and schedules an `Event`. Returns it. |
| `schedule_in(delay, action, ...)` | The same, at `now + delay`. |
| `cancel(an_event)`, `cancel_agent_events(agent)` | Cancels one event, or the pending events of an agent (returns how many). |
| `pending(agent=None, tag=None)`, `peek_time()` | Pending events in order of execution (only those of `agent` / with `tag`, when given); time of the next one (`None` if none). |
| `run_until(end_time)`, `clear()` | Executes the events before `end_time`; discards the pending events. |
| `now`, `step`, `get_step()`, `run_nr`, `scenario_name`, `current_event`, `running` | Current time, current step (tick), run, scenario, executing event and whether a run is executing. |
| `ticks`, `sampling`, `tie_break`, `execution` | The parameters. |
| `run_batch(decisions, commits=())`, `defer(action, *args)`, `deciding` | Executes a batch in two phases (lists of callables; the decisions in the pool with `"threads"`); defers `action(*args)` to the end of the batch; `True` in the decision phase. In the decision phase `cancel` marks the event at once and removes it from `events` at the end of the batch. |
| `max_workers`, `min_parallel_batch`, `check_parallel`, `check_mode`, `order_dependent` | The parallel parameters; the batches found by `check_parallel` to depend on the order. `current_event` is the event executed by the calling thread. |

#### `class ParallelOrderWarning(RuntimeWarning)`, `gil_enabled()` **(new in 0.3.0)**

The warning of `check_parallel`; `gil_enabled()` is `True` when the GIL of the
interpreter is enabled.

#### `class ScheduleCreator(model, schedule_def)`

Creates the schedule from the `schedule` definition of `model.json` (either
format). `schedule_type` must name a class of this module (`MixedSchedule`
or `EventSchedule`); the other keys of the definition are passed to the
class as keyword arguments. An unknown name prints a message and raises
`AttributeError`. The schedule is in `provided_schedule`. When there are several, the last one is used.

---

### scenario

#### `class Scenario(simulation, name, parameters, variables, agents_init, spaces_init)`

A scenario: its parameters, its variables, and the initial variables of the
spaces and agents. Each parameter and each scenario variable is an attribute
of the object, e.g. `scenario.no_of_runs` or `scenario.omega`.

| Parameter | Description |
| --------- | ----------- |
| `simulation` | The `Simulation`. |
| `name` | Scenario name. |
| `parameters` | `scenario_parameters` (dict or old list). |
| `variables` | `scenario_variables`. |
| `agents_init` | `agents_init`. |
| `spaces_init` | `spaces_init`. |

Default parameters: `no_of_runs=1`, `no_of_steps=10`, `step_unit="step"`,
`step_interval=1`, `reset_each_run=False`, `reset_spaces_each_run=False`.

Other attributes: `scenario_vars` (`{var_name: EntityVar}`),
`agents_vars_generator` and `spaces_vars_generator` (`EntityVarsCreator`),
`schedule`, `agents_vars` and `spaces_vars` (set when the scenario runs).

##### Running

| Method | Description |
| ------ | ----------- |
| `execute_scenario()` | `pre_scenario()`; `execute_run(run_nr)` for each run; finally `post_scenario()`. |
| `execute_run(run_nr)` | One run: seeds the generators for the run (`Simulation.seed_run`), calls `pre_run()` if `reset_each_run`, then `run(run_nr)`. **(new in 0.3.0)** |
| `pre_scenario()` | Seeds the generators for the scenario (`Simulation.seed_run`), sets the parameters and variables again, takes the simulation's schedule, and draws the variables of the spaces and of the agents. |
| `pre_run()` | Draws the agents' variables again (and, first, the spaces' variables, if `reset_spaces_each_run`: the order of `pre_scenario`). The scenario variables are not reset. |
| `run(run_nr)` | Runs one run: `schedule.execute(name, step_unit, step_interval, no_of_steps, run_nr)`. |
| `run_threaded(run_nr)` | Like `run`, but in a thread pool, waiting for the run to end. |
| `post_scenario()` | Hook run after the last run. It does nothing. |

##### Variables

| Method | Description |
| ------ | ----------- |
| `initialize_parameters()` | Sets each parameter as an attribute. |
| `create_variables(variables)` | Creates the `EntityVar`s of `scenario_variables` in `scenario_vars`. |
| `initialize_variables()` | Sets each scenario variable as an attribute, drawing stochastic ones again. |
| `get_scenario_variable(var_name)` | Value of a parameter or variable; `None` and a message if absent. |
| `initialize_schedule()` | `self.schedule = simulation.schedule`. |

##### Agents and spaces

| Method | Description |
| ------ | ----------- |
| `initialize_agents()` | For each type in `agents_init`, sets the scenario as each agent's `active_scenario` and draws its variables. |
| `initialize_one_agent_vars(agent)` | Draws the variables of one agent (e.g. one created during the run) and sets its scenario. Call it after `initialize_agents`. |
| `initialize_one_var(var_name, agent_type, agent)` | Draws one variable of one agent. |
| `init_an_agent_vars(agent, agent_vars)` | Sets `agent_vars` (`{var_name: EntityVar}`) in the agent. |
| `initialize_spaces()` | Draws the variables of each space (by name, else by type). |
| `vars_of_space(space)` | `{var_name: EntityVar}` of a space. |
| `initialize_one_space_vars(space)` | Draws the variables of one space. |
| `initialize_one_space_var(var_name, space_name, space)` | Draws one variable of one space. |
| `init_a_space_vars(space, space_vars)` | Sets `space_vars` in the space. |

#### `class ScenarioCreator(simulation, scenarios_def)`

Creates `scenarios` (`{scenario_name: Scenario}`) from the `scenarios` of
`scenarios.json` (either format). `scenario_type` must name a class of this
module (`"Scenario"`).

---

### agent

#### `class Agent(simulation, scenario=None, agent_number=None, agent_def=None)`

Base class of the agents. On creation the agent joins the simulation
(`simulation.enter_simulation`) and the spaces of `agent_spaces`, and is set
alive.

| Parameter | Description |
| --------- | ----------- |
| `simulation` | The `Simulation`. |
| `scenario` | The active `Scenario`. |
| `agent_number` | Number of the agent in its population. |
| `agent_def` | Population definition (`agent_type`, `agent_prefix`, `agent_role`, `agent_spaces`, ...). |

**Attributes:** `name` (`<agent_prefix>_<agent_number>`), `type`, `role`,
`simulation` and `model` (the same object), `active_scenario`, `spaces`
(`{space_name: Space}`), `alive`, plus one attribute per variable.

| Method | Returns | Description |
| ------ | ------- | ----------- |
| `step()` | | The agent's behaviour in a step. It does nothing here; override it. |
| `enter_space(space_name)` | | Enters a space of the simulation. Raises `KeyError` if there is none. A missing space in `agent_spaces` at creation only prints a message. |
| `get_a_space(space_name)` | Space | A space the agent is in. Raises `KeyError` otherwise. |
| `get_attribute(attribute_name)` | any | Value of an attribute; `None` and a message if absent. |
| `create_var(a_var_name, a_var_value)` | | Sets an attribute. |
| `set_active_scenario(a_scenario)` | | Sets `active_scenario`. |
| `set_alive()` | | `alive = True`. |
| `set_dead()` | | `alive = False` and removes the agent from the simulation. The agent stays in its spaces; call `space.exit(name)` to remove it there. In the decision phase of a two-phase batch, it happens at the end of the batch. |
| `rng` | `numpy.random.Generator` | Random generator of the agent. Its stream depends only on the seed, the agent name, the scenario and the run, not on the order of execution; a new stream starts at each run. Use it (not `random`, `np.random` or `simulation.random`) in the decision phase of a two-phase batch. **(new in 0.3.0)** |
| `is_alive()` | bool | `alive`. |
| `executionLoop()` | | Calls `step()` while the agent is alive. |

#### `class DiscreteEventAgent(simulation, scenario, agent_number, agent_def)`

The agent of the step schedules: it acts once per step. Subclass it and
override `step()`.

| Method | Description |
| ------ | ----------- |
| `dev_step(this_step)` | Called by the schedule: sets `my_step`, and, if the agent is alive, calls `step()` and `inform_observers()`. It is `_dev_decide(this_step)` (the step) then `_dev_commit(this_step)` (the observation), which the two-phase execution calls separately. |
| `step()` | The agent's behaviour. Override it. |
| `get_my_step()` | Current step (`my_step`). |
| `inform_observers()` | Records the agent in the observers of its type and role. |

#### `class EventAgent(simulation, scenario, agent_number, agent_def)` **(new in 0.3.0)**

An agent of the event-driven simulation, a subclass of `DiscreteEventAgent`.
It acts through events: `on_start(now)` schedules the first ones at the start
of each run, and each action may schedule the next ones. `step()` (no
arguments) is optional: it runs at each step with the ticks of
`EventSchedule`, or with `MixedSchedule`.

With an `EventSchedule` that samples (the default) the agent is observed by
the sampling, once per step, after all the events of that time; otherwise it
is observed in `dev_step`, as a `DiscreteEventAgent`.

| Member | Description |
| ------ | ----------- |
| `on_start(now)` | Called by `EventSchedule` at the start of each run. Does nothing here; override it. An `EventAgent` created during a run must have it called by its creator. |
| `schedule(delay, action, *args, priority=0, parallel=False, tag=None, **kwargs)` | Schedules `action` at `now + delay` for this agent. `action` is a method of the agent (or its name, e.g. `"arrive"`), called with `args` and `kwargs`, or a function, called with `(agent, *args, **kwargs)`. `tag` defaults to the action name. Returns the `Event`. |
| `schedule_at(time, action, ...)` | The same, at `time`. |
| `pending_events()`, `cancel_events()` | Pending events of the agent; cancels them (returns how many). |
| `set_dead()` | Cancels the pending events, then leaves the simulation (at the end of the batch, in a two-phase decision). |
| `decide(now)`, `commit(now)` | The two phases of the step. `decide` (default: calls `step()`) reads the shared state and writes the agent's own; `commit` (default: nothing) applies the effects on the shared state, after every agent of the batch has decided. In serial execution, `commit` follows `decide` of the same agent. |
| `now`, `event_schedule` | Current time and the schedule of the simulation. |
| `collect_space_actions(now=None)` | Schedules, at `now`, one event per item of `space.actions` (`{name: function(agent)}`) of the agent's spaces. Returns the events. |
| `sampled_observation` | Class attribute, `True`: observed by the sampling of `EventSchedule`. |

```python
from EcoSimpy import EventAgent


class Source(EventAgent):
    """ Poisson arrivals """

    def on_start(self, now):
        self.arrivals = 0
        self.schedule(self.simulation.random.expovariate(self.rate), "arrive")

    def arrive(self):
        self.arrivals += 1
        self.schedule(self.simulation.random.expovariate(self.rate), "arrive")
```

#### `class AgentPopulationCreator(simulation, scenario, agents_def)`

Creates the agents of every population of `agents_def` (either format),
grouped by `agent_type` and `agent_role`. It imports the `agents` module of the
application.

| Method | Returns |
| ------ | ------- |
| `get_agent_class(agent_type)` | The class of `agents.py`. Raises `AttributeError` if it is not defined. |
| `get_agents()` | `{agent_name: agent}`. |
| `get_agents_by_type(agent_type)` | `{agent_name: agent}` of the type; `None` and a message if unknown. |
| `get_all_agents_by_type()` | `{agent_type: {agent_name: agent}}`. |
| `get_agents_by_role(agent_type, agent_role=DEFAULT_ROLE)` | `{agent_name: agent}` of the type and role; `None` and a message if unknown. |
| `get_all_agents_by_role()` | `{agent_type: {agent_role: {agent_name: agent}}}`. |

#### `class AgentCreator(simulation, scenario, an_agent_def, agent_number)`

Creates a single agent from a population definition, for example a new
agent during a run. The agent is in `new_agent` and its name in
`agent_name`. Like every agent, it joins the simulation and its spaces when
it is created. Its variables are not set: call
`scenario.initialize_one_agent_vars(creator.new_agent)`.

```python
from EcoSimpy import AgentCreator

definition = self.simulation.agents_def["Firm"]   # population definition
creator = AgentCreator(self.simulation, self.active_scenario, definition, 1000)
self.active_scenario.initialize_one_agent_vars(creator.new_agent)
```

---

### space

#### `class Space(simulation, name)`

Base class of the spaces, where agents interact.

| Parameter | Description |
| --------- | ----------- |
| `simulation` | The `Simulation`. |
| `name` | Space name (key in `model.json`). |

**Attributes:** `name`, `type` (class name), `simulation` and `model`,
`agents` (`OrderedDict` `{agent_name: agent}`), `my_step`, plus one attribute
per variable.

| Method | Description |
| ------ | ----------- |
| `update()` | The space's behaviour in a step. It does nothing here; override it. |
| `dev_update(this_step)` | Called by the schedule after the agents act: sets `my_step`, calls `update()` and `inform_observers()`. |
| `enter(agent_name, agent)` | Adds an agent (once). Deferred to the end of the batch in a two-phase decision. |
| `exit(agent_name)` | Removes an agent, if present. Deferred to the end of the batch in a two-phase decision. |
| `inform_observers()` | Records the space in its observers. |
| `actions` | Class attribute, `{}`: actions offered to the agents (`{name: function(agent)}`), scheduled by `EventAgent.collect_space_actions`. **(new in 0.3.0)** |
| `create_var(a_var_name, a_var_value)` | Sets an attribute. |

#### `class SpaceCreator(simulation, spaces_def)`

Creates `spaces` (`{space_name: Space}`) from the `spaces` of `model.json`
(either format), with the classes of the application's `spaces` module.

---

### event

#### `class Event(time, action, priority=0, agent=None, args=None, kwargs=None, cancelled=False, status="active", event_id=None, parallel=False, tag=None)`

A scheduled action, for `EventSchedule`. Events compare by
`(time, priority)`, so they can be sorted or kept in a heap.

| Parameter | Type | Description |
| --------- | ---- | ----------- |
| `time` | float | Simulation time of the event. |
| `action` | callable | Function to run. `Event(time, priority, action)` is also accepted. |
| `priority` | int | Order among events at the same time (lower first). |
| `agent` | any | When given, passed as the first argument of `action`. |
| `args`, `kwargs` | tuple, dict | Other arguments of `action`. |
| `cancelled` | bool | A cancelled event does not run. |
| `status` | str | `"active"` or `"inactive"`; an inactive event does not run. |
| `event_id` | int | Unique id. It is given automatically when omitted (also when events are created by several threads). |
| `parallel` | bool | May run in a parallel batch (for the parallel execution; ignored by the serial one). **(new in 0.3.0)** |
| `tag` | str | Free label, e.g. the action name. **(new in 0.3.0)** |

**Raises:** `TypeError` if no callable action is given; `ValueError` for an
invalid `status`.

| Method | Description |
| ------ | ----------- |
| `execute()` | Calls `action(agent, *args, **kwargs)` (without `agent` if it is `None` or if `action` is a method of the agent itself, e.g. `agent.buy`) and returns its result. It returns `None` without running if the event is cancelled or inactive. |
| `cancel()` | Marks the event as cancelled. |
| `set_status(status)` | Sets `"active"` or `"inactive"`. Raises `ValueError` otherwise. |

---

### entityVars

#### `class EntityVar(name, var_type, var_dist=None, value=None)`

The definition of a variable of a scenario, a space or an agent. It
generates a value when it is created.

| Parameter | Description |
| --------- | ----------- |
| `name` | Variable name. |
| `var_type` | `"deterministic"` or `"stochastic"`. |
| `var_dist` | For stochastic variables: a [description](#variable-definition) dict **(new in 0.2.0)** or an expression string. |
| `value` | For deterministic variables: the value. |

Attributes: `name`, `var_type`, `dist`, `value` (last value generated).

##### `generate_value()`

Generates the value and returns it. The value is also stored in `value`.

- deterministic: returns `value`.
- stochastic, dict: draws with `probDistributions.generate_value(var_dist)`.
- stochastic, string: evaluates the expression with `eval` (numpy as `np`).

If the distribution cannot be drawn (unknown name, wrong parameters,
invalid expression, or another type), it prints
`Error evaluating distribution ...`, sets `value` to `None` and returns
`None`.

```python
from EcoSimpy import EntityVar

EntityVar("k", "deterministic", value=3).generate_value()          # 3
EntityVar("k", "stochastic", {"distribution": "uniform",
                              "parameters": [2, 3]}).generate_value() # 2 <= x < 3
EntityVar("k", "stochastic", "np.random.poisson(4)").generate_value()
```

#### `class EntityVarsCreator(schedule_name, simulation, scenario, entities_init)`

Creates the `EntityVar`s of the entities of a scenario. It is used by
`Scenario` for `agents_init` and `spaces_init`.

| Method | Returns | Description |
| ------ | ------- | ----------- |
| `initialize_entities_vars(entities)` | dict | `{entity_type: {var_name: EntityVar}}` for the types of `entities_init` that are keys of `entities`. Prints a message for the others. |
| `vars_by_entity_type(entity_type)` | dict | `{var_name: EntityVar}` of a type (`{}` if none). |
| `set_agent_var(entity_type, var_name)` | any | A new value of one variable; `None` and a message if absent. |
| `set_entities_vars()` | | Draws **one** value per variable and gives it to every agent of the type. |

---

### probDistributions

**(new in 0.2.0)** The distributions of `var_dist` descriptions. Each one is a
function with the parameter names and defaults of `np.random`, and draws from
numpy's global generator.

```python
from EcoSimpy import probDistributions as pd

pd.generate_value({"distribution": "normal", "parameters": {"loc": 0, "scale": 2}})
pd.get_distribution("lognormal")(1.6, 0.05)
```

| Function | Returns | `np.random` equivalent |
| -------- | ------- | ---------------------- |
| `normal(loc=0.0, scale=1.0)` | float | `normal` |
| `uniform(low=0.0, high=1.0)` | float in `[low, high)` | `uniform` |
| `lognormal(mean=0.0, sigma=1.0)` | float | `lognormal` |
| `exponential(scale=1.0)` | float | `exponential` |
| `beta(a, b)` | float in `[0, 1]` | `beta` |
| `gamma(shape, scale=1.0)` | float | `gamma` |
| `triangular(left, mode, right)` | float | `triangular` |
| `bernoulli(p=0.5)` | bool | `bool(np.random.random() < p)` |
| `binomial(n, p)` | int | `binomial` |
| `poisson(lam=1.0)` | int | `poisson` |
| `randint(low, high=None)` | int in `[low, high)`, or `[0, low)` | `randint` |
| `choice(a, p=None)` | an element of `a` | `choice` |
| `multinomial(n, pvals)` | array of counts | `multinomial` |

#### `DISTRIBUTIONS`

`dict` mapping each name above to its function.

#### `get_distribution(name)`

Returns the function of a distribution. `name` is case-insensitive and may
have the `np.random.` prefix.

**Raises:** `TypeError` if `name` is not a string; `ValueError` if the
distribution is unknown.

#### `generate_value(var_dist)`

Draws one value from a description
`{"distribution": name, "parameters": dict | list | None}`. Parameters in a
dict are passed by name, in a list by position. If there are none, the
defaults are used.

**Raises:** `TypeError` if `var_dist` is not a dict, if `parameters` is
neither a dict nor a list, or if the parameters do not match the function;
`ValueError` if `distribution` is missing or unknown.

---

### observer

#### `class Observer(name, simulation, entity_class, agent_vars, path_to_results, entity_kind="agent", flush_rows=None, entity_role=None)`

Records the observed variables of the agents of a type and role, or of a
space, in a parquet file. See [Observation files](#observation-files).

| Parameter | Description |
| --------- | ----------- |
| `name` | Observer name; part of the file name. |
| `simulation` | The `Simulation` (its `schedule` must exist). |
| `entity_class` | Agent type, or space name. |
| `agent_vars` | Names of the observed variables. |
| `path_to_results` | Directory of the file. |
| `entity_kind` | `"agent"` or `"space"`. Raises `ValueError` otherwise. |
| `flush_rows` | Rows kept in memory before a block is written (default `DEFAULT_FLUSH_ROWS`, 100 000). |
| `entity_role` | Role of the observed agents (default `DEFAULT_ROLE`; not used for spaces). |

Class attributes: `ENTITY_KINDS`, `DEFAULT_FLUSH_ROWS`, `COMPRESSION`
(`"zstd"`). Attributes: `filename`, `columns`, `obs_no` (rows observed),
`closed`.

| Method | Returns | Description |
| ------ | ------- | ----------- |
| `observe(step, entity)` | | Records one row for the entity at the step. |
| `flush()` | | Writes the buffered rows to the file. Raises `RuntimeError` if the observer is closed, and `TypeError` if a variable changed type between blocks. |
| `append_file(filename)` | int | Writes the buffered rows, then appends the rows of a parquet file of an observer of the same model (e.g. of a run executed in another process) and returns their number. Raises `RuntimeError` if the observer is closed, and `TypeError` if the types differ. **(new in 0.3.0)** |
| `close()` | str \| None | Writes the remaining rows and closes the file. Returns the file name, or `None` if nothing was observed. It can be called again. |
| `create_dataframe()` | DataFrame | Closes the observer and reads the whole file into `observations`. For large results use `pandas.read_parquet(observer.filename, columns=[...])`. |
| `save_dataframe(df_name=None)` | str \| None | Kept for compatibility: same as `close()`. |
| `basic_observation(entity)` | | Used by `observe`. |
| `observation_time()` | str | Wall-clock time of the current step's observations. |
| `define_observable_entity(entity_class)` | | Changes the observed entity. |

#### `class ObserverCreator(simulation, observer_def, path_to_results)`

Creates the observers from the list built by
`Simulation.generate_observers_def`. Each definition has `observer_type`
(`"Observer"`), `observer_name`, `observable_vars`, and either
`observer_agent` with an optional `observer_role`, or `observer_space`.

Attributes: `observers`, `agent_observers`, `space_observers`,
`observers_by_agent`, `observers_by_role`, `observers_by_space` (see
[`Simulation`](#simulation)).

---

### modelFormat

Normalization of `model.json`. Every function accepts the old or the new
format and returns the new one. Each returned entry also carries its own
name (`schedule_name`, `space_name`, `agent_prefix`).

| Name | Returns |
| ---- | ------- |
| `DEFAULT_ROLE` | `"default"`, the role of the agents without `agent_role`. |
| `normalize_model_defs(model_defs)` | The whole model, normalized. `agents_classes` is dropped. |
| `normalize_simulation_parameters(parameters)` | `{parameter_name: value}`. |
| `normalize_schedule(schedule_def)` | `{schedule_name: schedule_def}`. It also accepts a single schedule dict. |
| `normalize_spaces(spaces_def)` | `{space_name: space_def}`; `space_type` defaults to the name. |
| `normalize_agents(agents_def)` | `{agent_prefix: agent_def}`. |
| `normalize_agent_def(agent_def, agent_prefix=None)` | One population, with `agent_type`, `agent_prefix`, `agent_role` and `agent_spaces` filled in. |
| `normalize_agent_spaces(agent_spaces)` | `{space_name: bool}` from a list, a dict or a single name. |
| `active_spaces(agent_spaces)` | List of the space names set to true. |
| `group_agents_by_type_and_role(agents_def)` | `{agent_type: {agent_role: {agent_prefix: agent_def}}}`, in the order of the definitions. |

A name defined more than once in a list prints a message, and the last
definition is used.

---

### scenarioFormat

Normalization of `scenarios.json`, with the same rules as `modelFormat`.
Each returned variable also carries its `var_name`.

| Function | Returns |
| -------- | ------- |
| `normalize_scenarios_defs(scenarios_defs)` | The whole file, normalized. |
| `normalize_scenarios(scenarios)` | `{scenario_name: scenario_def}`. |
| `normalize_scenario(scenario_def)` | One scenario with `scenario_type` (default `"Scenario"`), `scenario_parameters`, `scenario_variables`, `spaces_init` and `agents_init`. |
| `normalize_parameters(parameters)` | `{parameter_name: value}`. |
| `normalize_entities_init(entities_init)` | `{entity: {var_name: var_def}}`. |
| `normalize_vars(vars_def, owner="")` | `{var_name: var_def}`; `owner` names the entity in messages. |

---

### make_config_json

#### `make_config_json(target_dir=None)`

Writes `config.json` in `target_dir` (default: the current directory), with
the paths described in [config.json](#configjson). It does not create the
directories.

**Returns:** `True` if the file was written; `False`, with a message, if
`target_dir` does not exist.

#### `generate_config_file()`

`make_config_json` for the current directory.

#### `get_abs_path(*parts)`

`os.path.abspath(os.path.join(*parts))`.

#### `get_path_connector()`

The path separator: `"\\"` on Windows, `"/"` elsewhere.
