# -*- coding: utf-8 -*-
"""
Tests for the EcoSimpy package (__init__.py): metadata and public names
"""

import tomllib
from pathlib import Path

import pytest

import EcoSimpy

PUBLIC_NAMES = [
    "Simulation",
    "Schedule", "EventSchedule", "PoolSchedule", "MixedSchedule", "ScheduleCreator",
    "Scenario", "ScenarioCreator",
    "Agent", "DiscreteEventAgent", "EventAgent", "AgentPopulationCreator", "AgentCreator",
    "Space", "SpaceCreator",
    "Event",
    "EntityVarsCreator", "EntityVar",
    "normalize_scenarios_defs", "normalize_scenarios", "normalize_model_defs",
    "Observer", "ObserverCreator",
    "make_config_json", "generate_config_file",
]


@pytest.mark.parametrize("name", PUBLIC_NAMES)
def test_public_name_exported(name):
    assert callable(getattr(EcoSimpy, name))


def test_event_is_the_event_class():
    from EcoSimpy.event import Event
    assert EcoSimpy.Event is Event


def test_default_role_exported():
    assert EcoSimpy.DEFAULT_ROLE == "default"


def test_metadata():
    assert EcoSimpy.__title__ == "EcoSimpy"
    assert EcoSimpy.__license__ == "GPL-3.0"
    assert "Sergio Rivero" in EcoSimpy.__copyright__


def test_version_matches_pyproject():
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    with open(pyproject, "rb") as f:
        version = tomllib.load(f)["project"]["version"]
    assert EcoSimpy.__version__ == version
