# -*- coding: utf-8 -*-
"""
Tests for EcoSimpy.probDistributions

Unit : the distribution functions, get_distribution and generate_value
"""

import numpy as np
import pytest

from EcoSimpy import probDistributions as pd_
from EcoSimpy.probDistributions import DISTRIBUTIONS, generate_value, get_distribution

# name -> (parameters, the equivalent np.random call)
CASES = {
    "normal": ({"loc": 1.0, "scale": 2.0}, lambda: np.random.normal(1.0, 2.0)),
    "uniform": ({"low": 2.0, "high": 3.0}, lambda: np.random.uniform(2.0, 3.0)),
    "lognormal": ({"mean": 0.5, "sigma": 0.1}, lambda: np.random.lognormal(0.5, 0.1)),
    "exponential": ({"scale": 2.0}, lambda: np.random.exponential(2.0)),
    "beta": ({"a": 2.0, "b": 3.0}, lambda: np.random.beta(2.0, 3.0)),
    "gamma": ({"shape": 2.0, "scale": 1.5}, lambda: np.random.gamma(2.0, 1.5)),
    "triangular": ({"left": 0, "mode": 1, "right": 3}, lambda: np.random.triangular(0, 1, 3)),
    "bernoulli": ({"p": 0.3}, lambda: bool(np.random.random() < 0.3)),
    "binomial": ({"n": 10, "p": 0.5}, lambda: np.random.binomial(10, 0.5)),
    "poisson": ({"lam": 4.0}, lambda: np.random.poisson(4.0)),
    "randint": ({"low": 1, "high": 7}, lambda: np.random.randint(1, 7)),
    "choice": ({"a": [1, 2, 3], "p": [0.2, 0.3, 0.5]},
               lambda: np.random.choice([1, 2, 3], p=[0.2, 0.3, 0.5])),
    "multinomial": ({"n": 10, "pvals": [0.2, 0.8]},
                    lambda: np.random.multinomial(10, [0.2, 0.8])),
}


def test_every_distribution_has_a_case():
    assert set(DISTRIBUTIONS) == set(CASES)


@pytest.mark.parametrize("name", sorted(CASES))
def test_same_draw_as_numpy(name):
    parameters, numpy_call = CASES[name]
    np.random.seed(123)
    expected = numpy_call()
    np.random.seed(123)
    value = generate_value({"distribution": name, "parameters": parameters})
    assert np.array_equal(value, expected)


def test_parameters_by_position():
    np.random.seed(1)
    expected = np.random.normal(5.0, 0.5)
    np.random.seed(1)
    assert generate_value({"distribution": "normal", "parameters": [5.0, 0.5]}) == expected


def test_no_parameters_uses_defaults():
    assert 0 <= generate_value({"distribution": "uniform"}) < 1
    assert 0 <= generate_value({"distribution": "uniform", "parameters": None}) < 1


@pytest.mark.parametrize("name", ["lognormal", "np.random.lognormal", " LogNormal "])
def test_get_distribution_names(name):
    assert get_distribution(name) is pd_.lognormal


def test_get_distribution_unknown():
    with pytest.raises(ValueError, match="unknown distribution"):
        get_distribution("cauchy_xyz")


def test_get_distribution_not_string():
    with pytest.raises(TypeError):
        get_distribution(3)


@pytest.mark.parametrize("bad, error", [
    ("np.random.uniform(0, 1)", TypeError),
    ({"parameters": [0, 1]}, ValueError),
    ({"distribution": "uniform", "parameters": "0, 1"}, TypeError),
    ({"distribution": "uniform", "parameters": {"bad": 1}}, TypeError),
])
def test_generate_value_invalid(bad, error):
    with pytest.raises(error):
        generate_value(bad)


def test_bernoulli_returns_bool():
    assert all(isinstance(pd_.bernoulli(0.5), bool) for _ in range(20))
    assert pd_.bernoulli(0.0) is False
    assert pd_.bernoulli(1.0) is True
