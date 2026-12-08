# -*- coding: utf-8 -*-
"""
Tests for EcoSimpy.space

Unit : Space (enter, exit, update, dev_update, inform_observers, create_var)
       SpaceCreator
"""

from collections import OrderedDict
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from EcoSimpy.space import Space, SpaceCreator


class Market(Space):
    pass


class Labor(Space):
    pass


def _sim(**observers_by_space):
    sim = SimpleNamespace(name="Sim")
    if observers_by_space:
        sim.observers_by_space = observers_by_space
    return sim


# ===========================================================================
# Space
# ===========================================================================

class TestSpaceInit:
    def test_attributes(self):
        sim = _sim()
        space = Space(sim, "S")
        assert space.simulation is sim
        assert space.model is sim
        assert space.name == "S"
        assert space.type == "Space"
        assert isinstance(space.agents, OrderedDict) and not space.agents
        assert space.my_step == 0

    def test_type_is_subclass_name(self):
        assert Market(_sim(), "M1").type == "Market"


class TestSpaceAgents:
    def test_enter(self):
        space, agent = Space(_sim(), "S"), object()
        space.enter("a", agent)
        assert space.agents == {"a": agent}

    def test_enter_twice_keeps_first(self):
        space, first, second = Space(_sim(), "S"), object(), object()
        space.enter("a", first)
        space.enter("a", second)
        assert space.agents["a"] is first

    def test_enter_keeps_order(self):
        space = Space(_sim(), "S")
        for name in ("c", "a", "b"):
            space.enter(name, object())
        assert list(space.agents) == ["c", "a", "b"]

    def test_exit(self):
        space = Space(_sim(), "S")
        space.enter("a", object())
        space.exit("a")
        assert "a" not in space.agents

    def test_exit_missing_agent(self):
        Space(_sim(), "S").exit("ghost")  # no error


class TestSpaceUpdate:
    def test_update_does_nothing(self):
        assert Space(_sim(), "S").update() is None

    def test_dev_update(self):
        space = Space(_sim(), "S")
        with patch.object(space, "update") as update, \
                patch.object(space, "inform_observers") as inform:
            space.dev_update(3)
        assert space.my_step == 3
        update.assert_called_once_with()
        inform.assert_called_once_with()

    def test_inform_observers_of_this_space_only(self):
        mine, other = MagicMock(), MagicMock()
        sim = _sim(S={"o1": mine}, T={"o2": other})
        space = Space(sim, "S")
        space.dev_update(4)
        mine.observe.assert_called_once_with(4, space)
        other.observe.assert_not_called()

    def test_inform_observers_simulation_without_observers(self):
        Space(_sim(), "S").inform_observers()  # no error

    def test_create_var(self):
        space = Space(_sim(), "S")
        space.create_var("D_t", 10)
        assert space.D_t == 10


# ===========================================================================
# SpaceCreator
# ===========================================================================

def _create(spaces_def, sim=None):
    module = SimpleNamespace(Market=Market, Labor=Labor)
    with patch("EcoSimpy.space.importlib.import_module", return_value=module) as imp:
        creator = SpaceCreator(sim or _sim(), spaces_def)
    imp.assert_called_once_with("spaces")
    return creator


class TestSpaceCreator:
    def test_new_format(self):
        creator = _create({"Market": {"space_type": "Market"}})
        assert isinstance(creator.spaces["Market"], Market)
        assert creator.spaces["Market"].name == "Market"

    def test_type_defaults_to_name(self):
        assert isinstance(_create({"Labor": {}}).spaces["Labor"], Labor)

    def test_old_format(self):
        creator = _create([{"space_type": "Market", "space_name": "M1"},
                           {"space_type": "Labor", "space_name": "L1"}])
        assert list(creator.spaces) == ["M1", "L1"]

    def test_two_spaces_same_type(self):
        creator = _create({"M1": {"space_type": "Market"}, "M2": {"space_type": "Market"}})
        assert creator.spaces["M1"] is not creator.spaces["M2"]
        assert all(isinstance(s, Market) for s in creator.spaces.values())

    def test_spaces_get_simulation(self):
        sim = _sim()
        creator = _create({"Market": {}}, sim)
        assert creator.spaces_simulation is sim
        assert creator.spaces["Market"].simulation is sim

    def test_empty(self):
        assert _create(None).spaces == {}

    def test_undefined_class_fails(self):
        # the 'except NameError' does not catch the AttributeError raised by eval
        with pytest.raises(AttributeError):
            _create({"Ghost": {}})
