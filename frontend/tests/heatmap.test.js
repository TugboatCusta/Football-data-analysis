import assert from "node:assert/strict";
import test from "node:test";
import { COLS, ROWS, colour, countCells, smooth, thirds } from "../src/helpers/heatmap.js";

test("thirds follow the attacking direction and always add up to 100", () => {
  assert.deepEqual(thirds([0, 8, 16]), [34, 33, 33]);
  assert.deepEqual(thirds([23, 23, 23, 0]), [25, 0, 75]);
  assert.deepEqual(thirds([]), [0, 0, 0]);
  for (let n = 1; n < 60; n++) {
    const cells = Array.from({ length: n }, (_, i) => (i * 37) % (COLS * ROWS));
    assert.equal(thirds(cells).reduce((a, b) => a + b), 100);
  }
});

test("the brightest spot is where the actions were", () => {
  const cell = 5 * COLS + 20;
  const map = smooth(countCells([cell, cell, cell, 0]), 48, 32);
  const top = map.indexOf(Math.max(...map));
  assert.equal(map[top], 1);
  assert.equal(Math.floor(top % 48 / 2), 20);
  assert.equal(Math.floor(Math.floor(top / 48) / 2), 5);
  assert.ok(map.every(v => v >= 0 && v <= 1));
});

test("more always looks lighter", () => {
  const light = v => { const [r, g, b] = colour(v); return .2126 * r + .7152 * g + .0722 * b; };
  for (let i = 1; i <= 50; i++) assert.ok(light(i / 50) > light((i - 1) / 50));
});
