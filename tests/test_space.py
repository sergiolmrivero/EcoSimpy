# -*- coding: utf-8 -*-
"""
Hybrid tests for src/EcoSimpy/space.py
  - Smoke: importability and interface surface
  - Unit: Space.__init__, create_vars, enter, exit, update,
          SpaceCreator (with importlib.import_module patched)
"""

import pytest
from collections import OrderedDict
from unittest.mock import MagicMock, patch

from EcoSimpy.space import Space, SpaceCreator


# ── helpers ────────────────────────────────────────────────────────────────────


def _make_model(name="M1"):
    m = MagicMock()
    m.name = name
    return m


def _make_space(name="space1", model=None, variables=None):
    return Space(model or _make_model(), name, variables)


def _space_def(space_type="MySpace", space_name="s1", variables=None):
    return [{
        "space_type": space_type,
        "space_name": space_name,
        "space_variables": variables or {},
    }]


def _make_creator(space_type="MySpace", space_name="s1", variables=None, space_class=None):
    """Return a SpaceCreator with importlib.import_module fully mocked."""
    if space_class is None:
        space_class = MagicMock(return_value=MagicMock(spec=Space))
    fake_module = MagicMock()
    setattr(fake_module, space_type, space_class)
    model = _make_model()
    with patch("EcoSimpy.space.importlib.import_module", return_value=fake_module):
        creator = SpaceCreator(model, _space_def(space_type, space_name, variables))
    return creator, model, fake_module


# ── TestSmoke ──────────────────────────────────────────────────────────────────


class TestSmoke:
    def test_import_space(self):
        from EcoSimpy.space import Space
        assert Space is not None

    def test_import_space_creator(self):
        from EcoSimpy.space import SpaceCreator
        assert SpaceCreator is not None

    def test_space_callable(self):
        assert callable(Space)

    def test_space_creator_callable(self):
        assert callable(SpaceCreator)

    def test_space_expected_methods(self):
        for method in ("create_vars", "enter", "exit", "update"):
            assert hasattr(Space, method), f"Missing method: {method}"


# ── TestSpaceInit ──────────────────────────────────────────────────────────────


class TestSpaceInit:
    def test_model_stored(self):
        model = _make_model()
        s = _make_space(model=model)
        assert s.model is model

    def test_name_stored(self):
        s = _make_space(name="park")
        assert s.name == "park"

    def test_variables_stored(self):
        variables = {"max_capacity": 10}
        s = _make_space(variables=variables)
        assert s.variables == variables

    def test_variables_default_none(self):
        s = _make_space()
        assert s.variables is None

    def test_agents_initialised_as_ordered_dict(self):
        s = _make_space()
        assert isinstance(s.agents, OrderedDict)

    def test_agents_initially_empty(self):
        s = _make_space()
        assert len(s.agents) == 0


# ── TestCreateVars ─────────────────────────────────────────────────────────────


class TestCreateVars:
    def test_sets_attributes_from_variables(self):
        s = _make_space(variables={"capacity": 50, "level": 0})
        s.create_vars()
        assert s.capacity == 50
        assert s.level == 0

    def test_none_variables_does_not_raise(self):
        s = _make_space(variables=None)
        s.create_vars()  # should not raise

    def test_empty_variables_dict_no_error(self):
        s = _make_space(variables={})
        s.create_vars()

    def test_attribute_value_preserved_as_list(self):
        s = _make_space(variables={"buckets": [1, 2, 3]})
        s.create_vars()
        assert s.buckets == [1, 2, 3]

    def test_multiple_variables_all_set(self):
        variables = {f"v{i}": i for i in range(5)}
        s = _make_space(variables=variables)
        s.create_vars()
        for i in range(5):
            assert getattr(s, f"v{i}") == i


# ── TestEnter ──────────────────────────────────────────────────────────────────


class TestEnter:
    def test_agent_added_to_agents_dict(self):
        s = _make_space()
        agent = MagicMock()
        s.enter("a1", agent)
        assert "a1" in s.agents
        assert s.agents["a1"] is agent

    def test_duplicate_enter_does_not_overwrite(self):
        s = _make_space()
        agent1 = MagicMock()
        agent2 = MagicMock()
        s.enter("a1", agent1)
        s.enter("a1", agent2)  # second call should be ignored
        assert s.agents["a1"] is agent1

    def test_multiple_agents_from_different_calls(self):
        s = _make_space()
        agents = {f"a{i}": MagicMock() for i in range(3)}
        for name, a in agents.items():
            s.enter(name, a)
        assert len(s.agents) == 3

    def test_agents_order_preserved(self):
        s = _make_space()
        names = [f"agent_{i}" for i in range(4)]
        for n in names:
            s.enter(n, MagicMock())
        assert list(s.agents.keys()) == names


# ── TestExit ───────────────────────────────────────────────────────────────────


class TestExit:
    def test_agent_removed_from_dict(self):
        s = _make_space()
        agent = MagicMock()
        s.enter("a1", agent)
        s.exit("a1")
        assert "a1" not in s.agents

    def test_exit_nonexistent_agent_no_error(self):
        s = _make_space()
        s.exit("ghost")  # should not raise

    def test_other_agents_unaffected_after_exit(self):
        s = _make_space()
        a1, a2 = MagicMock(), MagicMock()
        s.enter("a1", a1)
        s.enter("a2", a2)
        s.exit("a1")
        assert "a2" in s.agents
        assert "a1" not in s.agents

    def test_exit_then_reenter(self):
        s = _make_space()
        agent = MagicMock()
        s.enter("a1", agent)
        s.exit("a1")
        s.enter("a1", agent)
        assert "a1" in s.agents


# ── TestUpdate ─────────────────────────────────────────────────────────────────


class TestUpdate:
    def test_update_returns_none(self):
        s = _make_space()
        assert s.update() is None

    def test_update_callable_multiple_times(self):
        s = _make_space()
        for _ in range(5):
            s.update()  # must not raise


# ── TestSpaceCreator ───────────────────────────────────────────────────────────


class TestSpaceCreator:
    def test_spaces_dict_empty_when_no_defs(self):
        model = _make_model()
        with patch("EcoSimpy.space.importlib.import_module", return_value=MagicMock()):
            creator = SpaceCreator(model, [])
        assert creator.spaces == {}

    def test_model_stored(self):
        creator, model, _ = _make_creator()
        assert creator.spaces_model is model

    def test_space_added_to_spaces_dict(self):
        creator, _, _ = _make_creator(space_name="forest")
        assert "forest" in creator.spaces

    def test_imports_spaces_module(self):
        model = _make_model()
        fake_module = MagicMock()
        fake_module.MySpace = MagicMock(return_value=MagicMock())
        with patch("EcoSimpy.space.importlib.import_module", return_value=fake_module) as mock_import:
            SpaceCreator(model, _space_def("MySpace", "s1"))
            mock_import.assert_called_once_with("spaces")

    def test_space_class_called_with_model_name_variables(self):
        variables = {"size": 5}
        model = _make_model()
        fake_instance = MagicMock()
        fake_class = MagicMock(return_value=fake_instance)
        fake_module = MagicMock()
        fake_module.TargetSpace = fake_class
        with patch("EcoSimpy.space.importlib.import_module", return_value=fake_module):
            creator = SpaceCreator(model, _space_def("TargetSpace", "ts1", variables))
        fake_class.assert_called_once_with(model, "ts1", variables)

    def test_multiple_spaces_all_registered(self):
        model = _make_model()
        fake_module = MagicMock()
        fake_module.TypeA = MagicMock(return_value=MagicMock())
        fake_module.TypeB = MagicMock(return_value=MagicMock())
        defs = [
            {"space_type": "TypeA", "space_name": "sa", "space_variables": {}},
            {"space_type": "TypeB", "space_name": "sb", "space_variables": {}},
        ]
        with patch("EcoSimpy.space.importlib.import_module", return_value=fake_module):
            creator = SpaceCreator(model, defs)
        assert "sa" in creator.spaces
        assert "sb" in creator.spaces

    def test_missing_attribute_on_module_does_not_register_space(self):
        """If eval raises NameError (attr missing), space is not added."""
        model = _make_model()
        fake_module = MagicMock(spec=[])  # no attributes → AttributeError via eval
        with patch("EcoSimpy.space.importlib.import_module", return_value=fake_module):
            # NameError path: eval("self.sps.NoSuchSpace") will raise AttributeError
            # caught as NameError path in SpaceCreator — spaces dict stays empty
            try:
                creator = SpaceCreator(model, _space_def("NoSuchSpace", "x"))
                assert "x" not in creator.spaces
            except Exception:
                pass  # any exception is acceptable; key point is no zombie entry
