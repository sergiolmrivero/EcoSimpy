# -*- coding: utf-8 -*-
"""
Tests for EcoSimpy.entityVars

Unit : EntityVar (deterministic / stochastic values)
       EntityVarsCreator (initialize_entities_vars, set_agent_var,
       set_entities_vars, vars_by_entity_type)
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from EcoSimpy.entityVars import EntityVar, EntityVarsCreator


# ===========================================================================
# EntityVar
# ===========================================================================

class TestEntityVar:
    def test_attributes(self):
        var = EntityVar("c", "deterministic", None, 1.5)
        assert (var.name, var.var_type, var.dist, var.value) == ("c", "deterministic", None, 1.5)

    def test_deterministic_value_unchanged(self):
        var = EntityVar("c", "deterministic", "np.random.uniform(0, 1)", 7)
        assert var.generate_value() == 7

    def test_stochastic_numpy_distribution(self):
        var = EntityVar("k", "stochastic", "np.random.uniform(2, 3)")
        for _ in range(20):
            assert 2 <= var.generate_value() <= 3

    def test_stochastic_value_set_at_creation(self):
        var = EntityVar("k", "stochastic", "5 * 2")
        assert var.value == 10

    def test_stochastic_new_value_each_call(self):
        var = EntityVar("k", "stochastic", "np.random.uniform(0, 1)")
        values = {var.generate_value() for _ in range(10)}
        assert len(values) > 1

    @pytest.mark.parametrize("bad_dist", [None, 3, "undefined_name(1)", "1/0"])
    def test_invalid_distribution_gives_none(self, bad_dist, capsys):
        var = EntityVar("k", "stochastic", bad_dist, value=5)
        assert var.value is None
        assert "Error evaluating distribution" in capsys.readouterr().out


class TestEntityVarDistributionDict:
    """var_dist described as {"distribution": name, "parameters": ...}"""

    def test_parameters_by_name(self):
        var = EntityVar("k", "stochastic",
                        {"distribution": "uniform", "parameters": {"low": 2, "high": 3}})
        for _ in range(20):
            assert 2 <= var.generate_value() < 3

    def test_parameters_by_position(self):
        var = EntityVar("k", "stochastic", {"distribution": "uniform", "parameters": [5, 6]})
        assert 5 <= var.value < 6

    def test_default_parameters(self):
        var = EntityVar("k", "stochastic", {"distribution": "uniform"})
        assert 0 <= var.value < 1

    def test_returns_value_and_stores_it(self):
        var = EntityVar("k", "stochastic", {"distribution": "poisson", "parameters": {"lam": 3}})
        value = var.generate_value()
        assert value == var.value

    def test_same_draws_as_eval_with_same_seed(self):
        np.random.seed(42)
        old = EntityVar("k", "stochastic", "np.random.lognormal(1.608189, 0.049969)").value
        np.random.seed(42)
        new = EntityVar("k", "stochastic",
                        {"distribution": "lognormal",
                         "parameters": {"mean": 1.608189, "sigma": 0.049969}}).value
        assert old == new

    def test_bernoulli_replaces_bool_expression(self):
        np.random.seed(7)
        old = [EntityVar("u", "stochastic", "bool(np.random.random() < 0.08)").value
               for _ in range(50)]
        np.random.seed(7)
        new = [EntityVar("u", "stochastic",
                         {"distribution": "bernoulli", "parameters": {"p": 0.08}}).value
               for _ in range(50)]
        assert old == new
        assert all(isinstance(v, bool) for v in new)

    @pytest.mark.parametrize("bad_dist", [
        {"distribution": "nonexistent"},
        {"parameters": {"low": 0}},
        {"distribution": "uniform", "parameters": {"wrong_name": 1}},
        {"distribution": "uniform", "parameters": 3},
    ])
    def test_invalid_description_gives_none(self, bad_dist, capsys):
        var = EntityVar("k", "stochastic", bad_dist, value=5)
        assert var.value is None
        assert "Error evaluating distribution" in capsys.readouterr().out


# ===========================================================================
# EntityVarsCreator
# ===========================================================================

def _creator(entities_init, simulation=None):
    return EntityVarsCreator("S1", simulation or MagicMock(), MagicMock(), entities_init)


class TestEntityVarsCreator:
    def test_attributes(self):
        sim, scn = MagicMock(), MagicMock()
        creator = EntityVarsCreator("S1", sim, scn, {})
        assert creator.schedule_name == "S1"
        assert creator.simulation is sim
        assert creator.scenario is scn
        assert creator.entities_init == {}

    def test_old_format_is_normalized(self):
        creator = _creator({"Firm": [{"var_name": "c", "var_value": 1}]})
        assert creator.entities_init == {"Firm": {"c": {"var_name": "c", "var_value": 1}}}

    def test_initialize_creates_entity_vars(self):
        creator = _creator({"Firm": {"c": {"var_type": "deterministic", "var_value": 1}}})
        result = creator.initialize_entities_vars({"Firm": {}})
        assert isinstance(result["Firm"]["c"], EntityVar)
        assert result["Firm"]["c"].value == 1

    def test_var_type_defaults_to_deterministic(self):
        creator = _creator({"Firm": {"c": {"var_value": 1}}})
        var = creator.initialize_entities_vars({"Firm": {}})["Firm"]["c"]
        assert var.var_type == "deterministic"

    def test_unknown_entity_type_skipped(self, capsys):
        creator = _creator({"Ghost": {"c": {"var_value": 1}}})
        assert creator.initialize_entities_vars({"Firm": {}}) == {}
        assert "There is no agent of type Ghost" in capsys.readouterr().out

    def test_vars_by_entity_type(self):
        creator = _creator({"Firm": {"c": {"var_value": 1}}})
        creator.initialize_entities_vars({"Firm": {}})
        assert set(creator.vars_by_entity_type("Firm")) == {"c"}
        assert creator.vars_by_entity_type("Ghost") == {}

    def test_set_agent_var(self):
        creator = _creator({"Firm": {"c": {"var_value": 3}}})
        creator.initialize_entities_vars({"Firm": {}})
        assert creator.set_agent_var("Firm", "c") == 3

    def test_set_agent_var_unknown(self, capsys):
        creator = _creator({})
        assert creator.set_agent_var("Firm", "c") is None
        assert "There is no variable called c" in capsys.readouterr().out

    def test_set_entities_vars_creates_var_in_each_agent(self):
        agents = {"Firm_0": MagicMock(), "Firm_1": MagicMock()}
        sim = SimpleNamespace(agents_of_type=lambda t: agents if t == "Firm" else {})
        creator = _creator({"Firm": {"c": {"var_value": 2}}}, simulation=sim)
        creator.initialize_entities_vars({"Firm": agents})
        creator.set_entities_vars()
        for agent in agents.values():
            agent.create_var.assert_called_once_with("c", 2)
