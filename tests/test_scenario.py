# -*- coding: utf-8 -*-
"""
Hybrid tests for src/EcoSimpy/scenario.py
  - Smoke: importability and interface surface
  - Unit: Scenario.__init__, initialize_parameters, initialize_variables,
          initialize_schedule, create_agents, initialize_agents,
          init_an_agent_vars, initialize_one_agent_vars, initialize_one_var,
          execute_scenario, pre_scenario, pre_run, run, post_scenario,
          ScenarioCreator
"""

import pytest
from unittest.mock import MagicMock, patch, call

from EcoSimpy.scenario import Scenario, ScenarioCreator


# ── helpers ────────────────────────────────────────────────────────────────────


def _make_sim(name="Sim1"):
    s = MagicMock()
    s.name = name
    return s


def _make_model(model_name="M1"):
    m = MagicMock()
    m.name = model_name
    m.schedule = MagicMock()
    m.agents = {}
    m.agents_of_type.return_value = {}
    return m


def _make_scenario(
    name="ScA",
    parameters=None,
    variables=None,
    agents_init=None,
    model=None,
    sim=None,
):
    """Build a Scenario with AgentVarsCreator patched out."""
    if parameters is None:
        parameters = []
    if variables is None:
        variables = []
    if agents_init is None:
        agents_init = []
    if model is None:
        model = _make_model()
    if sim is None:
        sim = _make_sim()

    with patch("EcoSimpy.scenario.AgentVarsCreator") as mock_avc:
        mock_avc.return_value.initialize_agents_vars.return_value = {}
        sc = Scenario(sim, model, name, parameters, variables, agents_init)
    return sc, model, sim


# ── TestSmoke ──────────────────────────────────────────────────────────────────


class TestSmoke:
    def test_import_scenario(self):
        from EcoSimpy.scenario import Scenario
        assert Scenario is not None

    def test_import_scenario_creator(self):
        from EcoSimpy.scenario import ScenarioCreator
        assert ScenarioCreator is not None

    def test_scenario_callable(self):
        assert callable(Scenario)

    def test_scenario_creator_callable(self):
        assert callable(ScenarioCreator)

    def test_scenario_expected_methods(self):
        for method in [
            "initialize_parameters", "initialize_variables", "initialize_schedule",
            "execute_scenario", "pre_scenario", "pre_run", "run", "run_threaded",
            "post_scenario", "create_agents", "initialize_agents",
            "init_an_agent_vars", "initialize_one_agent_vars", "initialize_one_var",
        ]:
            assert hasattr(Scenario, method), f"Missing method: {method}"


# ── TestScenarioInit ───────────────────────────────────────────────────────────


class TestScenarioInit:
    def test_name_stored(self):
        sc, _, _ = _make_scenario(name="Alpha")
        assert sc.name == "Alpha"

    def test_simulation_stored(self):
        sim = _make_sim()
        sc, _, _ = _make_scenario(sim=sim)
        assert sc.simulation is sim

    def test_model_stored(self):
        model = _make_model()
        sc, _, _ = _make_scenario(model=model)
        assert sc.model is model

    def test_parameters_stored(self):
        params = [{"parameter_name": "alpha", "parameter_value": 0.5}]
        sc, _, _ = _make_scenario(parameters=params)
        assert sc.parameters == params

    def test_variables_stored(self):
        variables = [{"var_name": "total", "var_init_value": 0}]
        sc, _, _ = _make_scenario(variables=variables)
        assert sc.variables == variables

    def test_agents_init_stored(self):
        ai = [{"agent_type": "A"}]
        sc, _, _ = _make_scenario(agents_init=ai)
        assert sc.agents_init == ai

    def test_vars_generator_created(self):
        with patch("EcoSimpy.scenario.AgentVarsCreator") as mock_avc:
            mock_avc.return_value.initialize_agents_vars.return_value = {}
            sc = Scenario(_make_sim(), _make_model(), "Sc", [], [], [])
            mock_avc.assert_called_once()


# ── TestInitializeParameters ───────────────────────────────────────────────────


class TestInitializeParameters:
    def test_sets_attribute_for_each_parameter(self):
        params = [
            {"parameter_name": "rate", "parameter_value": 0.1},
            {"parameter_name": "limit", "parameter_value": 100},
        ]
        sc, _, _ = _make_scenario(parameters=params)
        assert sc.rate == 0.1
        assert sc.limit == 100

    def test_empty_parameters_no_error(self):
        sc, _, _ = _make_scenario(parameters=[])
        # No exception; nothing extra set

    def test_parameter_value_types_preserved(self):
        params = [{"parameter_name": "flag", "parameter_value": True}]
        sc, _, _ = _make_scenario(parameters=params)
        assert sc.flag is True

    def test_multiple_calls_overwrite_correctly(self):
        params = [{"parameter_name": "x", "parameter_value": 1}]
        sc, _, _ = _make_scenario(parameters=params)
        sc.parameters = [{"parameter_name": "x", "parameter_value": 99}]
        sc.initialize_parameters()
        assert sc.x == 99


# ── TestInitializeVariables ────────────────────────────────────────────────────


class TestInitializeVariables:
    def test_sets_attribute_for_each_variable(self):
        variables = [
            {"var_name": "count", "var_init_value": 0},
            {"var_name": "total_wealth", "var_init_value": 1000.0},
        ]
        sc, _, _ = _make_scenario(variables=variables)
        assert sc.count == 0
        assert sc.total_wealth == 1000.0

    def test_empty_variables_no_error(self):
        sc, _, _ = _make_scenario(variables=[])

    def test_variable_value_preserved_as_list(self):
        variables = [{"var_name": "buckets", "var_init_value": [1, 2, 3]}]
        sc, _, _ = _make_scenario(variables=variables)
        assert sc.buckets == [1, 2, 3]


# ── TestInitializeSchedule ─────────────────────────────────────────────────────


class TestInitializeSchedule:
    def test_schedule_set_from_model(self):
        model = _make_model()
        fake_schedule = MagicMock(name="sched")
        model.schedule = fake_schedule
        sc, _, _ = _make_scenario(model=model)
        sc.initialize_schedule()
        assert sc.schedule is fake_schedule


# ── TestCreateAgents ───────────────────────────────────────────────────────────


class TestCreateAgents:
    def test_delegates_to_model_create_agents(self):
        sc, model, _ = _make_scenario()
        model.agents = {}
        sc.create_agents()
        model.create_agents.assert_called_once()

    def test_assigns_scenario_to_each_agent(self):
        sc, model, _ = _make_scenario()
        agent_a = MagicMock()
        agent_b = MagicMock()
        model.agents = {"a": agent_a, "b": agent_b}
        sc.create_agents()
        assert agent_a.scenario is sc
        assert agent_b.scenario is sc


# ── TestInitializeAgents ───────────────────────────────────────────────────────


class TestInitializeAgents:
    def test_calls_init_an_agent_vars_for_each_agent(self):
        sc, model, _ = _make_scenario()
        agent = MagicMock()
        vars_dict = {"v1": MagicMock()}
        sc.vars_generator_dict = {"TypeA": vars_dict}
        model.agents_of_type.return_value = {"a1": agent}
        sc.initialize_agents()
        model.agents_of_type.assert_called_once_with("TypeA")

    def test_empty_vars_generator_dict_no_error(self):
        sc, _, _ = _make_scenario()
        sc.vars_generator_dict = {}
        sc.initialize_agents()  # Should not raise


# ── TestInitAnAgentVars ────────────────────────────────────────────────────────


class TestInitAnAgentVars:
    def test_calls_set_var_value_for_each_var(self):
        sc, _, _ = _make_scenario()
        agent = MagicMock()
        var1 = MagicMock()
        var2 = MagicMock()
        agent_vars = {"v1": var1, "v2": var2}
        sc.init_an_agent_vars(agent, agent_vars)
        var1.set_var_value.assert_called_once_with(agent)
        var2.set_var_value.assert_called_once_with(agent)

    def test_empty_vars_no_error(self):
        sc, _, _ = _make_scenario()
        sc.init_an_agent_vars(MagicMock(), {})


# ── TestInitializeOneAgentVars ─────────────────────────────────────────────────


class TestInitializeOneAgentVars:
    def test_calls_init_an_agent_vars_for_agent_type(self):
        sc, _, _ = _make_scenario()
        agent = MagicMock()
        var = MagicMock()
        sc.vars_generator_dict = {"TypeA": {"v1": var}}
        sc.initialize_one_agent_vars("TypeA", agent)
        var.set_var_value.assert_called_once_with(agent)

    def test_missing_type_raises_key_error(self):
        sc, _, _ = _make_scenario()
        sc.vars_generator_dict = {}
        with pytest.raises(KeyError):
            sc.initialize_one_agent_vars("Ghost", MagicMock())


# ── TestInitializeOneVar ───────────────────────────────────────────────────────


class TestInitializeOneVar:
    def test_sets_only_specified_var(self):
        sc, _, _ = _make_scenario()
        agent = MagicMock()
        var_a = MagicMock()
        var_b = MagicMock()
        sc.vars_generator_dict = {"TypeA": {"va": var_a, "vb": var_b}}
        sc.initialize_one_var("va", "TypeA", agent)
        var_a.set_var_value.assert_called_once_with(agent)
        var_b.set_var_value.assert_not_called()

    def test_missing_var_raises_key_error(self):
        sc, _, _ = _make_scenario()
        sc.vars_generator_dict = {"TypeA": {}}
        with pytest.raises(KeyError):
            sc.initialize_one_var("no_such_var", "TypeA", MagicMock())


# ── TestRun ────────────────────────────────────────────────────────────────────


class TestRun:
    def _scenario_with_run_params(self):
        params = [
            {"parameter_name": "step_unit", "parameter_value": "day"},
            {"parameter_name": "step_interval", "parameter_value": 1},
            {"parameter_name": "no_of_steps", "parameter_value": 5},
        ]
        sc, model, _ = _make_scenario(parameters=params)
        sd = MagicMock(name="schedule")
        sc.schedule = sd
        return sc, sd

    def test_run_calls_schedule_execute(self):
        sc, sched = self._scenario_with_run_params()
        sc.run(run_nr=0)
        sched.execute.assert_called_once_with("ScA", "day", 1, 5, 0)

    def test_run_passes_run_nr(self):
        sc, sched = self._scenario_with_run_params()
        sc.run(run_nr=3)
        _, _, _, _, run_arg = sched.execute.call_args[0]
        assert run_arg == 3


# ── TestExecuteScenario ────────────────────────────────────────────────────────


class TestExecuteScenario:
    def _sc_for_execute(self, no_of_runs=2, reset_each_run=False):
        params = [
            {"parameter_name": "no_of_runs", "parameter_value": no_of_runs},
            {"parameter_name": "reset_each_run", "parameter_value": reset_each_run},
            {"parameter_name": "step_unit", "parameter_value": "step"},
            {"parameter_name": "step_interval", "parameter_value": 1},
            {"parameter_name": "no_of_steps", "parameter_value": 1},
        ]
        sc, model, _ = _make_scenario(parameters=params)
        sc.pre_scenario = MagicMock()
        sc.pre_run = MagicMock()
        sc.run = MagicMock()
        sc.post_scenario = MagicMock()
        return sc

    def test_pre_scenario_called_once(self):
        sc = self._sc_for_execute()
        sc.execute_scenario()
        sc.pre_scenario.assert_called_once()

    def test_post_scenario_called_once(self):
        sc = self._sc_for_execute()
        sc.execute_scenario()
        sc.post_scenario.assert_called_once()

    def test_run_called_for_each_run_nr(self):
        sc = self._sc_for_execute(no_of_runs=3)
        sc.execute_scenario()
        assert sc.run.call_count == 3

    def test_run_called_with_correct_run_nrs(self):
        sc = self._sc_for_execute(no_of_runs=2)
        sc.execute_scenario()
        calls = [c[0][0] for c in sc.run.call_args_list]
        assert calls == [0, 1]

    def test_pre_run_called_when_reset_each_run_true(self):
        sc = self._sc_for_execute(no_of_runs=2, reset_each_run=True)
        sc.execute_scenario()
        assert sc.pre_run.call_count == 2

    def test_pre_run_not_called_when_reset_each_run_false(self):
        sc = self._sc_for_execute(no_of_runs=2, reset_each_run=False)
        sc.execute_scenario()
        sc.pre_run.assert_not_called()


# ── TestPreScenario ────────────────────────────────────────────────────────────


class TestPreScenario:
    def test_pre_scenario_calls_expected_methods(self):
        sc, model, _ = _make_scenario()
        sc.initialize_parameters = MagicMock()
        sc.initialize_variables = MagicMock()
        sc.initialize_schedule = MagicMock()
        sc.create_agents = MagicMock()
        sc.initialize_agents = MagicMock()
        sc.vars_generator = MagicMock()
        sc.vars_generator.initialize_agents_vars.return_value = {}
        sc.pre_scenario()
        sc.initialize_parameters.assert_called_once()
        sc.initialize_variables.assert_called_once()
        sc.initialize_schedule.assert_called_once()
        sc.create_agents.assert_called_once()
        sc.initialize_agents.assert_called_once()


# ── TestPreRun ─────────────────────────────────────────────────────────────────


class TestPreRun:
    def test_pre_run_calls_initialize_agents(self):
        sc, _, _ = _make_scenario()
        sc.initialize_agents = MagicMock()
        sc.pre_run()
        sc.initialize_agents.assert_called_once()


# ── TestScenarioCreator ────────────────────────────────────────────────────────


class TestScenarioCreator:
    def _scenario_def(self, sc_type="Scenario", sc_name="S1", params=None,
                      variables=None, agents_init=None):
        return [{
            "scenario_type": sc_type,
            "scenario_name": sc_name,
            "scenario_parameters": params or [],
            "scenario_variables": variables or [],
            "agents_init": agents_init or [],
        }]

    def test_empty_def_produces_empty_scenarios(self):
        model = _make_model()
        sim = _make_sim()
        creator = ScenarioCreator(sim, model, [])
        assert creator.scenarios == {}

    def test_simulation_stored(self):
        sim = _make_sim()
        creator = ScenarioCreator(sim, _make_model(), [])
        assert creator.simulation is sim

    def test_model_stored(self):
        model = _make_model()
        creator = ScenarioCreator(_make_sim(), model, [])
        assert creator.model is model

    def test_creates_scenario_instance_for_valid_type(self):
        """'Scenario' resolves via eval() inside ScenarioCreator."""
        model = _make_model()
        sim = _make_sim()
        sc_def = self._scenario_def(sc_type="Scenario", sc_name="TestSc")
        with patch("EcoSimpy.scenario.AgentVarsCreator") as mock_avc:
            mock_avc.return_value.initialize_agents_vars.return_value = {}
            creator = ScenarioCreator(sim, model, sc_def)
        assert "TestSc" in creator.scenarios
        assert isinstance(creator.scenarios["TestSc"], Scenario)

    def test_unknown_type_does_not_propagate(self):
        """NameError from eval() is caught and printed; should not raise."""
        model = _make_model()
        sim = _make_sim()
        sc_def = self._scenario_def(sc_type="NoSuchClass999")
        creator = ScenarioCreator(sim, model, sc_def)
        assert creator.scenarios == {}
