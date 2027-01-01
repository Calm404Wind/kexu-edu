import test from 'node:test';
import assert from 'node:assert/strict';
import { guess, guessHeader, parseClipboard, columnName } from '../src/views/forms/sheet.js';
import { net, differences, suggestedPay } from '../src/views/payroll/payrollMath.js';

test('old headers, repeated columns and pasted table text', () => {
  const fields = [
    { key: 'teacher', title: '教師', aliases: ['姓名'] },
    { key: 'pay', title: '課酬', aliases: ['课时费'] },
  ];
  const rows = [['測試工資'], [], [' 姓名*', '课 时 费（元）']];
  assert.equal(guessHeader(rows, fields), 3);
  assert.deepEqual(guess(rows[2], fields), { teacher: 0, pay: 1 });
  assert.equal(columnName(26), 'AA');
  assert.deepEqual(parseClipboard('林老師\t"測試\n備註"\t300\r\n周老師\t\t150\r\n'),
    [['林老師','測試\n備註','300'],['周老師','','150']]);
  assert.throws(()=>parseClipboard('"欄位未結束'));
});

test('draft reconciliation and exact amounts', () => {
  const row={base:'3500',pay:'300',qty:'2',bonus:'200',allowance:'150',deduction:'50',expected:'4100'};
  assert.equal(net(row),'4100.00');
  assert.deepEqual(differences(row,{qty:'2.000',pay:'300.00'}),[]);
  assert.equal(net({...row,adjustment:'-0.10'}),'4099.90');
  assert.deepEqual(differences({...row,expected:'4000'},{qty:'2',pay:'300'}),['實發差額 +100.00']);
  assert.equal(suggestedPay('1.005','5'),'5.03');
  assert.equal(suggestedPay('1.0001','5'),'');
});
