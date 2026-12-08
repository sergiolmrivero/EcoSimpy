# -*- coding: utf-8 -*-
"""
Tests for EcoSimpy.scenario

Unit : Scenario (parameters, scenario variables, agents and spaces
       initialization, execution of the runs), ScenarioCreator
"""

from unittest.mock import MagicMock, patch

import pytest

from EcoSimpy.entityVars import EntityVar, EntityVarsCreator
from EcoSimpy.scenario import Scenario, ScenarioCreator
from EcoSimpy.space import Space


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class FakeAgent:
    def __init__(self, name, agent_type):
        self.name, self.type, self.active_scenario = name, agent_type, None

    def create_var(self, name, value):
        setattr(self, name, value)

    def set_active_scenario(self, scenario):
        self.active_scenario = scenario


class Market(Space):
    pass


class FakeSimulation:
    def __init__(self, agents_by_type=None, spaces=None):
        self.agents_by_type = agents_by_type or {}
        self.spaces = spaces or {}
        self.schedule = MagicMock()

    def agents_of_type(self, agent_type):
        return self.agents_by_type.get(agent_type, {})


def _firms(n=2):
    return {f"Firm_{i}": FakeAgent(f"Firm_{i}", "Firm") for i in range(n)}


def _scenario(sim=None, parameters=None, variables=None, agents_init=None,
              spaces_init=None, name="S1"):
    return Scenario(sim or FakeSimulation(), name, parameters, variables,
                    agents_init, spaces_init)


# ===========================================================================
# Scenario — initialization
# ===========================================================================

class TestScenarioInit:
    def test_defaults(self):
        scn = _scenario()
        assert scn.name == "S1"
        assert scn.no_of_runs == 1
        assert scn.reset_each_run is False
        assert scn.step_unit == "step"
        assert scn.step_interval == 1
        assert scn.no_of_steps == 10
        assert scn.parameters == {} and scn.scenario_vars == {}

    def test_generators(self):
        sim = FakeSimulation()
        scn = _scenario(sim, agents_init={"Firm": {"c": {"var_value": 1}}})
        assert isinstance(scn.agents_vars_generator, EntityVarsCreator)
        assert isinstance(scn.spaces_vars_generator, EntityVarsCreator)
        assert scn.agents_vars_generator.simulation is sim
        assert scn.agents_vars_generator.scenario is scn
        assert scn.agents_vars_generator.entities_init == {
            "Firm": {"c": {"var_value": 1, "var_name": "c"}}}

    @pytest.mark.parametrize("parameters", [
        {"no_of_runs": 3, "no_of_steps": 5, "custom": "x"},
        [{"parameter_name": "no_of_runs", "parameter_value": 3},
         {"parameter_name": "no_of_steps", "parameter_value": 5},
         {"parameter_name": "custom", "parameter_value": "x"}],
    ], ids=["new-dict", "old-list"])
    def test_parameters_become_attributes(self, parameters):
        scn = _scenario(parameters=parameters)
        assert (scn.no_of_runs, scn.no_of_steps, scn.custom) == (3, 5, "x")
        assert scn.parameters == {"no_of_runs": 3, "no_of_steps": 5, "custom": "x"}

    @pytest.mark.parametrize("variables", [
        {"Scenario": {"omega": {"var_type": "deterministic", "var_value": 0.5}}},
        {"Scenario": [{"var_name": "omega", "var_type": "deterministic", "var_value": 0.5}]},
    ], ids=["new-dict", "old-list"])
    def test_scenario_variables(self, variables):
        scn = _scenario(variables=variables)
        assert scn.omega == 0.5
        assert isinstance(scn.scenario_vars["omega"], EntityVar)

    def test_stochastic_scenario_variable(self):
        scn = _scenario(variables={"Scenario": {
            "u": {"var_type": "stochastic", "var_dist": "np.random.uniform(5, 6)"}}})
        assert 5 <= scn.u <= 6

    def test_get_scenario_variable(self, capsys):
        scn = _scenario(variables={"Scenario": {"omega": {"var_value": 2}}})
        assert scn.get_scenario_variable("omega") == 2
        assert scn.get_scenario_variable("ghost") is None
        assert "There is no variable called ghost" in capsys.readouterr().out


# ===========================================================================
# Scenario — agents
# ===========================================================================

AGENTS_INIT = {"Firm": {"c": {"var_value": 1.5},
                        "k": {"var_type": "stochastic", "var_dist": "np.random.uniform(0, 1)"}}}


class TestScenarioAgents:
    def test_initialize_agents(self):
        firms = _firms()
        scn = _scenario(FakeSimulation({"Firm": firms}), agents_init=AGENTS_INIT)
        scn.initialize_agents()
        for firm in firms.values():
            assert firm.c == 1.5
            assert 0 <= firm.k <= 1
            assert firm.active_scenario is scn
        assert set(scn.agents_vars["Firm"]) == {"c", "k"}

    def test_stochastic_value_drawn_per_agent(self):
        firms = _firms(20)
        scn = _scenario(FakeSimulation({"Firm": firms}), agents_init=AGENTS_INIT)
        scn.initialize_agents()
        assert len({firm.k for firm in firms.values()}) > 1

    def test_unknown_agent_type_skipped(self, capsys):
        scn = _scenario(FakeSimulation({"Firm": _firms()}),
                        agents_init={"Ghost": {"x": {"var_value": 1}}})
        scn.initialize_agents()
        assert scn.agents_vars == {}
        assert "Ghost" in capsys.readouterr().out

    def test_initialize_one_agent_vars(self):
        firms = _firms()
        scn = _scenario(FakeSimulation({"Firm": firms}), agents_init=AGENTS_INIT)
        scn.initialize_agents()
        newcomer = FakeAgent("Firm_9", "Firm")
        scn.initialize_one_agent_vars(newcomer)
        assert newcomer.c == 1.5 and newcomer.active_scenario is scn

    def test_initialize_one_var(self):
        scn = _scenario(FakeSimulation({"Firm": _firms()}), agents_init=AGENTS_INIT)
        scn.initialize_agents()
        agent = FakeAgent("x", "Firm")
        scn.initialize_one_var("c", "Firm", agent)
        assert agent.c == 1.5
        scn.initialize_one_var("ghost", "Firm", agent)   # no error, no attribute
        scn.initialize_one_var("c", "Ghost", agent)
        assert not hasattr(agent, "ghost")


# ===========================================================================
# Scenario — spaces
# ===========================================================================

class TestScenarioSpaces:
    def _sim(self):
        sim = FakeSimulation()
        sim.spaces = {"M1": Market(sim, "M1"), "M2": Market(sim, "M2"),
                      "Other": Space(sim, "Other")}
        return sim

    def test_by_space_name(self):
        sim = self._sim()
        scn = _scenario(sim, spaces_init={"M1": {"D_t": {"var_value": 10}}})
        scn.initialize_spaces()
        assert sim.spaces["M1"].D_t == 10
        assert not hasattr(sim.spaces["M2"], "D_t")

    def test_by_space_type(self):
        sim = self._sim()
        scn = _scenario(sim, spaces_init={"Market": {"D_t": {"var_value": 7}}})
        scn.initialize_spaces()
        assert sim.spaces["M1"].D_t == sim.spaces["M2"].D_t == 7
        assert not hasattr(sim.spaces["Other"], "D_t")

    def test_name_has_precedence_over_type(self):
        sim = self._sim()
        scn = _scenario(sim, spaces_init={"Market": {"D_t": {"var_value": 7}},
                                          "M1": {"D_t": {"var_value": 1}}})
        scn.initialize_spaces()
        assert sim.spaces["M1"].D_t == 1
        assert sim.spaces["M2"].D_t == 7

    def test_vars_of_space(self):
        sim = self._sim()
        scn = _scenario(sim, spaces_init={"Market": {"D_t": {"var_value": 7}}})
        scn.initialize_spaces()
        assert set(scn.vars_of_space(sim.spaces["M1"])) == {"D_t"}
        assert scn.vars_of_space(sim.spaces["Other"]) == {}

    def test_initialize_one_space_vars_and_var(self):
        sim = self._sim()
        scn = _scenario(sim, spaces_init={"Market": {"D_t": {"var_value": 7},
                                                     "P": {"var_value": 2}}})
        scn.initialize_spaces()
        new_space = Market(sim, "M3")
        scn.initialize_one_space_vars(new_space)
        assert (new_space.D_t, new_space.P) == (7, 2)
        another = Market(sim, "M4")
        scn.initialize_one_space_var("P", "M4", another)
        assert another.P == 2 and not hasattr(another, "D_t")


# ===========================================================================
# Scenario — execution
# ===========================================================================

class TestScenarioExecution:
    def test_initialize_schedule(self):
        sim = FakeSimulation()
        scn = _scenario(sim)
        scn.initialize_schedule()
        assert scn.schedule is sim.schedule

    def test_execute_scenario_runs(self):
        sim = FakeSimulation()
        scn = _scenario(sim, parameters={"no_of_runs": 3, "no_of_steps": 4,
                                         "step_interval": 2, "step_unit": "step"})
        scn.execute_scenario()
        calls = sim.schedule.execute.call_args_list
        assert [c.args for c in calls] == [("S1", "step", 2, 4, run) for run in range(3)]

    def test_pre_scenario_initializes_everything(self):
        scn = _scenario()
        with patch.multiple(scn, initialize_parameters=MagicMock(),
                            initialize_variables=MagicMock(),
                            initialize_schedule=MagicMock(),
                            initialize_spaces=MagicMock(),
                            initialize_agents=MagicMock()):
            scn.pre_scenario()
            for method in ("initialize_parameters", "initialize_variables",
                           "initialize_schedule", "initialize_spaces",
                           "initialize_agents"):
                getattr(scn, method).assert_called_once_with()

    @pytest.mark.parametrize("reset, expected", [(False, 1), (True, 4)])
    def test_reset_each_run(self, reset, expected):
        scn = _scenario(parameters={"no_of_runs": 3, "reset_each_run": reset})
        with patch.object(scn, "initialize_agents") as init_agents, \
                patch.object(scn, "initialize_spaces"):
            scn.execute_scenario()
        assert init_agents.call_count == expected

    def test_pre_scenario_restores_parameters(self):
        scn = _scenario(parameters={"no_of_steps": 5})
        scn.no_of_steps = 99
        scn.pre_scenario()
        assert scn.no_of_steps == 5

    def test_run_and_run_threaded(self):
        sim = FakeSimulation()
        scn = _scenario(sim, parameters={"no_of_steps": 2})
        scn.initialize_schedule()
        scn.run(0)
        scn.run_threaded(1)
        assert [c.args[-1] for c in sim.schedule.execute.call_args_list] == [0, 1]

    def test_post_scenario(self):
        assert _scenario().post_scenario() is None


# ===========================================================================
# ScenarioCreator
# ===========================================================================

class TestScenarioCreator:
    def test_new_format(self, defs):
        sim = FakeSimulation()
        creator = ScenarioCreator(sim, defs.new_scenarios()["scenarios"])
        scn = creator.scenarios["S1"]
        assert isinstance(scn, Scenario)
        assert scn.simulation is sim
        assert scn.no_of_runs == defs.N_RUNS and scn.omega == 0.5

    def test_old_format(self, defs):
        creator = ScenarioCreator(FakeSimulation(), defs.old_scenarios()["scenarios"])
        assert creator.scenarios["S1"].no_of_steps == defs.N_STEPS

    def test_several_scenarios_in_order(self):
        creator = ScenarioCreator(FakeSimulation(), {"B": {}, "A": {}, "C": {}})
        assert list(creator.scenarios) == ["B", "A", "C"]

    def test_scenario_type_defaults_to_scenario(self):
        creator = ScenarioCreator(FakeSimulation(), [{"scenario_name": "X"}])
        assert type(creator.scenarios["X"]) is Scenario

    @pytest.mark.parametrize("empty", [None, [], {}])
    def test_empty(self, empty):
        assert ScenarioCreator(FakeSimulation(), empty).scenarios == {}

    def test_unknown_type_skipped(self, capsys):
        creator = ScenarioCreator(FakeSimulation(), {"X": {"scenario_type": "Ghost"}})
        assert creator.scenarios == {}
        assert "Class does not know" in capsys.readouterr().out
