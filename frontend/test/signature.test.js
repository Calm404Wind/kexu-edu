import assert from 'node:assert/strict';
import test from 'node:test';
import { fitInk, inkPoint } from '../src/utils/signature.js';

const wide = { width: 1600, height: 400 };
const turned = { left: 30, top: 15, width: 200, height: 800 };

test('a clockwise quarter turn preserves the same pen path and writing direction', () => {
  const normal = { left: 10, top: 25, width: 800, height: 200 };
  for (const [x, y] of [
    [0, 0],
    [0.25, 0.75],
    [1, 0.75],
    [1, 1],
  ]) {
    const upright = inkPoint({ clientX: 10 + 800 * x, clientY: 25 + 200 * y }, normal, wide, false);
    const rotated = inkPoint({ clientX: 230 - 200 * y, clientY: 15 + 800 * x }, turned, wide, true);
    assert.deepEqual(upright, [wide.width * x, wide.height * y]);
    assert.deepEqual(rotated, upright);
  }
});

test('a captured pointer outside the rotated paper stays on its nearest edge', () => {
  assert.deepEqual(inkPoint({ clientX: 10, clientY: 820 }, turned, wide, true), [1600, 400]);
  assert.deepEqual(inkPoint({ clientX: 235, clientY: 0 }, turned, wide, true), [0, 0]);
});

test('switching between a narrow and a wide pad never clips or progressively shrinks a signature', () => {
  const narrow = { width: 600, height: 380 };
  const strokes = [
    [
      [50, 50],
      [800, 50],
      [800, 200],
    ],
    [
      [1550, 350],
      [1550, 70],
    ],
  ];
  const original = structuredClone(strokes);
  let scale = wide.height;
  for (let i = 0; i < 10; i++) {
    scale = fitInk(strokes, wide, narrow.width, narrow.height, scale);
    for (const [x, y] of strokes.flat()) {
      assert.ok(x >= 0 && x <= narrow.width && y >= 0 && y <= narrow.height);
    }
    scale = fitInk(strokes, narrow, wide.width, wide.height, scale);
  }
  assert.deepEqual(
    strokes.map((line) => line.map((point) => point.map(Math.round))),
    original,
  );
});
