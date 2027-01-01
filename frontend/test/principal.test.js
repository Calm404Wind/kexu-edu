import assert from 'node:assert/strict';
import test from 'node:test';
import { navigation, normalizeRoute, routeHash } from '../src/config/navigation.js';
import { presets, dateError, trendRows, percent, yuan } from '../src/views/principal/report.js';
import { add } from '../src/utils/date.js';

test('restricted director menu and date links for source checks', () => {
  const menus = role => navigation(role,true).pages;
  for (const role of ['director','admin']) {
    const context={role,menus:menus(role)};
    const range={start:'2026-12-01',end:'2026-12-29'};
    const view=normalizeRoute({page:'management/principal',tab:'growth',...range},context);
    assert.equal(view.page,'principal');
    assert.match(routeHash(view), /management\/principal\?tab=growth&start=2026-12-01&end=2026-12-29/);
    const source = normalizeRoute({page:'campaign',scope:'all',...range},context);
    assert.equal(source.scope,'all');
    assert.equal(source.start,range.start);
    const ledger=normalizeRoute({page:'finance-ledger',ledgerMonth:'2026-12'},context);
    assert.match(routeHash(ledger),/ledgerMonth=2026-12/);
  }
  for (const role of ['academic','teacher','mentor','reception','editor','finance','store']) {
    assert.equal(normalizeRoute({page:'management/principal'}, {role,menus:menus(role)}).page,'home');
  }
});

test('campus week boundaries, invalid dates and empty denominators', () => {
  const dates = presets('2027-01-01');
  assert.deepEqual(dates.find(([title])=>title==='本週').slice(1),['2026-12-28','2027-01-01']);
  assert.deepEqual(dates.find(([title])=>title==='上週').slice(1),['2026-12-21','2026-12-27']);
  assert.ok(dateError('2026-02-29','2026-12-31','2027-01-01'));
  assert.ok(dateError('2026-12-31','2026-12-30','2027-01-01'));
  assert.ok(dateError('2027-01-01','2027-02-01','2027-01-01'));
  assert.equal(dateError('2024-02-29','2024-03-02','2027-01-01'),'');
  assert.equal(percent(0,0),'—');
  assert.equal(percent(0,4),'0.0%');
  assert.equal(yuan(-5709),'-57.09');
});

test('daily series stay aligned across partial weeks, month ends and negative receipts', () => {
  for(const [days,by] of [[14,'日'],[66,'週'],[367,'月'],[1100,'年']]){
    const admissions=Array.from({length:days},(_,i)=>({day:add('2025-12-31',i), count:1,signed:2,enrolled:1}));
    const finance=admissions.map(({day})=>({day,received:5,refunded:7,net:-2}));
    const series=trendRows({period:{days},admissions:{daily:admissions},finance:{daily:finance}});
    assert.equal(series.by,by);
    assert.equal(series.rows[0].start,'2025-12-31');
    assert.equal(series.rows.at(-1).end,admissions.at(-1).day);
    assert.equal(series.rows.reduce((sum,r)=>sum+r.net,0),-2*days);
    assert.equal(series.rows.reduce((sum,r)=>sum+r.count,0),days);
  }
});
