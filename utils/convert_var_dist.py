#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Convert the var_dist expressions of a scenarios.json to the description
format of EcoSimpy.probDistributions.

    "var_dist": "np.random.lognormal(1.608189, 0.049969)"
 -> "var_dist": {"distribution": "lognormal",
                 "parameters": {"mean": 1.608189, "sigma": 0.049969}}

    "var_dist": "bool(np.random.random() < 0.08)"
 -> "var_dist": {"distribution": "bernoulli", "parameters": {"p": 0.08}}

Only calls np.random.<distribution>(<literal values>) of a distribution of
probDistributions, and bool(np.random.random() < p), are converted; they are
recognized by parsing, and only an expression of these forms is evaluated,
to verify the conversion.
Every conversion is verified: with the same seeds, the old expression and the
new description must give the same values, or the variable is left as it is.
Any other expression (e.g. "5 * np.random.uniform(0, 1)") is kept, and still
works, evaluated with eval as before.

Usage:
    utils/convert_var_dist.py scenarios.json               # report only
    utils/convert_var_dist.py scenarios.json -o new.json   # write new.json
    utils/convert_var_dist.py scenarios/*.json --in-place  # rewrite, keep .bak
"""

import argparse
import ast
import inspect
import json
import shutil
import sys
from pathlib import Path

import numpy as np

# in the repository, use its src/ (newer than an installed EcoSimpy)
_SRC = Path(__file__).resolve().parents[1] / 'src'
if (_SRC / 'EcoSimpy' / 'probDistributions.py').is_file():
    sys.path.insert(0, str(_SRC))
from EcoSimpy import probDistributions  # noqa: E402

VERIFY_SEEDS = range(5)


# ------------------------------------------------------------------ parsing
def _is_np_random(node, name=None):
    """node is np.random.<name> (any name when name is None)"""
    return (isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Attribute)
            and node.value.attr == 'random'
            and isinstance(node.value.value, ast.Name)
            and node.value.value.id == 'np'
            and (name is None or node.attr == name))


def _literal(node):
    """The value of a literal node (number, string, list, ...)"""
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError):
        raise ValueError(f'parameter {ast.unparse(node)!r} is not a literal value') from None


def _bernoulli(call):
    """bool(np.random.random() < p) -> {"p": p}, or None"""
    if not (isinstance(call.func, ast.Name) and call.func.id == 'bool'
            and len(call.args) == 1 and not call.keywords):
        return None
    compare = call.args[0]
    if not (isinstance(compare, ast.Compare) and len(compare.ops) == 1
            and isinstance(compare.ops[0], ast.Lt)):
        return None
    left = compare.left
    if not (isinstance(left, ast.Call) and _is_np_random(left.func, 'random')
            and not left.args and not left.keywords):
        return None
    return {'p': _literal(compare.comparators[0])}


def parse_expression(expression):
    """The description {"distribution", "parameters"} of an expression,
    or raises ValueError explaining why it cannot be converted."""
    try:
        call = ast.parse(expression.strip(), mode='eval').body
    except SyntaxError as error:
        raise ValueError(f'not a valid expression ({error.msg})') from None
    if not isinstance(call, ast.Call):
        raise ValueError('not a call of a distribution')
    bernoulli = _bernoulli(call)
    if bernoulli is not None:
        return {'distribution': 'bernoulli', 'parameters': bernoulli}
    if not _is_np_random(call.func):
        raise ValueError('not a call np.random.<distribution>(...)')
    name = call.func.attr
    if name not in probDistributions.DISTRIBUTIONS:
        raise ValueError(f'np.random.{name} is not in probDistributions')
    args = [_literal(arg) for arg in call.args]
    kwargs = {kw.arg: _literal(kw.value) for kw in call.keywords}
    if None in kwargs:
        raise ValueError('uses **kwargs')
    function = probDistributions.DISTRIBUTIONS[name]
    try:
        bound = inspect.signature(function).bind(*args, **kwargs)
    except TypeError as error:
        raise ValueError(f'parameters do not match {name}: {error}') from None
    return {'distribution': name, 'parameters': dict(bound.arguments)}


def same_draws(expression, description):
    """With the same seeds, expression (eval) and description give the same values"""
    namespace = {'__builtins__': {'bool': bool}, 'np': np}
    for seed in VERIFY_SEEDS:
        np.random.seed(seed)
        old = eval(expression, namespace)
        np.random.seed(seed)
        new = probDistributions.generate_value(description)
        if not np.array_equal(old, new) or type(old) is not type(new):
            return False
    return True


# --------------------------------------------------------------- converting
def convert(data, path=()):
    """Convert in place every stochastic var_dist string under data.
    Returns a list of (path, expression, description or None, reason)."""
    report = []
    if isinstance(data, dict):
        if data.get('var_type') == 'stochastic' and isinstance(data.get('var_dist'), str):
            expression = data['var_dist']
            try:
                description = parse_expression(expression)
                if not same_draws(expression, description):
                    raise ValueError('the new description does not give the same values')
            except Exception as error:
                report.append((path, expression, None, str(error)))
            else:
                data['var_dist'] = description
                report.append((path, expression, description, ''))
        for key, value in data.items():
            report += convert(value, path + (key,))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            report += convert(value, path + (index,))
    return report


def convert_file(source, target=None, backup=False):
    """Convert the file source; write it to target (None: only report)"""
    with open(source, encoding='utf-8') as f:
        data = json.load(f)
    report = convert(data)
    converted = sum(1 for _, _, description, _ in report if description)
    if target is not None and converted:
        if backup:
            shutil.copy2(source, str(source) + '.bak')
        with open(target, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write('\n')
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Convert the var_dist expressions of scenarios.json files '
                    'to {"distribution", "parameters"} descriptions.')
    parser.add_argument('files', nargs='+', type=Path, help='scenarios.json files')
    output = parser.add_mutually_exclusive_group()
    output.add_argument('-o', '--output', type=Path,
                        help='write the converted file here (one input file only)')
    output.add_argument('--in-place', action='store_true',
                        help='rewrite each file, keeping a copy <file>.bak')
    parser.add_argument('-q', '--quiet', action='store_true',
                        help='show only the totals and what was not converted')
    args = parser.parse_args(argv)
    if args.output and len(args.files) > 1:
        parser.error('-o/--output takes a single input file; use --in-place for several')

    failed = 0
    for source in args.files:
        target = args.output or (source if args.in_place else None)
        report = convert_file(source, target, backup=args.in_place)
        converted = [r for r in report if r[2]]
        kept = [r for r in report if not r[2]]
        failed += len(kept)
        print(f'{source}: {len(converted)} converted, {len(kept)} kept as expression')
        for path, expression, description, reason in report:
            where = '/'.join(str(p) for p in path)
            if description and not args.quiet:
                print(f'  ok    {where}: {expression}\n'
                      f'        -> {json.dumps(description, ensure_ascii=False)}')
            elif not description:
                print(f'  kept  {where}: {expression}\n        ({reason})')
        if target is not None and converted:
            print(f'  written to {target}' + (f' (backup {source}.bak)' if args.in_place else ''))
        elif target is None and converted:
            print('  nothing written: use -o <file> or --in-place')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
