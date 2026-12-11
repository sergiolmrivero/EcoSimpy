#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Probability distributions of the stochastic variables (var_dist).

Each distribution is a function of this module, so a value is drawn without
evaluating code from scenarios.json. A distribution is described in the JSON
by its name and its parameters, by name (dict) or by position (list):

    "var_dist": {"distribution": "lognormal",
                 "parameters": {"mean": 1.608189, "sigma": 0.049969}}

    "var_dist": {"distribution": "lognormal", "parameters": [1.608189, 0.049969]}

    "var_dist": {"distribution": "bernoulli", "parameters": {"p": 0.08}}

The parameters have the names and defaults of numpy's np.random functions.
The draws use numpy's legacy global generator (np.random), as the eval of
"np.random.<distribution>(...)" strings did, so np.random.seed() keeps
making the runs reproducible.

generate_value(var_dist) draws one value; DISTRIBUTIONS maps each name to
its function.
"""

import numpy as np


# ----------------------------------------------------------- continuous
def normal(loc=0.0, scale=1.0):
    """Normal (Gaussian): loc mean, scale standard deviation."""
    return np.random.normal(loc, scale)


def uniform(low=0.0, high=1.0):
    """Uniform in [low, high)."""
    return np.random.uniform(low, high)


def lognormal(mean=0.0, sigma=1.0):
    """Log-normal: mean and sigma of the underlying normal."""
    return np.random.lognormal(mean, sigma)


def exponential(scale=1.0):
    """Exponential: scale is the mean (1/rate)."""
    return np.random.exponential(scale)


def beta(a, b):
    """Beta, in [0, 1]: a, b > 0."""
    return np.random.beta(a, b)


def gamma(shape, scale=1.0):
    """Gamma: shape k > 0, scale theta > 0; mean = shape * scale."""
    return np.random.gamma(shape, scale)


def triangular(left, mode, right):
    """Triangular in [left, right] with peak at mode."""
    return np.random.triangular(left, mode, right)


# ------------------------------------------------------------- discrete
def bernoulli(p=0.5):
    """True with probability p, False otherwise."""
    return bool(np.random.random() < p)


def binomial(n, p):
    """Successes in n trials with probability p."""
    return np.random.binomial(n, p)


def poisson(lam=1.0):
    """Poisson: lam is the expected number of events."""
    return np.random.poisson(lam)


def randint(low, high=None):
    """Integer in [low, high); with only low, in [0, low)."""
    return np.random.randint(low, high)


def choice(a, p=None):
    """One element of the list a, with probabilities p (sum 1)."""
    return np.random.choice(a, p=p)


def multinomial(n, pvals):
    """Counts of n trials in each category, with probabilities pvals.
    Returns a vector, one count per category."""
    return np.random.multinomial(n, pvals)


DISTRIBUTIONS = {
    'normal': normal,
    'uniform': uniform,
    'lognormal': lognormal,
    'exponential': exponential,
    'beta': beta,
    'gamma': gamma,
    'triangular': triangular,
    'bernoulli': bernoulli,
    'binomial': binomial,
    'poisson': poisson,
    'randint': randint,
    'choice': choice,
    'multinomial': multinomial,
}


def get_distribution(name):
    """The function of the distribution called name
    ("lognormal" or "np.random.lognormal")."""
    if not isinstance(name, str):
        raise TypeError(f"the distribution name must be a string, not {name!r}")
    key = name.strip().removeprefix('np.random.').lower()
    try:
        return DISTRIBUTIONS[key]
    except KeyError:
        raise ValueError(f"unknown distribution {name!r}; "
                         f"available: {', '.join(DISTRIBUTIONS)}") from None


def generate_value(var_dist):
    """Draw one value of the distribution described by var_dist, a dict
    {"distribution": name, "parameters": dict | list (optional)}."""
    if not isinstance(var_dist, dict):
        raise TypeError("the distribution description must be a dict "
                        "with 'distribution' and 'parameters'")
    if 'distribution' not in var_dist:
        raise ValueError("the distribution description has no 'distribution' key")
    function = get_distribution(var_dist['distribution'])
    parameters = var_dist.get('parameters')
    if parameters is None:
        return function()
    if isinstance(parameters, dict):
        return function(**parameters)
    if isinstance(parameters, (list, tuple)):
        return function(*parameters)
    raise TypeError("the 'parameters' of a distribution must be a dict or a list")
