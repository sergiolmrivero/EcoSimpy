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


def test_pyproject_reads_version_from_package():
    # __version__ is the single source of the version: pyproject.toml declares
    # it dynamic and setuptools reads it from EcoSimpy.__version__
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    with open(pyproject, "rb") as f:
        config = tomllib.load(f)
    assert "version" in config["project"]["dynamic"]
    assert config["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "EcoSimpy.__version__"}
    assert EcoSimpy.__version__
