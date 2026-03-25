# -*- coding: utf-8 -*-
"""
Hybrid tests for EcoSimpy.make_config_json

Smoke  : module and function importability
Unit   : get_abs_path, get_path_connector,
         make_config_json, generate_config_file
"""

import json
import os
import pytest
from unittest.mock import patch


# ===========================================================================
# 1. Smoke tests
# ===========================================================================

class TestSmoke:
    def test_module_importable(self):
        from EcoSimpy import make_config_json  # noqa: F401

    def test_get_abs_path_exists(self):
        from EcoSimpy.make_config_json import get_abs_path
        assert callable(get_abs_path)

    def test_get_path_connector_exists(self):
        from EcoSimpy.make_config_json import get_path_connector
        assert callable(get_path_connector)

    def test_make_config_json_exists(self):
        from EcoSimpy.make_config_json import make_config_json
        assert callable(make_config_json)

    def test_generate_config_file_exists(self):
        from EcoSimpy.make_config_json import generate_config_file
        assert callable(generate_config_file)


# ===========================================================================
# 2. get_abs_path
# ===========================================================================

class TestGetAbsPath:
    def test_returns_absolute_path(self):
        from EcoSimpy.make_config_json import get_abs_path
        result = get_abs_path("/tmp", "subdir", "file.json")
        assert os.path.isabs(result)

    def test_joins_parts(self):
        from EcoSimpy.make_config_json import get_abs_path
        result = get_abs_path("/tmp", "models", "model.json")
        assert result.endswith(os.path.join("models", "model.json"))

    def test_single_part(self):
        from EcoSimpy.make_config_json import get_abs_path
        result = get_abs_path("/tmp/mydir")
        assert result == os.path.abspath("/tmp/mydir")

    def test_normalises_relative_path(self):
        from EcoSimpy.make_config_json import get_abs_path
        result = get_abs_path(".", "subdir")
        assert os.path.isabs(result)


# ===========================================================================
# 3. get_path_connector
# ===========================================================================

class TestGetPathConnector:
    def test_posix_returns_forward_slash(self):
        from EcoSimpy.make_config_json import get_path_connector
        with patch("os.name", "posix"):
            assert get_path_connector() == "/"

    def test_windows_returns_backslash(self):
        from EcoSimpy.make_config_json import get_path_connector
        with patch("os.name", "nt"):
            assert get_path_connector() == "\\"

    def test_other_os_returns_forward_slash(self):
        from EcoSimpy.make_config_json import get_path_connector
        with patch("os.name", "java"):
            assert get_path_connector() == "/"


# ===========================================================================
# 4. make_config_json
# ===========================================================================

class TestMakeConfigJson:
    def test_returns_true_for_existing_directory(self, tmp_path):
        from EcoSimpy.make_config_json import make_config_json
        assert make_config_json(str(tmp_path)) is True

    def test_returns_false_for_nonexistent_directory(self, tmp_path):
        from EcoSimpy.make_config_json import make_config_json
        missing = str(tmp_path / "does_not_exist")
        assert make_config_json(missing) is False

    def test_creates_config_json_file(self, tmp_path):
        from EcoSimpy.make_config_json import make_config_json
        make_config_json(str(tmp_path))
        assert (tmp_path / "config.json").exists()

    def test_config_json_is_valid_json(self, tmp_path):
        from EcoSimpy.make_config_json import make_config_json
        make_config_json(str(tmp_path))
        with open(tmp_path / "config.json") as f:
            data = json.load(f)
        assert isinstance(data, dict)

    def test_config_has_required_top_level_keys(self, tmp_path):
        from EcoSimpy.make_config_json import make_config_json
        make_config_json(str(tmp_path))
        with open(tmp_path / "config.json") as f:
            data = json.load(f)
        assert "Description" in data
        assert "Version" in data
        assert "License" in data
        assert "paths" in data
        assert "files" in data

    def test_paths_section_has_all_keys(self, tmp_path):
        from EcoSimpy.make_config_json import make_config_json
        make_config_json(str(tmp_path))
        with open(tmp_path / "config.json") as f:
            data = json.load(f)
        for key in ("app", "models", "scenarios", "runs", "results", "analisys"):
            assert key in data["paths"], f"Missing paths key: {key}"

    def test_files_section_has_model_and_scenarios(self, tmp_path):
        from EcoSimpy.make_config_json import make_config_json
        make_config_json(str(tmp_path))
        with open(tmp_path / "config.json") as f:
            data = json.load(f)
        assert "model" in data["files"]
        assert "scenarios" in data["files"]

    def test_app_path_matches_target_dir(self, tmp_path):
        from EcoSimpy.make_config_json import make_config_json
        make_config_json(str(tmp_path))
        with open(tmp_path / "config.json") as f:
            data = json.load(f)
        assert data["paths"]["app"] == os.path.abspath(str(tmp_path))

    def test_model_file_path_ends_with_model_json(self, tmp_path):
        from EcoSimpy.make_config_json import make_config_json
        make_config_json(str(tmp_path))
        with open(tmp_path / "config.json") as f:
            data = json.load(f)
        assert data["files"]["model"].endswith("model.json")

    def test_scenarios_file_path_ends_with_scenarios_json(self, tmp_path):
        from EcoSimpy.make_config_json import make_config_json
        make_config_json(str(tmp_path))
        with open(tmp_path / "config.json") as f:
            data = json.load(f)
        assert data["files"]["scenarios"].endswith("scenarios.json")

    def test_paths_are_absolute(self, tmp_path):
        from EcoSimpy.make_config_json import make_config_json
        make_config_json(str(tmp_path))
        with open(tmp_path / "config.json") as f:
            data = json.load(f)
        for key, val in data["paths"].items():
            assert os.path.isabs(val), f"Path '{key}' is not absolute: {val}"

    def test_version_value(self, tmp_path):
        from EcoSimpy.make_config_json import make_config_json
        make_config_json(str(tmp_path))
        with open(tmp_path / "config.json") as f:
            data = json.load(f)
        assert data["Version"] == "0.0.1"

    def test_no_file_written_when_dir_missing(self, tmp_path):
        from EcoSimpy.make_config_json import make_config_json
        missing = str(tmp_path / "ghost")
        make_config_json(missing)
        assert not (tmp_path / "ghost" / "config.json").exists()

    def test_config_json_indented(self, tmp_path):
        """File should be human-readable (indented), not a single line."""
        from EcoSimpy.make_config_json import make_config_json
        make_config_json(str(tmp_path))
        raw = (tmp_path / "config.json").read_text()
        assert "\n" in raw


# ===========================================================================
# 5. generate_config_file
# ===========================================================================

class TestGenerateConfigFile:
    def test_creates_config_in_cwd(self, tmp_path):
        from EcoSimpy.make_config_json import generate_config_file
        original_cwd = os.getcwd()
        try:
            os.chdir(str(tmp_path))
            generate_config_file()
            assert (tmp_path / "config.json").exists()
        finally:
            os.chdir(original_cwd)

    def test_delegates_to_make_config_json(self, tmp_path):
        from EcoSimpy.make_config_json import generate_config_file
        with patch("EcoSimpy.make_config_json.make_config_json") as mock_make:
            mock_make.return_value = True
            with patch("os.getcwd", return_value=str(tmp_path)):
                generate_config_file()
            mock_make.assert_called_once_with(str(tmp_path))
