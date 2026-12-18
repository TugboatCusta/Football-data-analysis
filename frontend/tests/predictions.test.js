import test from "node:test";
import assert from "node:assert/strict";
import { percentages } from "../src/helpers/predictions.js";

test("the same forecast fits compact and detailed views without changing the input", () => {
  const fixture = Object.freeze({ home_win: 0.505, draw: 0.27, away_win: 0.225 });
  assert.deepEqual(percentages(fixture), [51, 27, 22]);
  assert.deepEqual(percentages(fixture, 1), [50.5, 27, 22.5]);
});

test("rounding handles ties, zero probabilities and API totals either side of one", () => {
  for (const [home_win, draw, away_win] of [
    [0.333, 0.333, 0.333], [0.501, 0.25, 0.25], [0, 0, 1], [0.324, 0.324, 0.352],
  ]) {
    for (const precision of [0, 1]) {
      const values = percentages({ home_win, draw, away_win }, precision);
      assert.equal(values.reduce((sum, p) => sum + Math.round(p * 10), 0), 1000);
      assert.ok(values.every(p => p >= 0 && p <= 100));
    }
  }
});
