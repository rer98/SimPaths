"""(C) Copyright 2026, by Ross Richardson
Offline UK Visualiser release checks for public SingleRun and MultiRun fixtures.
@author ross richardson
"""
import argparse
from collections import Counter, defaultdict
import csv
from difflib import get_close_matches
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

# Reviewed against the 2019–2020 public UK training run, seed 606, ab1c337.
# Keep independent of the candidate calculator and the candidate's catalogue.
BREAKDOWNS = {'Overall', 'Age', 'Gender', 'Region', 'Disability Status', 'Ethnicity', 'Income Quintile'}
CATEGORICAL = {
    'Disability Status', 'Employment status', 'Ethnicity', 'Financial distress flag',
    'Highest Level of Education', 'Income Quintile', 'Partnership status', 'Provided care',
    'Self-Rated Health', 'Universal Credit Benefits Flag',
}
INCOMES = {
    'Amount of benefits received per month', 'Capital Income', 'Equivalised yearly disposable income',
    'Gross personal employment income', 'Personal private pension income',
}
PENSION = 'Gross private pension income'
MEANS = INCOMES | {
    'Hourly earnings', 'Hours worked', 'Life Satisfaction Score', 'Mental Component Summary (MCS)',
    'Physical Component Summary (PCS)', 'Population size', 'Psychological distress score',
    'Subjective wellbeing (GHQ)',
}
EXPECTED = (
    {(v, 'levels', s) for v in CATEGORICAL | MEANS | {PENSION} for s in BREAKDOWNS - {v}}
    | {(v, 'income_bin', s) for v in INCOMES for s in BREAKDOWNS}
    | {('Hourly earnings', 'wage_bin', s) for s in BREAKDOWNS}
    | {('Age', 'pyramid_bin', 'Gender'), (PENSION, 'income_bin', 'Overall')}
)
UK_DECEMBER = EXPECTED | {(PENSION, "income_bin", strat) for strat in BREAKDOWNS}
REQUIRED = (CATEGORICAL | MEANS | BREAKDOWNS | {PENSION}) - {'Overall', 'Population size'}
# These fields must be on the person side of the join (parseCore PERSON_ONLY_KEYS).
PERSON_ONLY = {
    'Age', 'Gender', 'Ethnicity', 'Disability Status', 'Partnership status', 'Employment status',
    'Hours worked', 'Hourly earnings', 'Universal Credit Benefits Flag', 'Highest Level of Education',
    'Psychological distress score', 'Mental Component Summary (MCS)', 'Physical Component Summary (PCS)',
    'Life Satisfaction Score', 'Subjective wellbeing (GHQ)', 'Self-Rated Health',
}


def contract(calculator, node):
    """Read the exports of the already verified release build, including aliases."""
    js = """const c=require(process.argv[1]);
    console.log(JSON.stringify([c.COLUMN_MAP, c.MIN_RUN_SAMPLE]));"""
    raw = subprocess.check_output([node, '-e', js, calculator.resolve(strict=True)], timeout=30)
    columns, minimum = json.loads(raw)
    if not isinstance(columns, dict) or not columns or type(minimum) != int or minimum < 1:
        raise ValueError('Missing COLUMN_MAP or MIN_RUN_SAMPLE in calculator')
    return columns, minimum


def read_csv(path, years):
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f, strict=True)
        header = next(reader, [])
        if not header or len(header) != len(set(header)):
            raise ValueError(f'{path.name}: empty or duplicate headers')
        def position(*names):
            for name in names:
                if name in header:
                    return header.index(name)
            raise ValueError(f'{path.name}: missing {names[0]}')
        time = position('time', 'Time', 'Year')
        unit = position('idBu', 'idbu', 'id_BenefitUnit')
        weight = position('wgt', 'Wgt') if path.name == 'Person.csv' else None
        totals = Counter()
        for row in reader:
            if not row:
                continue
            if len(row) != len(header) or not row[unit]:
                raise ValueError(f'{path.name}: malformed row {reader.line_num}')
            year = float(row[time])
            value = float(row[weight]) if weight is not None else 1
            if not math.isfinite(value) or value <= 0 or year not in years:
                raise ValueError(f'{path.name}: invalid weight or year at row {reader.line_num}')
            totals[int(year)] += value
        if totals.keys() != years:
            raise ValueError(f'{path.name}: incomplete export years')
    return set(header), totals


def check_headers(person, benefit, columns, errors):
    for label in sorted(REQUIRED):
        names = sorted(k for k, v in columns.items() if v == label)
        available = person if label in PERSON_ONLY else person | benefit
        if available.isdisjoint(names):
            candidates = sorted(available - columns.keys())
            similar = sorted({match for name in names for match in
                              get_close_matches(name, candidates, n=1, cutoff=0.5)})
            if not names:
                errors.append(f'{label}: absent from COLUMN_MAP')
                continue
            reason = 'missing ' + ' or '.join(names)
            where = 'Person.csv' if label in PERSON_ONLY else 'Person.csv or BenefitUnit.csv'
            hint = f' (check {", ".join(similar)})' if similar else ''
            errors.append(f'{label}: {reason} in {where}{hint}')


def view(row):
    metric = row['metric_type']
    return row['variable'], 'levels' if metric in ('mean', 'share') else metric, row['stratifier']


def compare(actual, errors, warnings, expected=EXPECTED):
    for missing in sorted(expected - actual):
        errors.append('missing view ' + ' / '.join(missing))
    for extra in sorted(actual - expected):
        warnings.append('new view ' + ' / '.join(extra))


def check_year(rows, population, repetitions, minimum, errors, warnings, *, december=False):
    expected = UK_DECEMBER if december else EXPECTED
    actual = {view(r) for r in rows}
    compare(actual, errors, warnings, expected)
    groups = defaultdict(dict)
    usable = set()
    for row in rows:
        var, metric, strat = row['variable'], row['metric_type'], row['stratifier']
        key = var, metric, strat, row['stratifier_value']
        category, value = row['variable_value'], row['mean_value']
        if category in groups[key]:
            errors.append(f'duplicate data for {key} / {category}')
        groups[key][category] = value
        if (type(row['n_runs']) != int or type(row['min_sample']) != int
                or not 1 <= row['n_runs'] <= repetitions or row['min_sample'] < 0):
            errors.append(f'invalid sample for {key}')
        suppressed = row['min_sample'] < minimum or row['n_runs'] < repetitions
        if suppressed:
            if value is not None:
                errors.append(f'expected suppressed value for {key}')
        elif type(value) not in (int, float) or not math.isfinite(value):
            errors.append(f'invalid or absent mean for {key}')
        elif metric == 'share' and not 0 <= value <= 1:
            errors.append(f'invalid share for {key}')
        elif category != 'Missing':
            usable.add(view(row))
    for key in sorted((actual & expected) - usable):
        if december or key[0] != PENSION:
            errors.append('no usable values for ' + ' / '.join(key))

    def overall(var, metric):
        return groups.get((var, metric, 'Overall', 'Overall'), {})

    for var in sorted(MEANS):
        if not any(x is not None for x in overall(var, 'mean').values()):
            errors.append(f'{var}: no usable overall mean')
    # The training fixture has a yPensYear header but only nulls. Do not
    # count an all-Missing distribution as proof of pension data availability.
    if not any(x is not None for x in overall(PENSION, 'mean').values()):
        if december:
            errors.append(f'{PENSION}: no usable December UK overall mean')
        else:
            warnings.append(f'{PENSION}: no usable overall mean (also missing in training reference)')
    for var in sorted(CATEGORICAL):
        values = overall(var, 'share')
        if var == 'Income Quintile' and any(values.get('Q'+str(i)) is None for i in range(1, 6)):
            errors.append('Income Quintile: expected Q1 through Q5')
        if values and None not in values.values() and not math.isclose(sum(values.values()), 1, abs_tol=1e-7):
            errors.append(f'{var}: shares do not sum to 100%')
    for strat in ('Overall', 'Age', 'Gender', 'Income Quintile'):
        counts = [x for (v, m, s, _), values in groups.items()
                  if (v, m, s) == ('Population size', 'mean', strat) for x in values.values()]
        if not counts or None in counts or not math.isclose(sum(counts), population, abs_tol=1e-6):
            errors.append(f'Population size / {strat}: does not reconcile with Person.csv')
    return actual


def configurations(publication):
    """Keep comparisons separate so a good baseline cannot hide a missing scenario view."""
    configs, data = publication['configurations'], publication['data']
    ids = [c['id'] for c in configs]
    if not ids or len(set(ids)) != len(ids) or [c['role'] for c in configs] != (
            ['Baseline'] + ['Scenario'] * (len(ids) - 1)):
        raise ValueError('Invalid configuration list')
    if publication['format'] == 'simpaths.visualiser.v2':
        if [s['configuration'] for s in data['series']] != ids:
            raise ValueError('Unmatched configuration series')
        groups = [s['rows'] for s in data['series']]
    elif publication['format'] == 'simpaths.visualiser.v1' and len(ids) <= 2:
        groups = [[r for r in data['rows'] if r['scenario'] == c['role'].lower()] for c in configs]
        if sum(map(len, groups)) != len(data['rows']):
            raise ValueError('Unknown scenario')
    else:
        raise ValueError('Unsupported publication format')
    for config, rows in zip(configs, groups):
        if not rows or not config['runs'] or any(r['scenario'] != config['role'].lower() for r in rows):
            raise ValueError('Empty configuration or inconsistent scenario role')
        yield config, rows


def audit(publication, catalogue, directories, start, end, columns, minimum, *, december=False):
    expected = UK_DECEMBER if december else EXPECTED
    if start >= end:
        raise ValueError('Expected at least one year after initialisation')
    years = set(range(start, end + 1))
    groups = list(configurations(publication))
    if len(directories) != sum(len(c['runs']) for c, _ in groups):
        raise ValueError('Supply a CSV directory for each run in publication order')
    if [c['id'] for c in catalogue['configurations']] != [c['id'] for c, _ in groups]:
        raise ValueError('Catalogue configuration IDs differ from publication')
    errors, warnings = [], []
    observed = Counter()
    paths = iter(directories)
    for config, rows in groups:
        totals = Counter()
        runs = config['runs']
        for run in runs:
            folder = next(paths)
            person, population = read_csv(folder / 'Person.csv', years)
            benefit, _ = read_csv(folder / 'BenefitUnit.csv', years)
            issues = []
            check_headers(person, benefit, columns, issues)
            metadata = {'time', 'Time', 'Year', 'idBu', 'idbu', 'id_BenefitUnit', 'wgt', 'Wgt'}
            unused = (person | benefit) - metadata - columns.keys()
            print(f"INFO {config['id']} seed {run['seed']}: {len(unused)} other CSV columns outside COLUMN_MAP")
            errors.extend(f"{config['id']} seed {run['seed']}: {s}" for s in issues)
            totals.update(population)
        by_year = defaultdict(list)
        for row in rows:
            year = row['year']
            if type(year) is not int or not start < year <= end:
                raise ValueError('Unexpected result year')
            by_year[year].append(row)
            observed[view(row)] += 1
        for year in range(start + 1, end + 1):
            prefix = f"{config['id']} {year}"
            if not by_year[year]:
                errors.append(f'{prefix}: no results')
                continue
            issues, notes = [], []
            actual = check_year(by_year[year], totals[year] / len(runs), len(runs), minimum, issues, notes, december=december)
            print(f'{prefix}: {len({v[0] for v in actual})} variables, {len(actual)} views, '
                  f'{len(expected - actual)} missing, {len(actual - expected)} new')
            errors.extend(f'{prefix}: {s}' for s in issues)
            warnings.extend(f'{prefix}: {s}' for s in notes)
    indexed = {}
    for variable in catalogue['variables']:
        for item in variable['views']:
            key = variable['name'], item['kind'], item['stratifier']
            if key in indexed or item['rows'] <= 0:
                raise ValueError(f'Duplicate or empty catalogue view {key}')
            indexed[key] = item['rows']
    for key in sorted(observed.keys() | indexed.keys()):
        if observed[key] != indexed.get(key):
            errors.append(f'catalogue mismatch {key}: {observed[key]} result rows, {indexed.get(key)} indexed')
    return errors, warnings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--calculator', required=True, type=Path, help='Verified local calculation.cjs')
    parser.add_argument('--uk-december-2026', action='store_true',
                        help='Require the six extra pension distributions and usable pension values')
    parser.add_argument('--node', default='node')
    parser.add_argument('--publication', required=True, type=Path, help='published.json')
    parser.add_argument('--index', required=True, type=Path, help='Chart sections index.json')
    parser.add_argument('--start', type=int, required=True)
    parser.add_argument('--end', type=int, required=True)
    parser.add_argument('csv', nargs='+', type=Path, help='One public CSV directory per run in configuration order')
    args = parser.parse_args()
    try:
        columns, minimum = contract(args.calculator, args.node)
        raw = args.publication.read_bytes()
        index = json.loads(args.index.read_bytes())
        catalogue = index['catalogue']
        digest = hashlib.sha256(raw).hexdigest()
        if digest != index['publication'] or digest != catalogue['publication']:
            raise ValueError('Index does not match published.json')
        publication = json.loads(raw)
        json.dumps(publication, allow_nan=False)  # Also reject non-finite confidence bounds and deltas.
        errors, warnings = audit(publication, catalogue, args.csv, args.start, args.end, columns, minimum, december=args.uk_december_2026)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, csv.Error) as exc:
        print(f'Cannot check Visualiser release: {exc}', file=sys.stderr)
        return 2
    for message in warnings:
        print('REVIEW', message)
    for message in errors:
        print('FAIL', message)
    print('FAIL' if errors else 'PASS', f'(errors: {len(errors)}, review items: {len(warnings)})')
    return int(bool(errors))


if __name__ == '__main__':
    sys.exit(main())
