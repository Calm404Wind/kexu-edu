import test from 'node:test';
import assert from 'node:assert/strict';
import { customValues, inCatalog, isLow, itemSheet, stockStatus } from '../src/views/warehouse/stock.js';
import { navigation, normalizeRoute, roles, readHash, routeHash } from '../src/config/navigation.js';

const item = {id:1,code:'JC-01',kind:'book',title:'數學',edition:'秋季',minimum:8,quantity:7,loaned:0,
  archived:false,unit:'本',room:'',subject:'數學',location:'主庫',note:'',extra:{批次:'試用A'}};
const stock = [item,{...item,id:2,archived:true,quantity:0},{...item,id:3,kind:'device',code:'EQ-3',
  title:'麥克風',minimum:0,quantity:0,loaned:1,room:'301',extra:{配件:'電池'}}];
const filter = opts => inCatalog(stock,{tab:'catalog',search:'',archived:false,...opts}).map(x=>x.id);

test('catalog filters keep archived entries separate and include room and custom metadata',()=>{
  assert.deepEqual(filter({}),[1,3]);
  assert.deepEqual(filter({search:'試用a'}),[1]);
  assert.deepEqual(filter({tab:'low'}),[1]);
  assert.deepEqual(filter({tab:'devices',room:'301'}),[3]);
  assert.deepEqual(filter({tab:'devices',room:'302'}),[]);
  assert.deepEqual(filter({archived:true}),[2]);
  assert.equal(isLow(stock[1]),false);
  assert.equal(isLow({...item,quantity:8}),false);
  assert.equal(stockStatus(stock[2]),'借出中');
});

test('expandable fields reject silent overwrites and retain each field in the CSV',()=>{
  assert.throws(()=>customValues([{key:'批次',value:'1'},{key:' 批次 ',value:'2'}]));
  assert.throws(()=>customValues([{key:'',value:'未命名'}]));
  assert.equal(customValues([{key:'備品',value:false}]).備品,false);
  const sheet = itemSheet(stock);
  assert.deepEqual(sheet[0].slice(-2),['自訂·批次','自訂·配件']);
  assert.deepEqual(sheet[1].slice(-2),['試用A','']);
  assert.deepEqual(sheet[3].slice(-2),['','電池']);
});

test('staff, assigned teachers and office roles only see their authorised resources',()=>{
  for (const role of Object.keys(roles)) {
    const ctx={role,official:true,menus:navigation(role,true).pages};
    const manager = ['admin','store','academic','director'].includes(role);
    const reader = manager || ['teacher','mentor'].includes(role);
    const r = normalizeRoute({page:'resources/warehouse',tab:'dispatch',itemId:'4',className:'A'},ctx);
    assert.equal(r.page,manager?'warehouse':'home');
    assert.equal(r.itemId,manager?4:null);
    assert.equal(r.className,manager?'A':'');
    assert.equal(normalizeRoute({page:'resources/library'},ctx).page,reader?'library':'home');
  }
});
test('class dispatch and room filters survive reload without leaking into unrelated views',t=>{
  const ctx={role:'store',menus:navigation('store',false).pages};
  globalThis.window={location:{hash:''}};
  t.after(()=>{delete globalThis.window;});
  for(const tab of ['dispatch','devices','catalog','ledger','loans','low']){
    const r=normalizeRoute({page:'warehouse',tab,itemId:7,className:'中考 A + B',room:'301 教室'},ctx);
    assert.equal(r.className,tab==='dispatch'?'中考 A + B':'');
    assert.equal(r.room,tab==='devices'?'301 教室':'');
    window.location.hash=routeHash(r);
    assert.deepEqual(readHash(ctx),r);
  }
});
