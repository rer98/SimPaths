// (C) Copyright 2026, by Ross Richardson
// Compare the previous and December UK benefit unit headings in the pinned calculator.
// @author ross richardson
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {resolve} from 'node:path';
const {processRunTexts}=createRequire(import.meta.url)(resolve(process.argv[2], 'calculation.cjs'));
const people = 'time,id_Person,idBu,wgt,demAge,demMaleFlag\n' +
  '2021,1,5,1,40,true\n2022,1,5,1,41,true\n';
function metrics(q,p) {
    const units = 'time,id_BenefitUnit,' + q + ',' + p + '\n' +
        '2021,5,Q1,500\n2022,5,Q2,1700\n';
    return processRunTexts(people, units, 'baseline', 606);
}
const original=metrics('yHhQuintilesMonthC5','yPensYear');
const current=metrics('yBuQuintilesMonthC5','yPensionAnnual');
assert.deepEqual(current,original);
for (const [year, amount, quintile] of [[2021,500,'Q1'],[2022,1700,'Q2']]) {
    const rows = current.filter(r => r.year===year && r.stratifier==='Overall');
    assert.equal(rows.find(r => r.variable==='Gross private pension income' &&
        r.metric_type==='mean')?.metric_value,amount);
    assert.equal(rows.find(r => r.variable==='Income Quintile' &&
        r.variable_value===quintile && r.metric_type==='share')?.metric_value,1);
}
console.log('PASS both UK column conventions, annual pensions and income quintiles');
