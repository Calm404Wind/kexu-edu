import test from 'node:test';
import assert from 'node:assert/strict';
import { shortcuts } from '../src/views/portal/shortcuts.js';

const catalog = [{key:'rooms'}, {key:'tool-calendar'}, {key:'tool-community',available:false}];

test('saved shortcuts retain order but never expose removed roles or disconnected tools', () => {
  const list = shortcuts('editor', ['tool-calendar','admin','tool-community'], catalog.slice(1));
  assert.deepEqual(list,[catalog[1]]);
  assert.deepEqual(shortcuts('store',['finance-ledger','admin'],catalog.slice(0,1)),[catalog[0]]);
});

test('a deliberately empty list is distinct from reset to the current role defaults', () => {
  assert.deepEqual(shortcuts('store',[],catalog),[]);
  assert.deepEqual(shortcuts('store',null,catalog),[catalog[0]]);
  assert.deepEqual(shortcuts('editor',null,catalog.slice(1)),[catalog[1]]);
});
