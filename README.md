# EcoSimpy

> ABM engine for economic simulation in Python

**English** | [Português](https://github.com/sergiolmrivero/EcoSimpy/blob/main/README.pt-BR.md) · [API reference](https://github.com/sergiolmrivero/EcoSimpy/blob/main/docs/api.md)

[![PyPI](https://img.shields.io/pypi/v/EcoSimpy)](https://pypi.org/project/EcoSimpy/)
![Python](https://img.shields.io/badge/python-%3E%3D3.13-blue)
![License](https://img.shields.io/badge/license-GPL--3.0-green)
![Status](https://img.shields.io/badge/status-alpha-orange)

**Libraries:**
[![NumPy](https://img.shields.io/badge/NumPy-013243?logo=numpy&logoColor=white)](https://numpy.org/)
[![pandas](https://img.shields.io/badge/pandas-150458?logo=pandas&logoColor=white)](https://pandas.pydata.org/)
[![PyArrow](https://img.shields.io/badge/PyArrow-D22128?logo=apache&logoColor=white)](https://arrow.apache.org/docs/python/)
[![tqdm](https://img.shields.io/badge/tqdm-FFC107)](https://tqdm.github.io/)

EcoSimpy runs batch **agent-based simulations (ABM)**. A model is described in
JSON files and implemented in two user modules (`agents.py` and `spaces.py`).
The engine creates the agents and spaces, runs the scenarios step by step and
writes the observed variables to **parquet** files.

---

## Contents

- [Installation](#installation)
- [Simulation application](#simulation-application)
- [Running a simulation](#running-a-simulation)
- [Execution flow](#execution-flow)
- [Modules](#modules)
- [Tests](#tests)
- [Releasing](#releasing)
- [License](#license)
- [API reference](https://github.com/sergiolmrivero/EcoSimpy/blob/main/docs/api.md)

---

## Installation

```bash
pip install EcoSimpy
```

Requires **Python ≥ 3.13**.

---

## Simulation application

A simulation is a directory (the *app*) with the following structure:

```text
app/
├── config.json               # paths of the app (generate it with make_config_json)
├── agents.py                 # agent classes (subclasses of DiscreteEventAgent, ...)
├── spaces.py                 # space classes (subclasses of Space)
├── models/
│   └── model.json            # simulation name, schedule, spaces and agent populations
├── scenarios/
│   └── scenarios.json        # parameters and variables of the scenario, spaces and agents
└── runs/                     # observation files (parquet) of the runs
```

**Note:** classes are found by name: `agent_type` in `model.json` is a class
of `agents.py`, and `space_type` is a class of `spaces.py`.

`model.json` and `scenarios.json` accept two formats, both normalized to the
new one when they are read:

| Format  | Structure                  |
|---------|----------------------------|
| **Old** | lists                      |
| **New** | dicts keyed by name        |

Stochastic variables describe their distribution by name and parameters
(`{"distribution": "lognormal", "parameters": {"mean": 1.6, "sigma": 0.05}}`).
Expressions such as `"np.random.lognormal(1.6, 0.05)"` still work, and
`utils/convert_var_dist.py scenarios.json -o new.json` (or `--in-place`)
converts them, checking that each conversion draws the same values.

---

## Running a simulation

```python
from EcoSimpy import Simulation, make_config_json

make_config_json("path/to/app")     # once, writes path/to/app/config.json
sim = Simulation("path/to/app")     # reads config, model and scenarios
sim.execute_simulation()            # initialize_simulation() + run_simulation()
```

With `reset_each_run` true, the runs can be executed in processes:
`sim.execute_simulation(parallel_runs=4)` (or `"parallel_runs": 4` in
`simulation_parameters`) gives the same observation files as the serial
execution with the same seed. The script must protect its code with
`if __name__ == "__main__":`. See
[Parallel runs](docs/api.md#parallel-runs).

---

## Execution flow

### 1. `initialize_simulation()`

Creates the simulation components, in this order:

1. observers definitions
2. schedule
3. scenarios
4. spaces
5. agents
6. observers

**Important:** only the agent types that have variables in `agents_init`
(first scenario) are created.

### 2. `run_simulation()`

Executes every scenario:

- the **spaces** and **agents** variables are initialized;
- the schedule runs `no_of_runs` runs of `no_of_steps` steps;
- in **each step**:
  1. every agent acts — `dev_step`: `step()` and its observers;
  2. every space is updated — `dev_update`: `update()` and its observers.

At the end, the observers close their files.

---

## Modules

The complete API (classes, methods, parameters and file formats) is in the
[API reference](https://github.com/sergiolmrivero/EcoSimpy/blob/main/docs/api.md).

| Module | Description |
| ------ | ----------- |
| **`simulation`** | `Simulation`: reads `config.json`, `model.json` and `scenarios.json`, creates all components, runs the scenarios and keeps the agents by name, by type and by role (`agents_of_type`, `agents_of_role`, `enter_simulation`, `exit_simulation`, `mixed_agents`, `mixed_spaces`, ...). |
| **`schedule`** | `Schedule` (interface) and its implementations: `MixedSchedule` (agents and spaces in random order each step) and `EventSchedule` (discrete events in a priority queue; runs the `MixedSchedule` models unchanged through step ticks). `ScheduleCreator` builds the schedule of `model.json`. |
| **`scenario`** | `Scenario`: parameters (`no_of_runs`, `no_of_steps`, `step_unit`, `step_interval`, `reset_each_run`, and any other) and variables of a scenario. Initializes the spaces variables (`spaces_init`, by space name or type) and the agents variables (`agents_init`, by agent type) and executes the runs. `ScenarioCreator` builds the scenarios of `scenarios.json`. |
| **`agent`** | `Agent` (name, type, role, spaces, alive state, variables), `DiscreteEventAgent` (acts once per step and informs the observers of its type and role) and `EventAgent` (acts through events it schedules: `on_start`, `schedule`, `schedule_at`). `AgentPopulationCreator` creates the populations of `model.json`, grouped by `agent_type` and `agent_role`; `AgentCreator` creates a single agent. |
| **`space`** | `Space`: where agents interact (enter, exit, update, variables and observers). `SpaceCreator` builds the spaces of `model.json`. |
| **`event`** | `Event`: a scheduled action (`time`, `priority`, `action`, `agent`, `args`, `kwargs`), ordered by time and priority, with a unique `event_id`; can be cancelled, deactivated and executed. |
| **`entityVars`** | `EntityVar`: a variable definition, deterministic (`var_value`) or stochastic (`var_dist`). A distribution is described by name and parameters, e.g. `{"distribution": "lognormal", "parameters": {"mean": 1.6, "sigma": 0.05}}`, and drawn by `probDistributions` without evaluating code; the old format, an expression evaluated with numpy as `np` (e.g. `"np.random.uniform(0, 1)"`), is still accepted. `EntityVarsCreator` creates the variables of a scenario for each entity type. |
| **`probDistributions`** | The distributions of `var_dist` as functions, with the parameter names of `np.random`: `normal`, `uniform`, `lognormal`, `exponential`, `beta`, `gamma`, `triangular`, `bernoulli`, `binomial`, `poisson`, `randint`, `choice`, `multinomial`. `generate_value(var_dist)` draws one value; parameters can be given by name (dict) or by position (list). |
| **`observer`** | `Observer`: records the observed variables of the agents of a type and role, or of a space, in a zstd-compressed parquet file (`runs/<simulation>_<observer>_<time>.parquet`), written in blocks while the simulation runs. `ObserverCreator` builds the observers: one per `agent_type` + `agent_role` and one per space with `has_observer: true`; the observed variables are those with `observed: true` in `scenarios.json`. |
| **`modelFormat`** | Normalization of `model.json` (schedule, spaces, agents and simulation parameters) to the dict format; default agent role (`DEFAULT_ROLE`) and grouping of agents by type and role. |
| **`scenarioFormat`** | Normalization of `scenarios.json` (parameters and variables of scenarios, spaces and agents) to the dict format. |
| **`make_config_json`** | `make_config_json` and `generate_config_file`: write the `config.json` of an app (paths of `runs`, `results`, `analisys`, `models` and `scenarios`). |

---

## Tests

From the repository root:

```bash
pytest
```

---

## Releasing

Releases are published to PyPI by GitHub Actions ([`.github/workflows/publish.yml`](.github/workflows/publish.yml)) with Trusted Publishing, so no API token is stored anywhere.

1. Raise `__version__` in `src/EcoSimpy/__init__.py` (the only place the version is set; `pyproject.toml` reads it from there).
2. Commit and push to `main`.
3. Run `utils/release.sh`: it checks the tree and pushes the tag `vX.Y.Z`.
4. The workflow runs the tests, checks that the tag matches `__version__`, builds the sdist and wheel and uploads them to PyPI.

Running the workflow by hand (Actions → Publish → Run workflow) publishes to TestPyPI instead.

One-time setup:

- On PyPI, project EcoSimpy → *Manage* → *Publishing* → add a GitHub trusted publisher: owner `sergiolmrivero`, repository `EcoSimpy`, workflow `publish.yml`, environment `pypi`. Do the same on TestPyPI with environment `testpypi`.
- On GitHub, *Settings* → *Environments*: create `pypi` and `testpypi` (optionally with required reviewers for `pypi`).

`utils/upload_new_version.sh` remains as a manual fallback that uploads with an API token.

---

## License

Distributed under the **GPL-3.0** license. See [LICENSE](LICENSE).
