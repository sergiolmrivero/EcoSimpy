# -*- coding: utf-8 -*-
"""
Tests for EcoSimpy.make_config_json

Unit : get_abs_path, get_path_connector, make_config_json,
       generate_config_file
"""

import importlib
import json
import os

import pytest

from EcoSimpy.make_config_json import (get_abs_path, get_path_connector,
                                       make_config_json, generate_config_file)

# EcoSimpy.make_config_json (the attribute) is the function: get the module
mcj = importlib.import_module("EcoSimpy.make_config_json")

PATH_KEYS = {"app", "runs", "results", "analisys", "models", "scenarios"}


def _read(directory):
    with open(os.path.join(directory, "config.json")) as f:
        return json.load(f)


class TestHelpers:
    def test_get_abs_path(self, tmp_path):
        assert get_abs_path(str(tmp_path), "a", "..", "b") == str(tmp_path / "b")

    def test_get_abs_path_relative(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        assert get_abs_path("x") == str(tmp_path / "x")

    @pytest.mark.parametrize("os_name, connector", [("posix", "/"), ("nt", "\\")])
    def test_get_path_connector(self, monkeypatch, os_name, connector):
        monkeypatch.setattr(mcj.os, "name", os_name)
        assert get_path_connector() == connector


class TestMakeConfigJson:
    def test_creates_valid_file(self, tmp_path):
        assert make_config_json(str(tmp_path)) is True
        config = _read(tmp_path)
        assert set(config) == {"Description", "License", "paths"}
        assert config["License"] == "GPL-3.0"
        assert set(config["paths"]) == PATH_KEYS

    def test_paths(self, tmp_path):
        make_config_json(str(tmp_path))
        paths = _read(tmp_path)["paths"]
        assert paths["app"] == str(tmp_path)
        for key in PATH_KEYS - {"app"}:
            assert paths[key] == str(tmp_path / key) + os.sep

    def test_relative_directory(self, tmp_path, monkeypatch):
        (tmp_path / "sim").mkdir()
        monkeypatch.chdir(tmp_path)
        make_config_json("sim")
        assert _read(tmp_path / "sim")["paths"]["app"] == str(tmp_path / "sim")

    def test_default_is_current_directory(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        assert make_config_json() is True
        assert _read(tmp_path)["paths"]["app"] == str(tmp_path)

    def test_missing_directory(self, tmp_path, capsys):
        missing = tmp_path / "missing"
        assert make_config_json(str(missing)) is False
        assert not missing.exists()
        assert "Directory does not exist" in capsys.readouterr().out

    def test_overwrites_existing_file(self, tmp_path):
        (tmp_path / "config.json").write_text("old content")
        make_config_json(str(tmp_path))
        assert "paths" in _read(tmp_path)

    def test_success_message(self, tmp_path, capsys):
        make_config_json(str(tmp_path))
        assert "generated successfully" in capsys.readouterr().out


class TestGenerateConfigFile:
    def test_creates_in_current_directory(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        generate_config_file()
        assert (tmp_path / "config.json").exists()
        assert "Generated config.json file at" in capsys.readouterr().out
