# -*- coding: utf-8 -*-
"""
Tests for EcoSimpy.agent

Smoke : module/class importability
Unit  : Agent, DiscreteEventAgent, EventAgent,
        AgentPopulationCreator, AgentCreator
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from EcoSimpy.agent import (Agent, DiscreteEventAgent, EventAgent,
                            AgentPopulationCreator, AgentCreator)
from EcoSimpy.event import Event
from EcoSimpy.modelFormat import DEFAULT_ROLE


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _agent_def(agent_type="Firm", prefix="Firm", spaces=None, n=2, role=None):
    a_def = {"agent_type": agent_type, "agent_prefix": prefix,
             "agent_spaces": spaces if spaces is not None else {}, "no_of_agents": n}
    if role is not None:
        a_def["agent_role"] = role
    return a_def


def _simulation(space_names=()):
    sim = MagicMock()
    sim.spaces = {name: MagicMock(name=name) for name in space_names}
    sim.observers_by_role = {}
    sim.path_to_simulation = "/models/"
    return sim


class Firm(DiscreteEventAgent):
    pass


class Household(Agent):
    pass


def _agents_module():
    return SimpleNamespace(Firm=Firm, Household=Household)


# ===========================================================================
# Smoke
# ===========================================================================

class TestSmoke:
    @pytest.mark.parametrize("cls", [Agent, DiscreteEventAgent, EventAgent,
                                     AgentPopulationCreator, AgentCreator])
    def test_classes_callable(self, cls):
        assert callable(cls)

    def test_subclasses(self):
        assert issubclass(DiscreteEventAgent, Agent)
        assert issubclass(EventAgent, Agent)


# ===========================================================================
# Agent
# ===========================================================================

class TestAgentInit:
    def test_name_type_and_references(self):
        sim, scn = _simulation(), MagicMock()
        agent = Agent(sim, scn, 3, _agent_def(prefix="Big"))
        assert agent.name == "Big_3"
        assert agent.type == "Firm"
        assert agent.simulation is sim
        assert agent.model is sim
        assert agent.active_scenario is scn
        assert agent.alive is True
        assert agent.is_alive() is True

    def test_default_role(self):
        assert Agent(_simulation(), None, 0, _agent_def()).role == DEFAULT_ROLE

    def test_role(self):
        assert Agent(_simulation(), None, 0, _agent_def(role="exporter")).role == "exporter"

    def test_role_known_when_entering_simulation(self):
        sim = _simulation()
        roles = []
        sim.enter_simulation.side_effect = lambda name, agent: roles.append(agent.role)
        Agent(sim, None, 0, _agent_def(role="exporter"))
        assert roles == ["exporter"]

    def test_enters_simulation(self):
        sim = _simulation()
        agent = Agent(sim, None, 0, _agent_def())
        sim.enter_simulation.assert_called_once_with("Firm_0", agent)

    def test_prefix_defaults_to_type(self):
        agent = Agent(_simulation(), None, 1, {"agent_type": "Firm"})
        assert agent.name == "Firm_1"

    @pytest.mark.parametrize("spaces", [["Market"], {"Market": True}, "Market"])
    def test_enters_spaces_any_format(self, spaces):
        sim = _simulation(["Market"])
        agent = Agent(sim, None, 0, _agent_def(spaces=spaces))
        assert agent.spaces == {"Market": sim.spaces["Market"]}
        sim.spaces["Market"].enter.assert_called_once_with("Firm_0", agent)

    def test_inactive_space_skipped(self):
        sim = _simulation(["Market", "Labor"])
        agent = Agent(sim, None, 0, _agent_def(spaces={"Market": True, "Labor": False}))
        assert list(agent.spaces) == ["Market"]
        sim.spaces["Labor"].enter.assert_not_called()

    def test_missing_space_is_reported(self, capsys):
        agent = Agent(_simulation(), None, 0, _agent_def(spaces=["Nowhere"]))
        assert agent.spaces == {}
        assert "There is no space called" in capsys.readouterr().out


class TestAgentMethods:
    def test_enter_space(self):
        sim = _simulation(["Market"])
        agent = Agent(sim, None, 0, _agent_def())
        agent.enter_space("Market")
        assert agent.get_a_space("Market") is sim.spaces["Market"]

    def test_enter_unknown_space_raises(self):
        agent = Agent(_simulation(), None, 0, _agent_def())
        with pytest.raises(KeyError):
            agent.enter_space("Nowhere")

    def test_get_a_space_unknown_raises(self):
        agent = Agent(_simulation(), None, 0, _agent_def())
        with pytest.raises(KeyError, match="There is no space called Nowhere"):
            agent.get_a_space("Nowhere")

    def test_create_and_get_attribute(self):
        agent = Agent(_simulation(), None, 0, _agent_def())
        agent.create_var("wealth", 10)
        assert agent.wealth == 10
        assert agent.get_attribute("wealth") == 10

    def test_get_missing_attribute(self, capsys):
        agent = Agent(_simulation(), None, 0, _agent_def())
        assert agent.get_attribute("ghost") is None
        assert "There is no attribute called" in capsys.readouterr().out

    def test_set_active_scenario(self):
        agent = Agent(_simulation(), None, 0, _agent_def())
        scn = MagicMock()
        agent.set_active_scenario(scn)
        assert agent.active_scenario is scn

    def test_set_dead(self):
        sim = _simulation()
        agent = Agent(sim, None, 0, _agent_def())
        agent.set_dead()
        assert agent.alive is False
        assert agent.is_alive() is False
        sim.exit_simulation.assert_called_once_with("Firm_0")

    def test_step_does_nothing(self):
        assert Agent(_simulation(), None, 0, _agent_def()).step() is None

    def test_execution_loop_runs_until_dead(self):
        class Mortal(Agent):
            steps = 0

            def step(self):
                self.steps += 1
                if self.steps == 3:
                    self.set_dead()

        agent = Mortal(_simulation(), None, 0, _agent_def())
        agent.executionLoop()
        assert agent.steps == 3

    def test_set_alive_revives(self):
        agent = Agent(_simulation(), None, 0, _agent_def())
        agent.set_dead()
        agent.set_alive()
        assert agent.is_alive() is True


# ===========================================================================
# DiscreteEventAgent
# ===========================================================================

class TestDiscreteEventAgent:
    def test_my_step_starts_at_zero(self):
        agent = DiscreteEventAgent(_simulation(), None, 0, _agent_def())
        assert agent.my_step == 0
        assert agent.get_my_step() == 0

    def test_dev_step_updates_step_and_calls_step(self):
        agent = DiscreteEventAgent(_simulation(), None, 0, _agent_def())
        with patch.object(agent, "step") as step, \
                patch.object(agent, "inform_observers") as inform:
            agent.dev_step(5)
        assert agent.my_step == 5
        step.assert_called_once_with()
        inform.assert_called_once_with()

    def test_dead_agent_does_not_act(self):
        agent = DiscreteEventAgent(_simulation(), None, 0, _agent_def())
        agent.set_dead()
        with patch.object(agent, "step") as step, \
                patch.object(agent, "inform_observers") as inform:
            agent.dev_step(1)
        step.assert_not_called()
        inform.assert_not_called()

    def test_inform_observers_of_its_type_and_role(self):
        sim = _simulation()
        mine, other_role, other_type = MagicMock(), MagicMock(), MagicMock()
        sim.observers_by_role = {
            "Firm": {"exporter": {"o1": mine}, DEFAULT_ROLE: {"o2": other_role}},
            "Household": {"exporter": {"o3": other_type}},
        }
        agent = DiscreteEventAgent(sim, None, 0, _agent_def(role="exporter"))
        agent.dev_step(2)
        mine.observe.assert_called_once_with(2, agent)
        other_role.observe.assert_not_called()
        other_type.observe.assert_not_called()

    def test_inform_observers_default_role(self):
        sim = _simulation()
        obs = MagicMock()
        sim.observers_by_role = {"Firm": {DEFAULT_ROLE: {"o": obs}}}
        agent = DiscreteEventAgent(sim, None, 0, _agent_def())
        agent.dev_step(1)
        obs.observe.assert_called_once_with(1, agent)

    def test_inform_observers_without_observers(self):
        agent = DiscreteEventAgent(_simulation(), None, 0, _agent_def())
        agent.inform_observers()  # no error


# ===========================================================================
# EventAgent
# ===========================================================================

class TestEventAgent:
    def _agent(self, spaces=(), sampling=True):
        from EcoSimpy.schedule import EventSchedule
        sim = _simulation(spaces)
        sim.schedule = EventSchedule("E", sim, sampling=sampling)
        sim.schedule.now = 0
        agent = EventAgent(sim, None, 0, _agent_def(spaces=list(spaces)))
        return agent, sim

    def test_init(self):
        agent, _ = self._agent()
        assert isinstance(agent, DiscreteEventAgent)
        assert agent.my_step == 0
        assert agent.sampled_observation is True

    def test_step_takes_no_argument(self):
        agent, _ = self._agent()
        assert agent.step() is None

    def test_dev_step_updates_step(self):
        agent, _ = self._agent()
        agent.dev_step(4)
        assert agent.my_step == 4

    def test_dev_step_does_not_observe_when_sampled(self):
        agent, sim = self._agent()
        observer = MagicMock()
        sim.observers_by_role = {"Firm": {DEFAULT_ROLE: {"o": observer}}}
        agent.dev_step(1)
        observer.observe.assert_not_called()

    def test_dev_step_observes_without_sampling(self):
        agent, sim = self._agent(sampling=False)
        observer = MagicMock()
        sim.observers_by_role = {"Firm": {DEFAULT_ROLE: {"o": observer}}}
        agent.dev_step(1)
        observer.observe.assert_called_once_with(1, agent)

    def test_schedule_method_name_and_callable(self):
        agent, sim = self._agent()
        sim.schedule.now = 2
        by_name = agent.schedule(1.5, "step")
        by_function = agent.schedule_at(5, print, 1, priority=3, tag="t")
        assert (by_name.time, by_name.action, by_name.agent) == (3.5, agent.step, agent)
        assert by_name.tag == "step"
        assert (by_function.time, by_function.args, by_function.priority,
                by_function.tag) == (5, (1,), 3, "t")
        assert agent.pending_events() == [by_name, by_function]
        assert agent.now == 2

    def test_cancel_events_and_set_dead(self):
        agent, sim = self._agent()
        agent.schedule(1, "step")
        agent.schedule(2, "step")
        assert agent.cancel_events() == 2
        agent.schedule(3, "step")
        agent.set_dead()
        assert sim.schedule.events == {}
        sim.exit_simulation.assert_called_once_with(agent.name)

    def test_cancel_events_without_event_schedule(self):
        sim = _simulation()
        agent = EventAgent(sim, None, 0, _agent_def())
        sim.schedule = SimpleNamespace()
        assert agent.cancel_events() == 0

    def test_collect_space_actions(self):
        agent, sim = self._agent(["Market"])
        action = MagicMock(return_value="bought")
        sim.spaces["Market"].actions = {"buy": action}
        (event,) = agent.collect_space_actions(1)
        assert isinstance(event, Event)
        assert (event.time, event.action, event.agent, event.tag) == (1, action, agent, "buy")
        assert event.execute() == "bought"
        action.assert_called_once_with(agent)

    def test_collect_space_actions_without_actions(self):
        from EcoSimpy.space import Space
        agent, sim = self._agent()
        sim.spaces = {"M": Space(sim, "M")}
        agent.spaces = dict(sim.spaces)
        assert agent.collect_space_actions() == []


# ===========================================================================
# AgentPopulationCreator
# ===========================================================================

def _population(agents_def, sim=None):
    sim = sim or _simulation()
    with patch("EcoSimpy.agent.importlib.import_module",
               return_value=_agents_module()) as import_module:
        pop = AgentPopulationCreator(sim, "scn", agents_def)
    import_module.assert_called_once_with("agents")
    return pop


class TestAgentPopulationCreator:
    def test_new_format(self):
        pop = _population({"Firm": {"agent_type": "Firm", "no_of_agents": 3}})
        assert list(pop.get_agents()) == ["Firm_0", "Firm_1", "Firm_2"]
        assert all(isinstance(a, Firm) for a in pop.get_agents().values())

    def test_old_format(self):
        pop = _population([_agent_def("Firm", "Firm", n=2),
                           _agent_def("Household", "HH", n=1)])
        assert set(pop.get_agents()) == {"Firm_0", "Firm_1", "HH_0"}

    def test_agents_by_type(self):
        pop = _population({"Firm": {"no_of_agents": 2},
                           "HH": {"agent_type": "Household", "no_of_agents": 1}})
        assert set(pop.get_agents_by_type("Firm")) == {"Firm_0", "Firm_1"}
        assert set(pop.get_agents_by_type("Household")) == {"HH_0"}
        assert set(pop.get_all_agents_by_type()) == {"Firm", "Household"}

    def test_two_populations_same_type(self):
        pop = _population({"Small": {"agent_type": "Firm", "no_of_agents": 1},
                           "Big": {"agent_type": "Firm", "no_of_agents": 2}})
        assert set(pop.get_agents()) == {"Small_0", "Big_0", "Big_1"}
        assert set(pop.get_agents_by_type("Firm")) == {"Small_0", "Big_0", "Big_1"}

    def test_default_role(self):
        pop = _population({"Firm": {"no_of_agents": 2}})
        assert set(pop.get_agents_by_role("Firm")) == {"Firm_0", "Firm_1"}
        assert pop.get_all_agents_by_role() == {"Firm": {DEFAULT_ROLE: pop.get_agents()}}
        assert all(a.role == DEFAULT_ROLE for a in pop.get_agents().values())

    def test_same_type_different_roles(self):
        pop = _population({
            "Exp": {"agent_type": "Firm", "agent_role": "exporter", "no_of_agents": 2},
            "Dom": {"agent_type": "Firm", "agent_role": "domestic", "no_of_agents": 1},
            "HH": {"agent_type": "Household", "no_of_agents": 1},
        })
        assert set(pop.get_agents_by_type("Firm")) == {"Exp_0", "Exp_1", "Dom_0"}
        assert set(pop.get_agents_by_role("Firm", "exporter")) == {"Exp_0", "Exp_1"}
        assert set(pop.get_agents_by_role("Firm", "domestic")) == {"Dom_0"}
        assert set(pop.get_agents_by_role("Household")) == {"HH_0"}
        assert pop.get_agents()["Exp_0"].role == "exporter"
        assert isinstance(pop.get_agents()["Dom_0"], Firm)

    def test_same_type_and_role_populations_are_joined(self):
        pop = _population({"A": {"agent_type": "Firm", "agent_role": "x", "no_of_agents": 1},
                           "B": {"agent_type": "Firm", "agent_role": "x", "no_of_agents": 1}})
        assert set(pop.get_agents_by_role("Firm", "x")) == {"A_0", "B_0"}

    def test_creation_loops_by_type_then_role(self):
        pop = _population([
            _agent_def("Firm", "F1", role="a", n=1),
            _agent_def("Household", "H", n=1),
            _agent_def("Firm", "F2", role="b", n=1),
            _agent_def("Firm", "F3", role="a", n=1),
        ])
        assert list(pop.get_agents()) == ["F1_0", "F3_0", "F2_0", "H_0"]

    def test_unknown_role_query(self, capsys):
        pop = _population({"Firm": {"no_of_agents": 1}})
        assert pop.get_agents_by_role("Firm", "ghost") is None
        assert pop.get_agents_by_role("Ghost") is None
        assert "with role ghost" in capsys.readouterr().out

    def test_agents_get_scenario_and_simulation(self):
        sim = _simulation()
        pop = _population({"Firm": {"no_of_agents": 1}}, sim)
        agent = pop.get_agents()["Firm_0"]
        assert agent.simulation is sim
        assert agent.active_scenario == "scn"
        assert pop.agents_module == "/models/agents"

    def test_no_of_agents_as_string(self):
        pop = _population({"Firm": {"no_of_agents": "2"}})
        assert len(pop.get_agents()) == 2

    def test_empty(self):
        pop = _population({})
        assert pop.get_agents() == {}
        assert pop.get_all_agents_by_type() == {}

    def test_unknown_type_query(self, capsys):
        pop = _population({})
        assert pop.get_agents_by_type("Ghost") is None
        assert "There is no agent of type Ghost" in capsys.readouterr().out

    def test_undefined_class_fails(self):
        with pytest.raises(AttributeError, match="class Ghost is not defined"):
            _population({"Ghost": {"no_of_agents": 1}})


# ===========================================================================
# AgentCreator
# ===========================================================================

class TestAgentCreator:
    def _create(self, a_def, number=0, sim=None):
        with patch("EcoSimpy.agent.importlib.import_module",
                   return_value=_agents_module()):
            return AgentCreator(sim or _simulation(), "scn", a_def, number)

    def test_creates_agent(self):
        creator = self._create(_agent_def("Firm", "F"), 7)
        assert isinstance(creator.new_agent, Firm)
        assert creator.agent_name == "F_7"
        assert creator.new_agent.name == "F_7"
        assert creator.new_agent.active_scenario == "scn"

    def test_prefix_defaults_to_type(self):
        creator = self._create({"agent_type": "Household"}, 1)
        assert creator.agent_prefix == "Household"
        assert creator.new_agent.name == "Household_1"
