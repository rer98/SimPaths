"""(C) Copyright 2026, by Ross Richardson
Regression tests for offline Visualiser release qualification with fictional inputs.
@author ross richardson
"""
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest

from deploy.acceptance import visualiser_coverage as check


def fixture(expected=check.EXPECTED):
    rows = []
    for variable, kind, breakdown in sorted(expected):
        category = variable in check.CATEGORICAL
        metric = ('share' if category else 'mean') if kind == 'levels' else kind
        categories = ['Q1', 'Q2', 'Q3', 'Q4', 'Q5'] if variable == 'Income Quintile' else ['Value']
        for label in categories:
            rows.append(dict(variable=variable, metric_type=metric, stratifier=breakdown,
                             variable_value=label, stratifier_value=breakdown, year=2022,
                             scenario='baseline', n_runs=1, min_sample=25,
                             mean_value=125 if variable == 'Population size' else 1/len(categories)))
    return rows


def catalogue(configs, rows):
    views = defaultdict(list)
    for (var, kind, strat), count in Counter(map(check.view, rows)).items():
        views[var].append(dict(kind=kind, stratifier=strat, rows=count))
    return dict(configurations=configs, variables=[dict(name=k, views=v) for k, v in views.items()])


class ReleaseChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.columns = {name: name for name in check.REQUIRED}
        del self.columns['Income Quintile']
        self.columns['yHhQuintilesMonthC5'] = 'Income Quintile'
        self.person = set(self.columns) - {'yHhQuintilesMonthC5'}
        (self.path/'Person.csv').write_text('time,idBu,wgt,' + ','.join(self.person) + '\n' +
            ''.join(f'{year},1,125' + ',1'*len(self.person) + '\n' for year in (2021, 2022)))
        (self.path/'BenefitUnit.csv').write_text(
            'time,id_BenefitUnit,yHhQuintilesMonthC5\n2021,1,Q1\n2022,1,Q1\n')
        self.rows = fixture()
        self.configs = [dict(id='one', role='Baseline', runs=[dict(seed='606')])]
        self.public = dict(format='simpaths.visualiser.v1', configurations=self.configs,
                           data=dict(rows=self.rows))

    def audit(self, index=None, *, december=False):
        index = index or catalogue(self.configs, self.rows)
        with redirect_stdout(StringIO()):
            return check.audit(self.public, index, [self.path]*len(self.configs), 2021, 2022, self.columns, 20, december=december)

    def test_complete(self):
        self.assertEqual(len(check.EXPECTED), 209)
        self.assertEqual(len({v for v, _, _ in check.EXPECTED}), 25)
        self.assertEqual(self.audit(), ([], []))

    def test_december_pension_breakdowns_and_usable_values(self):
        self.assertEqual(len(check.UK_DECEMBER), 215)
        errors, _ = self.audit(december=True)
        self.assertEqual(sum('missing view' in e for e in errors), 6)
        self.rows[:] = fixture(check.UK_DECEMBER)
        self.assertEqual(self.audit(december=True), ([], []))
        for row in self.rows:
            if row['variable'] == check.PENSION:
                row.update(min_sample=1, mean_value=None)
        errors, _ = self.audit(december=True)
        self.assertTrue(any('no usable December UK overall mean' in e for e in errors))

    def test_renamed_and_optional_columns(self):
        errors = []
        check.check_headers(self.person, {'yBuQuintilesMonthC5'}, self.columns, errors)
        self.assertEqual(len(errors), 1)
        self.assertIn('yHhQuintilesMonthC5', errors[0])
        self.assertIn('yBuQuintilesMonthC5', errors[0])
        self.columns.update(yBuQuintilesMonthC5='Income Quintile', extra='Optional field')
        errors = []
        check.check_headers(self.person, {'yBuQuintilesMonthC5'}, self.columns, errors)
        self.assertFalse(errors)

    def test_person_only(self):
        errors = []
        check.check_headers(self.person - {'Gender'}, {'Gender', 'yHhQuintilesMonthC5'}, self.columns, errors)
        self.assertIn('Person.csv', errors[0])

    def test_correct_count_wrong_views(self):
        for row in self.rows:
            if row['variable'] == 'Income Quintile':
                row['variable'] = 'Replacement'
            if row['stratifier'] == 'Income Quintile':
                row['stratifier'] = 'Replacement'
        errors, warnings = self.audit()
        self.assertEqual(sum('missing view' in e for e in errors), 35)
        self.assertEqual(sum('new view' in w for w in warnings), 35)

    def test_matching_catalogue_cannot_mask_incomplete_scenario(self):
        other = [dict(r, scenario='scenario') for r in self.rows if 'Income Quintile' not in check.view(r)]
        self.configs.append(dict(id='two', role='Scenario', runs=[dict(seed='606')]))
        index = catalogue(self.configs, self.rows + other)
        for version, data in [('v1', dict(rows=self.rows + other)),
                              ('v2', dict(series=[dict(configuration='one', rows=self.rows),
                                                  dict(configuration='two', rows=other)]))]:
            self.public.update(format='simpaths.visualiser.'+version, data=data)
            errors, _ = self.audit(index)
            self.assertEqual(sum('two 2022: missing view' in e for e in errors), 35)
            self.assertFalse(any('one 2022' in e for e in errors))

    def test_catalogue_loss(self):
        index = catalogue(self.configs, self.rows)
        index['variables'].pop()
        self.assertIn('catalogue mismatch', self.audit(index)[0][0])

    def test_suppression_and_invalid_values(self):
        # Suppression of a small cell must leave the other cells in this view usable.
        self.rows.append(dict(self.rows[0], variable_value='Other age'))
        self.rows[0].update(min_sample=19, mean_value=None)
        self.assertFalse(self.audit()[0])
        self.rows[0].update(mean_value=1)
        self.assertIn('suppressed', self.audit()[0][0])
        self.rows[0].update(min_sample=20, mean_value=None)
        self.assertIn('absent mean', self.audit()[0][0])
        self.rows[0].update(mean_value=float('inf'))
        self.assertIn('invalid', self.audit()[0][0])

    def test_population_categories_and_shares(self):
        for r in self.rows:
            if r['variable'] == 'Population size' and r['stratifier'] == 'Gender':
                r['mean_value'] -= 1
            if r['variable'] == 'Income Quintile' and r['variable_value'] == 'Q5':
                r.update(variable_value='Missing', mean_value=0.1)
        errors, _ = self.audit()
        for issue in ('Q1 through Q5', '100%', 'reconcile'):
            self.assertTrue(any(issue in e for e in errors))

    def test_no_usable_breakdown(self):
        for row in self.rows:
            if check.view(row) == ('Hourly earnings', 'levels', 'Income Quintile'):
                row.update(variable_value='Missing', metric_type='share', mean_value=1)
        self.assertTrue(any('no usable values' in e for e in self.audit()[0]))

    def test_new_view_and_empty_training_pension_require_review(self):
        self.rows.append(dict(self.rows[0], variable='Future measure'))
        for row in self.rows:
            if row['variable'] == check.PENSION:
                row.update(variable_value='Missing', mean_value=1)
                if row['metric_type'] == 'mean':
                    row['metric_type'] = 'share'
        errors, warnings = self.audit()
        self.assertFalse(errors)
        self.assertEqual(len(warnings), 2)

    def test_incomplete_export(self):
        with self.assertRaisesRegex(ValueError, 'incomplete export'):
            check.read_csv(self.path/'Person.csv', {2021, 2022, 2023})


if __name__ == '__main__':
    unittest.main()
