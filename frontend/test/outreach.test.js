import test from 'node:test';
import assert from 'node:assert/strict';
import { dimensions, rate, reportSheet, taggedLink } from '../src/views/outreach/campaign.js';

const origin = 'http://127.0.0.1:8793';
const form = {landing:'consult',source:'xhs',program:'junior',campaign:' 春季 招生 ',content:'筆記01-A_b.2'};
const counts = {count:6,followed:4,visited:2,signed:3,direct:1,enrolled:1,closed:2};
const row = {...counts,label:'筆記01',source:'小紅書',campaign:'春季',content:'筆記01'};

test('Both landing pages keep the same campaign and class in the link and QR code', () => {
  for (const landing of ['home','consult']) {
    const link = taggedLink(origin,{...form,landing});
    const url = new URL(link.url);
    assert.equal(url.origin,origin);
    assert.equal(url.pathname,landing==='home'?'/family/':'/family/consult.html');
    const tags = {class:'junior',utm_source:'xhs',utm_campaign:'春季 招生',utm_content:'筆記01-A_b.2'};
    assert.deepEqual(Object.fromEntries(url.searchParams),tags);
    const qr = new URL(link.qr,origin);
    assert.equal(qr.origin,origin);
    assert.equal(qr.pathname,'/api/outreach/qr');
    assert.deepEqual(Object.fromEntries(qr.searchParams),{...tags,landing});
  }
});

test('Only valid and nonblank optional tags appear in campaign URLs', () => {
  const make = changes=>taggedLink(origin,{...form,...changes});
  assert.equal(make({content:' ',campaign:''}).url,origin+'/family/consult.html?class=junior&utm_source=xhs');
  assert.ok(make({content:'稿'.repeat(64)}));
  for(const changes of [
    {landing:'//example.org'},{source:''},{program:''},{content:'a&b'},{campaign:'√'},{campaign:'春'.repeat(65)},
    {campaign:'聯絡 123_456 7890'},{content:'1234567890'},{campaign:'www.example'},{content:'example.COM'},
  ]) {
    assert.equal(make(changes),null);
  }
});

test('Campaign and content labels keep their parent dimensions', () => {
  assert.deepEqual(dimensions({...row,label:'小紅書'},'source'),['小紅書']);
  assert.deepEqual(dimensions(row,'campaign'),['小紅書','春季']);
  assert.deepEqual(dimensions(row,'content'),['小紅書','春季','筆記01']);
  assert.deepEqual(dimensions({...row,campaign:'',content:'',label:'未標記'},'content'),['小紅書','未標記','未標記']);
});

test('Export includes direct signatures without inflating visits and uses first inquiries for rates', () => {
  assert.equal(rate(0,0),'—');
  const sheet = reportSheet([row],'content',counts);
  assert.deepEqual(sheet[0].slice(0,3),['首次渠道','活動','稿件']);
  assert.deepEqual(sheet[1],['小紅書','春季','筆記01',6,4,2,3,1,1,2,'33.3%','50.0%','16.7%']);
  assert.deepEqual(sheet[2],['合計','','',...sheet[1].slice(3)]);
  for(const key of ['source','campaign','content','program','week']) {
    const rows = reportSheet([row],key,counts);
    assert.ok(rows.every(r=>r.length===rows[0].length));
  }
});
