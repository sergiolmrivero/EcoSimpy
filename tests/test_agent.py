# -*- coding: utf-8 -*-
"""
Hybrid tests for EcoSimpy.agent

Smoke  : module/class importability
Unit   : Agent, DiscreteEventAgent, EventAgent
         AgentPopulationCreator, AgentCreator
"""

import sys
import importlib
import pytest
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _make_agent_def(agent_type="Wolf", prefix="wolf", spaces=None):
    return {
        "agent_type": agent_type,
        "agent_prefix": prefix,
        "agent_spaces": spaces or [],
    }


def _make_mocks(spaces=None):
    """Return (mock_simulation, mock_model) with optional space stubs."""
    mock_sim = MagicMock()
    mock_sim.active_scenario = MagicMock()

    mock_model = MagicMock()
    mock_model.enter_model = MagicMock()
    mock_model.exit_model = MagicMock()

    if spaces:
        mock_model.spaces = {
            name: MagicMock() for name in spaces
        }
    else:
        mock_model.spaces = {}

    return mock_sim, mock_model


# ===========================================================================
# 1. Smoke tests
# ===========================================================================

class TestSmoke:
    def test_module_importable(self):
        from EcoSimpy import agent  # noqa: F401

    def test_agent_class_exists(self):
        from EcoSimpy.agent import Agent
        assert callable(Agent)

    def test_discrete_event_agent_exists(self):
        from EcoSimpy.agent import DiscreteEventAgent
        assert callable(DiscreteEventAgent)

    def test_event_agent_exists(self):
        from EcoSimpy.agent import EventAgent
        assert callable(EventAgent)

    def test_agent_population_creator_exists(self):
        from EcoSimpy.agent import AgentPopulationCreator
        assert callable(AgentPopulationCreator)

    def test_agent_creator_exists(self):
        from EcoSimpy.agent import AgentCreator
        assert callable(AgentCreator)


# ===========================================================================
# 2. Agent — initialisation
# ===========================================================================

class TestAgentInit:
    def test_name_built_from_prefix_and_number(self):
        from EcoSimpy.agent import Agent
        sim, model = _make_mocks()
        agent = Agent(sim, model, 3, _make_agent_def(prefix="wolf"))
        assert agent.name == "wolf_3"

    def test_type_set_from_def(self):
        from EcoSimpy.agent import Agent
        sim, model = _make_mocks()
        agent = Agent(sim, model, 0, _make_agent_def(agent_type="Sheep"))
        assert agent.type == "Sheep"

    def test_alive_is_true_on_creation(self):
        from EcoSimpy.agent import Agent
        sim, model = _make_mocks()
        agent = Agent(sim, model, 0, _make_agent_def())
        assert agent.alive is True

    def test_simulation_and_model_stored(self):
        from EcoSimpy.agent import Agent
        sim, model = _make_mocks()
        agent = Agent(sim, model, 0, _make_agent_def())
        assert agent.simulation is sim
        assert agent.model is model

    def test_enter_model_called(self):
        from EcoSimpy.agent import Agent
        sim, model = _make_mocks()
        Agent(sim, model, 7, _make_agent_def(prefix="fox"))
        model.enter_model.assert_called_once_with("fox_7", model.enter_model.call_args[0][1])

    def test_active_scenario_taken_from_simulation(self):
        from EcoSimpy.agent import Agent
        sim, model = _make_mocks()
        scenario = MagicMock()
        sim.active_scenario = scenario
        agent = Agent(sim, model, 0, _make_agent_def())
        assert agent.active_scenario is scenario

    def test_spaces_dict_empty_when_no_spaces_in_def(self):
        from EcoSimpy.agent import Agent
        sim, model = _make_mocks()
        agent = Agent(sim, model, 0, _make_agent_def(spaces=[]))
        assert agent.spaces == {}

    def test_agent_enters_defined_spaces(self):
        from EcoSimpy.agent import Agent
        sim, model = _make_mocks(spaces=["forest", "river"])
        agent = Agent(sim, model, 0, _make_agent_def(spaces=["forest", "river"]))
        assert "forest" in agent.spaces
        assert "river" in agent.spaces
        model.spaces["forest"].enter.assert_called_once()
        model.spaces["river"].enter.assert_called_once()

    def test_missing_space_does_not_raise(self):
        """A missing space should print a warning, not raise."""
        from EcoSimpy.agent import Agent
        sim, model = _make_mocks()
        model.spaces = {}  # space "jungle" does not exist
        # Should not raise — just print a warning
        Agent(sim, model, 0, _make_agent_def(spaces=["jungle"]))


# ===========================================================================
# 3. Agent — get/set attribute
# ===========================================================================

class TestAgentAttributes:
    def _make_agent(self):
        from EcoSimpy.agent import Agent
        sim, model = _make_mocks()
        return Agent(sim, model, 0, _make_agent_def())

    def test_set_and_get_attribute(self):
        agent = self._make_agent()
        agent.set_attribute("energy", 42)
        assert agent.get_attribute("energy") == 42

    def test_get_attribute_returns_none_for_missing(self):
        agent = self._make_agent()
        result = agent.get_attribute("nonexistent_attr")
        assert result is None

    def test_get_attribute_existing_builtin(self):
        agent = self._make_agent()
        assert agent.get_attribute("name") == agent.name


# ===========================================================================
# 4. Agent — get_a_space
# ===========================================================================

class TestAgentGetSpace:
    def test_returns_space_when_present(self):
        from EcoSimpy.agent import Agent
        sim, model = _make_mocks(spaces=["forest"])
        agent = Agent(sim, model, 0, _make_agent_def(spaces=["forest"]))
        space = agent.get_a_space("forest")
        assert space is model.spaces["forest"]

    def test_raises_key_error_for_missing_space(self):
        from EcoSimpy.agent import Agent
        sim, model = _make_mocks()
        agent = Agent(sim, model, 0, _make_agent_def())
        with pytest.raises(KeyError, match="no space called"):
            agent.get_a_space("nowhere")


# ===========================================================================
# 5. Agent — dead / step
# ===========================================================================

class TestAgentLifecycle:
    def _make_agent(self):
        from EcoSimpy.agent import Agent
        sim, model = _make_mocks()
        return Agent(sim, model, 0, _make_agent_def())

    def test_dead_calls_exit_model(self):
        agent = self._make_agent()
        agent.dead()
        agent.model.exit_model.assert_called_once_with(agent.name)

    def test_dead_sets_alive_false(self):
        agent = self._make_agent()
        agent.dead()
        assert agent.alive is False

    def test_step_does_not_raise(self):
        agent = self._make_agent()
        agent.step()  # default step is a no-op


# ===========================================================================
# 6. DiscreteEventAgent
# ===========================================================================

class TestDiscreteEventAgent:
    def _make_dea(self):
        from EcoSimpy.agent import DiscreteEventAgent
        sim, model = _make_mocks()
        return DiscreteEventAgent(sim, model, 0, _make_agent_def())

    def test_inherits_agent(self):
        from EcoSimpy.agent import Agent, DiscreteEventAgent
        dea = self._make_dea()
        assert isinstance(dea, Agent)

    def test_alive_on_creation(self):
        dea = self._make_dea()
        assert dea.alive is True

    def test_dev_step_calls_step_when_alive(self):
        dea = self._make_dea()
        dea.step = MagicMock()
        dea.dev_step(5)
        dea.step.assert_called_once()

    def test_dev_step_stores_step_value(self):
        dea = self._make_dea()
        dea.dev_step(7)
        assert dea.my_step == 7

    def test_dev_step_skips_step_when_dead(self):
        dea = self._make_dea()
        dea.alive = False
        dea.step = MagicMock()
        dea.dev_step(3)
        dea.step.assert_not_called()


# ===========================================================================
# 7. EventAgent
# ===========================================================================

class TestEventAgent:
    def _make_ea(self):
        from EcoSimpy.agent import EventAgent
        sim, model = _make_mocks()
        return EventAgent(sim, model, 0, _make_agent_def())

    def test_inherits_agent(self):
        from EcoSimpy.agent import Agent, EventAgent
        ea = self._make_ea()
        assert isinstance(ea, Agent)

    def test_my_step_initialised_to_zero(self):
        ea = self._make_ea()
        assert ea.my_step == 0

    def test_an_event_initialised_to_none(self):
        ea = self._make_ea()
        assert ea.an_event is None


# ===========================================================================
# 8. AgentPopulationCreator
# ===========================================================================

class TestAgentPopulationCreator:
    def _agents_def(self, n=2):
        return [
            {
                "agent_type": "Wolf",
                "agent_prefix": "wolf",
                "no_of_agents": str(n),
                "agent_spaces": [],
            }
        ]

    def test_creates_expected_number_of_agents(self):
        from EcoSimpy.agent import AgentPopulationCreator

        # Stub out the dynamically-imported "agents" module
        mock_agents_module = MagicMock()
        mock_sim = MagicMock()
        mock_sim.active_scenario = MagicMock()
        mock_sim.path_to_model = "/fake/path/"
        mock_model = MagicMock()
        mock_model.name = "TestModel"
        mock_model.enter_model = MagicMock()
        mock_model.spaces = {}

        # Create a real Wolf subclass in the stub module so instantiation works
        from EcoSimpy.agent import Agent

        class Wolf(Agent):
            pass

        mock_agents_module.Wolf = Wolf

        with patch("importlib.import_module", return_value=mock_agents_module):
            creator = AgentPopulationCreator(mock_sim, mock_model, self._agents_def(n=3))

        assert len(creator.agents) == 3

    def test_agents_by_type_populated(self):
        from EcoSimpy.agent import AgentPopulationCreator, Agent

        mock_agents_module = MagicMock()
        mock_sim = MagicMock()
        mock_sim.active_scenario = MagicMock()
        mock_sim.path_to_model = "/fake/path/"
        mock_model = MagicMock()
        mock_model.name = "TestModel"
        mock_model.enter_model = MagicMock()
        mock_model.spaces = {}

        class Wolf(Agent):
            pass

        mock_agents_module.Wolf = Wolf

        with patch("importlib.import_module", return_value=mock_agents_module):
            creator = AgentPopulationCreator(mock_sim, mock_model, self._agents_def(n=2))

        assert "Wolf" in creator.agents_by_type
        assert len(creator.agents_by_type["Wolf"]) == 2

    def test_agent_names_follow_prefix_number_pattern(self):
        from EcoSimpy.agent import AgentPopulationCreator, Agent

        mock_agents_module = MagicMock()
        mock_sim = MagicMock()
        mock_sim.active_scenario = MagicMock()
        mock_sim.path_to_model = "/fake/"
        mock_model = MagicMock()
        mock_model.name = "M"
        mock_model.enter_model = MagicMock()
        mock_model.spaces = {}

        class Wolf(Agent):
            pass

        mock_agents_module.Wolf = Wolf

        with patch("importlib.import_module", return_value=mock_agents_module):
            creator = AgentPopulationCreator(mock_sim, mock_model, self._agents_def(n=2))

        assert "wolf_0" in creator.agents
        assert "wolf_1" in creator.agents


# ===========================================================================
# 9. AgentCreator
# ===========================================================================

class TestAgentCreator:
    def _agent_def(self):
        return {
            "agent_type": "Wolf",
            "agent_prefix": "wolf",
            "no_of_agents": "1",
            "agent_spaces": [],
        }

    def test_creates_single_agent(self):
        from EcoSimpy.agent import AgentCreator, Agent

        mock_agents_module = MagicMock()
        mock_sim = MagicMock()
        mock_sim.active_scenario = MagicMock()
        mock_model = MagicMock()
        mock_model.enter_model = MagicMock()
        mock_model.spaces = {}

        class Wolf(Agent):
            pass

        mock_agents_module.Wolf = Wolf

        with patch("importlib.import_module", return_value=mock_agents_module):
            creator = AgentCreator(mock_sim, mock_model, self._agent_def(), 0)

        assert isinstance(creator.new_agent, Wolf)

    def test_agent_name_from_prefix_and_number(self):
        from EcoSimpy.agent import AgentCreator, Agent

        mock_agents_module = MagicMock()
        mock_sim = MagicMock()
        mock_sim.active_scenario = MagicMock()
        mock_model = MagicMock()
        mock_model.enter_model = MagicMock()
        mock_model.spaces = {}

        class Wolf(Agent):
            pass

        mock_agents_module.Wolf = Wolf

        with patch("importlib.import_module", return_value=mock_agents_module):
            creator = AgentCreator(mock_sim, mock_model, self._agent_def(), 5)

        assert creator.agent_name == "wolf_5"
