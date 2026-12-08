# -*- coding: utf-8 -*-
"""
Tests for EcoSimpy.observer

Unit : Observer (buffer, observation, parquet file: flush / close,
       column types, compatibility methods), ObserverCreator
"""

import os
from types import SimpleNamespace

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from EcoSimpy.modelFormat import DEFAULT_ROLE
from EcoSimpy.observer import Observer, ObserverCreator


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _sim(scenario="S1", run=0):
    return SimpleNamespace(name="Sim", agents={},
                           schedule=SimpleNamespace(scenario_name=scenario, run_nr=run))


def _observer(tmp_path, agent_vars=("c", "k"), kind="agent", flush_rows=None, sim=None):
    return Observer("obs", sim or _sim(), "Firm", agent_vars, str(tmp_path),
                    entity_kind=kind, flush_rows=flush_rows)


def _entity(name="Firm_0", **values):
    return SimpleNamespace(name=name, **values)


# ===========================================================================
# Observer — initialization
# ===========================================================================

class TestObserverInit:
    def test_attributes(self, tmp_path):
        sim = _sim()
        obs = Observer("obs", sim, "Firm", ("c", "k"), str(tmp_path))
        assert obs.name == "obs"
        assert obs.simulation is sim
        assert obs.schedule is sim.schedule
        assert obs.observable_entity == "Firm"
        assert obs.entity_kind == "agent"
        assert obs.agent_vars == ["c", "k"]
        assert obs.path_to_results == str(tmp_path)
        assert obs.flush_rows == Observer.DEFAULT_FLUSH_ROWS
        assert (obs.obs_no, obs.buffered_rows, obs.step) == (0, 0, 0)
        assert obs.writer is None and obs.closed is False and obs.observations is None

    def test_columns_for_agents(self, tmp_path):
        obs = _observer(tmp_path)
        assert obs.columns == ["simulation", "observer", "scenario", "run", "step",
                               "time", "agent_name", "agent_role", "c", "k"]
        assert obs.buffer == {column: [] for column in obs.columns}

    def test_columns_for_spaces(self, tmp_path):
        obs = _observer(tmp_path, kind="space")
        assert obs.entity_name_key == "space_name"
        assert "space_name" in obs.columns and "agent_name" not in obs.columns
        assert "agent_role" not in obs.columns

    def test_invalid_entity_kind(self, tmp_path):
        with pytest.raises(ValueError, match="entity_kind"):
            _observer(tmp_path, kind="scenario")

    def test_filename(self, tmp_path):
        obs = _observer(tmp_path)
        assert os.path.dirname(obs.filename) == str(tmp_path)
        assert os.path.basename(obs.filename).startswith("Sim_obs_")
        assert obs.filename.endswith(".parquet")
        assert ":" not in os.path.basename(obs.filename)
        assert not os.path.exists(obs.filename)  # created only on the first flush

    def test_role(self, tmp_path):
        obs = Observer("obs", _sim(), "Firm", ("c",), str(tmp_path), entity_role="exporter")
        assert obs.observable_role == "exporter"

    def test_role_defaults(self, tmp_path):
        assert _observer(tmp_path).observable_role == DEFAULT_ROLE

    def test_space_observer_has_no_role(self, tmp_path):
        obs = Observer("obs", _sim(), "Market", ("D_t",), str(tmp_path),
                       entity_kind="space", entity_role="exporter")
        assert obs.observable_role is None

    def test_custom_flush_rows(self, tmp_path):
        assert _observer(tmp_path, flush_rows="5").flush_rows == 5


class TestDefineObservableEntity:
    def test_valid(self, tmp_path):
        obs = _observer(tmp_path)
        obs.define_observable_entity("agents")
        assert obs.observable_entity == "agents"

    def test_invalid(self, tmp_path):
        with pytest.raises(ValueError):
            _observer(tmp_path).define_observable_entity("ghost")


# ===========================================================================
# Observer — observation
# ===========================================================================

class TestObserve:
    def test_row_appended(self, tmp_path):
        sim = _sim(scenario="Base", run=2)
        obs = _observer(tmp_path, sim=sim)
        obs.observe(3, _entity(c=1.5, k=2))
        row = {column: values[0] for column, values in obs.buffer.items()}
        assert row["simulation"] == "Sim"
        assert row["observer"] == "obs"
        assert row["scenario"] == "Base"
        assert row["run"] == 2
        assert row["step"] == 3
        assert row["agent_name"] == "Firm_0"
        assert (row["c"], row["k"]) == (1.5, 2)
        assert isinstance(row["time"], str)

    def test_counters(self, tmp_path):
        obs = _observer(tmp_path)
        for step in range(3):
            obs.observe(step, _entity(c=1, k=1))
        assert obs.obs_no == 3
        assert obs.buffered_rows == 3
        assert obs.step == 2

    def test_agent_role_recorded(self, tmp_path):
        obs = Observer("obs", _sim(), "Firm", ("c",), str(tmp_path), entity_role="exporter")
        obs.observe(0, SimpleNamespace(name="Firm_0", role="exporter", c=1))
        obs.observe(0, _entity(c=1))  # entity without role: the observer role
        assert obs.buffer["agent_role"] == ["exporter", "exporter"]

    def test_agent_role_in_file(self, tmp_path):
        obs = _observer(tmp_path)
        obs.observe(0, SimpleNamespace(name="Firm_0", role="r1", c=1, k=2))
        table = pq.read_table(obs.close())
        assert table.column("agent_role").to_pylist() == ["r1"]

    def test_space_observation_has_no_role(self, tmp_path):
        obs = _observer(tmp_path, kind="space")
        obs.observe(0, _entity(name="Market", c=1, k=2))
        assert "agent_role" not in obs.buffer

    def test_missing_variable_recorded_as_none(self, tmp_path):
        obs = _observer(tmp_path)
        obs.observe(0, _entity(c=1))
        assert obs.buffer["k"] == [None]

    def test_scenario_and_run_read_at_observation_time(self, tmp_path):
        sim = _sim()
        obs = _observer(tmp_path, sim=sim)
        obs.observe(0, _entity(c=1, k=1))
        sim.schedule.scenario_name, sim.schedule.run_nr = "S2", 1
        obs.observe(0, _entity(c=1, k=1))
        assert obs.buffer["scenario"] == ["S1", "S2"]
        assert obs.buffer["run"] == [0, 1]

    def test_observation_time_computed_once_per_step(self, tmp_path):
        obs = _observer(tmp_path)
        obs.step = 1
        obs.observation_time()
        obs._time = "cached"
        assert obs.observation_time() == "cached"
        obs.step = 2
        assert obs.observation_time() != "cached"


# ===========================================================================
# Observer — parquet file
# ===========================================================================

class TestFlushAndClose:
    def test_flush_without_rows_writes_nothing(self, tmp_path):
        obs = _observer(tmp_path)
        obs.flush()
        assert obs.writer is None and not os.path.exists(obs.filename)

    def test_flush_writes_and_empties_buffer(self, tmp_path):
        obs = _observer(tmp_path)
        obs.observe(0, _entity(c=1, k=2))
        obs.flush()
        assert os.path.exists(obs.filename)
        assert obs.buffered_rows == 0
        assert all(values == [] for values in obs.buffer.values())

    def test_automatic_flush_by_row_groups(self, tmp_path):
        obs = _observer(tmp_path, flush_rows=2)
        for step in range(5):
            obs.observe(step, _entity(c=step, k=0))
        assert obs.buffered_rows == 1
        filename = obs.close()
        meta = pq.ParquetFile(filename).metadata
        assert meta.num_rows == 5
        assert meta.num_row_groups == 3

    def test_close_returns_filename(self, tmp_path):
        obs = _observer(tmp_path)
        obs.observe(0, _entity(c=1, k=2))
        assert obs.close() == obs.filename
        assert obs.closed is True
        assert pq.read_table(obs.filename).num_rows == 1

    def test_close_without_observations(self, tmp_path):
        obs = _observer(tmp_path)
        assert obs.close() is None
        assert not os.path.exists(obs.filename)

    def test_close_is_idempotent(self, tmp_path):
        obs = _observer(tmp_path)
        obs.observe(0, _entity(c=1, k=2))
        assert obs.close() == obs.close() == obs.filename
        empty = _observer(tmp_path, sim=SimpleNamespace(name="Other", schedule=_sim().schedule))
        assert empty.close() is None and empty.close() is None

    def test_flush_after_close_raises(self, tmp_path):
        obs = _observer(tmp_path)
        obs.close()
        obs.observe(0, _entity(c=1, k=2))
        with pytest.raises(RuntimeError, match="is closed"):
            obs.flush()

    def test_compression_is_zstd(self, tmp_path):
        obs = _observer(tmp_path)
        obs.observe(0, _entity(c=1, k=2))
        column = pq.ParquetFile(obs.close()).metadata.row_group(0).column(0)
        assert column.compression == "ZSTD"


class TestColumnTypes:
    def _schema(self, tmp_path, rows, flush_rows=None):
        obs = _observer(tmp_path, agent_vars=("v",), flush_rows=flush_rows)
        for step, value in enumerate(rows):
            obs.observe(step, _entity(v=value))
        return pq.read_table(obs.close()).schema

    def test_key_columns(self, tmp_path):
        schema = self._schema(tmp_path, [1])
        for column in ("simulation", "observer", "scenario", "time", "agent_name",
                       "agent_role"):
            assert schema.field(column).type == pa.string()
        assert schema.field("run").type == pa.int64()
        assert schema.field("step").type == pa.int64()

    def test_numeric_variables_are_float64(self, tmp_path):
        assert self._schema(tmp_path, [1, 2]).field("v").type == pa.float64()

    def test_int_then_float_blocks_keep_one_type(self, tmp_path):
        schema = self._schema(tmp_path, [1, 2.5], flush_rows=1)
        assert schema.field("v").type == pa.float64()

    def test_null_first_block(self, tmp_path):
        obs = _observer(tmp_path, agent_vars=("v",), flush_rows=1)
        obs.observe(0, _entity())
        obs.observe(1, _entity(v=3))
        table = pq.read_table(obs.close())
        assert table.column("v").to_pylist() == [None, 3.0]

    def test_string_variable(self, tmp_path):
        assert self._schema(tmp_path, ["a", "b"]).field("v").type == pa.string()

    def test_incompatible_types_between_blocks(self, tmp_path):
        obs = _observer(tmp_path, agent_vars=("v",), flush_rows=1)
        obs.observe(0, _entity(v=1.0))
        with pytest.raises(TypeError, match="changed type"):
            obs.observe(1, _entity(v="abc"))


class TestCompatibilityMethods:
    def test_save_dataframe_closes(self, tmp_path):
        obs = _observer(tmp_path)
        obs.observe(0, _entity(c=1, k=2))
        assert obs.save_dataframe("ignored.csv") == obs.filename
        assert obs.closed

    def test_create_dataframe(self, tmp_path):
        obs = _observer(tmp_path)
        for step in range(3):
            obs.observe(step, _entity(c=step, k=step * 2))
        df = obs.create_dataframe()
        assert df is obs.observations
        assert list(df.columns) == obs.columns
        assert df["step"].tolist() == [0, 1, 2]
        assert df["k"].tolist() == [0.0, 2.0, 4.0]

    def test_create_dataframe_without_observations(self, tmp_path):
        df = _observer(tmp_path).create_dataframe()
        assert isinstance(df, pd.DataFrame) and df.empty
        assert list(df.columns)[-2:] == ["c", "k"]


# ===========================================================================
# ObserverCreator
# ===========================================================================

def _agent_obs_def(name="Firm_obs1", agent="Firm", obs_vars=("c",), role=None):
    a_def = {"observer_type": "Observer", "observer_name": name,
             "observer_agent": agent, "observable_vars": list(obs_vars)}
    if role is not None:
        a_def["observer_role"] = role
    return a_def


def _space_obs_def(name="Market_obs1", space="Market", obs_vars=("D_t",)):
    return {"observer_type": "Observer", "observer_name": name,
            "observer_space": space, "observable_vars": list(obs_vars)}


class TestObserverCreator:
    def test_empty(self, tmp_path):
        creator = ObserverCreator(_sim(), [], str(tmp_path))
        assert creator.observers == {}
        assert creator.observers_by_agent == {} and creator.observers_by_space == {}
        assert creator.observers_by_role == {}

    def test_agent_and_space_observers(self, tmp_path):
        sim = _sim()
        creator = ObserverCreator(sim, [_agent_obs_def(), _space_obs_def()], str(tmp_path))
        firm_obs, market_obs = creator.observers["Firm_obs1"], creator.observers["Market_obs1"]
        assert firm_obs.entity_kind == "agent" and firm_obs.agent_vars == ["c"]
        assert market_obs.entity_kind == "space" and market_obs.agent_vars == ["D_t"]
        assert creator.agent_observers == {"Firm_obs1": firm_obs}
        assert creator.space_observers == {"Market_obs1": market_obs}
        assert creator.observers_by_agent == {"Firm": {"Firm_obs1": firm_obs}}
        assert creator.observers_by_space == {"Market": {"Market_obs1": market_obs}}
        assert creator.observers_by_role == {"Firm": {DEFAULT_ROLE: {"Firm_obs1": firm_obs}}}
        assert firm_obs.observable_role == DEFAULT_ROLE
        assert market_obs.observable_role is None
        assert firm_obs.simulation is sim
        assert firm_obs.path_to_results == str(tmp_path)

    def test_two_observers_same_agent_type(self, tmp_path):
        creator = ObserverCreator(_sim(), [_agent_obs_def("o1"), _agent_obs_def("o2")],
                                  str(tmp_path))
        assert set(creator.observers_by_agent["Firm"]) == {"o1", "o2"}

    def test_observers_by_role(self, tmp_path):
        creator = ObserverCreator(_sim(), [
            _agent_obs_def("Firm_exporter_obs1", role="exporter"),
            _agent_obs_def("Firm_domestic_obs1", role="domestic"),
            _agent_obs_def("Household_obs1", agent="Household"),
        ], str(tmp_path))
        by_role = creator.observers_by_role
        assert {t: {r: list(o) for r, o in roles.items()} for t, roles in by_role.items()} == {
            "Firm": {"exporter": ["Firm_exporter_obs1"], "domestic": ["Firm_domestic_obs1"]},
            "Household": {DEFAULT_ROLE: ["Household_obs1"]},
        }
        assert set(creator.observers_by_agent["Firm"]) == {"Firm_exporter_obs1",
                                                           "Firm_domestic_obs1"}
        assert creator.observers["Firm_exporter_obs1"].observable_role == "exporter"
        files = {o.filename for o in creator.observers.values()}
        assert len(files) == 3

    def test_unknown_observer_type(self, tmp_path, capsys):
        a_def = dict(_agent_obs_def(), observer_type="GhostObserver")
        with pytest.raises(Exception):
            ObserverCreator(_sim(), [a_def], str(tmp_path))
        assert "GhostObserver" in capsys.readouterr().out
