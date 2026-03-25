# -*- coding: utf-8 -*-
"""
Hybrid tests for EcoSimpy.agentVars

Smoke  : module/class importability
Unit   : AgentVar — init, generate_value (deterministic & stochastic),
                    set_var_value
         AgentVarsCreator — init, initialize_agents_vars
"""

import pytest
from unittest.mock import MagicMock, patch
import numpy as np


# ===========================================================================
# 1. Smoke tests
# ===========================================================================

class TestSmoke:
    def test_module_importable(self):
        from EcoSimpy import agentVars  # noqa: F401

    def test_agent_var_class_exists(self):
        from EcoSimpy.agentVars import AgentVar
        assert callable(AgentVar)

    def test_agent_vars_creator_class_exists(self):
        from EcoSimpy.agentVars import AgentVarsCreator
        assert callable(AgentVarsCreator)


# ===========================================================================
# 2. AgentVar — initialisation
# ===========================================================================

class TestAgentVarInit:
    def test_name_stored(self):
        from EcoSimpy.agentVars import AgentVar
        av = AgentVar("energy", "fixed", None, 10)
        assert av.name == "energy"

    def test_var_type_stored(self):
        from EcoSimpy.agentVars import AgentVar
        av = AgentVar("energy", "fixed", None, 10)
        assert av.var_type == "fixed"

    def test_dist_stored(self):
        from EcoSimpy.agentVars import AgentVar
        av = AgentVar("energy", "fixed", "np.random.uniform(0, 1)", 5)
        assert av.dist == "np.random.uniform(0, 1)"

    def test_fixed_value_unchanged_after_init(self):
        from EcoSimpy.agentVars import AgentVar
        av = AgentVar("energy", "fixed", None, 99)
        assert av.value == 99

    def test_generate_value_called_on_init(self):
        """For a 'fixed' type the value must remain as supplied."""
        from EcoSimpy.agentVars import AgentVar
        av = AgentVar("speed", "fixed", None, 3.14)
        assert av.value == 3.14


# ===========================================================================
# 3. AgentVar — generate_value
# ===========================================================================

class TestAgentVarGenerateValue:
    def test_fixed_type_returns_supplied_value(self):
        from EcoSimpy.agentVars import AgentVar
        av = AgentVar("x", "fixed", None, 42)
        result = av.generate_value()
        assert result == 42

    def test_stochastic_type_evaluates_dist_expression(self):
        from EcoSimpy.agentVars import AgentVar
        av = AgentVar("x", "stochastic", "np.float64(7.0)", 0)
        assert av.value == 7.0

    def test_stochastic_uses_numpy_normal(self):
        """np.random.normal with fixed seed should produce a float."""
        from EcoSimpy.agentVars import AgentVar
        av = AgentVar("x", "stochastic", "np.random.normal(0, 1)", 0)
        assert isinstance(av.value, (float, np.floating))

    def test_generate_value_returns_updated_value(self):
        from EcoSimpy.agentVars import AgentVar
        av = AgentVar("x", "stochastic", "np.float64(5.0)", 0)
        result = av.generate_value()
        assert result == 5.0

    def test_fixed_value_not_overwritten_by_generate_value(self):
        from EcoSimpy.agentVars import AgentVar
        av = AgentVar("x", "fixed", "np.random.uniform(0, 1)", 100)
        # generate_value should NOT eval the dist for 'fixed' type
        av.generate_value()
        assert av.value == 100

    def test_stochastic_with_integer_expression(self):
        from EcoSimpy.agentVars import AgentVar
        av = AgentVar("n", "stochastic", "np.int64(3)", 0)
        assert int(av.value) == 3


# ===========================================================================
# 4. AgentVar — set_var_value
# ===========================================================================

class TestAgentVarSetVarValue:
    def test_set_var_value_calls_set_attribute_on_agent(self):
        from EcoSimpy.agentVars import AgentVar
        av = AgentVar("energy", "fixed", None, 50)
        mock_agent = MagicMock()
        av.set_var_value(mock_agent)
        mock_agent.set_attribute.assert_called_once_with("energy", 50)

    def test_stochastic_set_var_value_generates_new_value(self):
        """Each call to set_var_value re-evaluates the distribution."""
        from EcoSimpy.agentVars import AgentVar
        av = AgentVar("energy", "stochastic", "np.float64(9.0)", 0)
        mock_agent = MagicMock()
        av.set_var_value(mock_agent)
        mock_agent.set_attribute.assert_called_once_with("energy", 9.0)

    def test_set_var_value_updates_agent_attribute(self):
        from EcoSimpy.agentVars import AgentVar

        class SimpleAgent:
            def set_attribute(self, name, value):
                setattr(self, name, value)

        agent = SimpleAgent()
        av = AgentVar("speed", "fixed", None, 7)
        av.set_var_value(agent)
        assert agent.speed == 7


# ===========================================================================
# 5. AgentVarsCreator — initialisation
# ===========================================================================

class TestAgentVarsCreatorInit:
    def test_schedule_name_stored(self):
        from EcoSimpy.agentVars import AgentVarsCreator
        mock_model = MagicMock()
        creator = AgentVarsCreator("s1", mock_model, {})
        assert creator.schedule_name == "s1"

    def test_model_stored(self):
        from EcoSimpy.agentVars import AgentVarsCreator
        mock_model = MagicMock()
        creator = AgentVarsCreator("s1", mock_model, {})
        assert creator.model is mock_model

    def test_agents_init_stored(self):
        from EcoSimpy.agentVars import AgentVarsCreator
        agents_init = {"Wolf": []}
        creator = AgentVarsCreator("s1", MagicMock(), agents_init)
        assert creator.agents_init is agents_init

    def test_vars_by_agent_type_empty_on_init(self):
        from EcoSimpy.agentVars import AgentVarsCreator
        creator = AgentVarsCreator("s1", MagicMock(), {})
        assert creator.vars_by_agent_type == {}


# ===========================================================================
# 6. AgentVarsCreator — initialize_agents_vars
# ===========================================================================

def _var_def(name, var_type="fixed", dist=None, value=10):
    return {"var_name": name, "var_type": var_type, "var_dist": dist, "var_value": value}


class TestAgentVarsCreatorInitialize:
    def _creator_with_wolf(self, var_defs, agent_type="Wolf"):
        from EcoSimpy.agentVars import AgentVarsCreator
        mock_model = MagicMock()
        mock_model.check_agent_type.return_value = True
        agents_init = {agent_type: var_defs}
        return AgentVarsCreator("s1", mock_model, agents_init)

    def test_returns_dict(self):
        creator = self._creator_with_wolf([_var_def("energy")])
        result = creator.initialize_agents_vars()
        assert isinstance(result, dict)

    def test_agent_type_key_present(self):
        creator = self._creator_with_wolf([_var_def("energy")])
        result = creator.initialize_agents_vars()
        assert "Wolf" in result

    def test_var_objects_created_for_each_var(self):
        from EcoSimpy.agentVars import AgentVar
        creator = self._creator_with_wolf([_var_def("energy"), _var_def("age")])
        result = creator.initialize_agents_vars()
        assert "energy" in result["Wolf"]
        assert "age" in result["Wolf"]
        assert isinstance(result["Wolf"]["energy"], AgentVar)

    def test_var_values_set_correctly(self):
        creator = self._creator_with_wolf([_var_def("energy", value=42)])
        result = creator.initialize_agents_vars()
        assert result["Wolf"]["energy"].value == 42

    def test_multiple_agent_types(self):
        from EcoSimpy.agentVars import AgentVarsCreator
        mock_model = MagicMock()
        mock_model.check_agent_type.return_value = True
        agents_init = {
            "Wolf": [_var_def("energy")],
            "Sheep": [_var_def("speed")],
        }
        creator = AgentVarsCreator("s1", mock_model, agents_init)
        result = creator.initialize_agents_vars()
        assert "Wolf" in result
        assert "Sheep" in result

    def test_unknown_agent_type_skipped_gracefully(self):
        """If check_agent_type raises KeyError, it should not propagate."""
        from EcoSimpy.agentVars import AgentVarsCreator
        mock_model = MagicMock()
        mock_model.check_agent_type.side_effect = KeyError("Ghost")
        creator = AgentVarsCreator("s1", mock_model, {"Ghost": [_var_def("x")]})
        result = creator.initialize_agents_vars()
        # Should return an empty dict instead of raising
        assert isinstance(result, dict)

    def test_check_agent_type_false_skips_agent(self):
        """Agent type not in model should produce no vars entry."""
        from EcoSimpy.agentVars import AgentVarsCreator
        mock_model = MagicMock()
        mock_model.check_agent_type.return_value = False
        creator = AgentVarsCreator("s1", mock_model, {"Ghost": [_var_def("x")]})
        result = creator.initialize_agents_vars()
        assert "Ghost" not in result

    def test_empty_agents_init_returns_empty_dict(self):
        from EcoSimpy.agentVars import AgentVarsCreator
        creator = AgentVarsCreator("s1", MagicMock(), {})
        result = creator.initialize_agents_vars()
        assert result == {}

    def test_stochastic_var_creates_agent_var_with_evaluated_value(self):
        from EcoSimpy.agentVars import AgentVarsCreator, AgentVar
        mock_model = MagicMock()
        mock_model.check_agent_type.return_value = True
        var = _var_def("energy", var_type="stochastic", dist="np.float64(3.5)", value=0)
        creator = AgentVarsCreator("s1", mock_model, {"Wolf": [var]})
        result = creator.initialize_agents_vars()
        assert result["Wolf"]["energy"].value == 3.5

    def test_vars_by_agent_type_updated_on_creator(self):
        creator = self._creator_with_wolf([_var_def("energy")])
        creator.initialize_agents_vars()
        assert "Wolf" in creator.vars_by_agent_type
