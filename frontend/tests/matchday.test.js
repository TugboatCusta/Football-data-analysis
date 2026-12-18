import test from "node:test";
import assert from "node:assert/strict";
import { matchday, matchPhase } from "../src/helpers/matchday.js";

const m = (kickoff, home_team, finished = false) => ({ kickoff, home_team, away_team: "X", finished });
const season = (done = []) => ({
  15: [m("2026-12-14T20:00:00Z", "Hull", true)],
  16: [m("2026-12-19T12:30:00Z", "A", done.includes("A")), m("2026-12-19T15:00:00Z", "B", done.includes("B")), m("2026-12-19T15:00:00Z", "C", done.includes("C")),
    m("2026-12-19T17:30:00Z", "D", done.includes("D")), m("2026-12-20T14:00:00Z", "E", done.includes("E")), m(null, "Postponed")],
  17: [m("2026-12-26T12:30:00Z", "F")],
});
const at = (time, weeks = season()) => {
  const d = matchday(weeks, Date.parse(time));
  return [d.mode, d.gw, d.live.map(x => x.home_team).join(""), d.next.map(x => x.home_team).join(""), d.waiting.length, d.continues];
};

test("the banner moves from countdown to live to the next matchday by itself", () => {
  assert.deepEqual(at("2026-12-19T12:29:59Z"), ["next", 16, "", "A", 0, false]);
  assert.deepEqual(at("2026-12-19T12:30:00Z"), ["live", 16, "A", "BC", 0, true]);
  // the break before the next kick-off belongs to the same matchday
  assert.deepEqual(at("2026-12-19T14:45:00Z"), ["live", 16, "", "BC", 1, true]);
  assert.deepEqual(at("2026-12-19T15:10:00Z"), ["live", 16, "BC", "D", 1, true]);
  assert.deepEqual(at("2026-12-19T19:30:00Z"), ["next", 16, "", "E", 4, true]);
  assert.deepEqual(at("2026-12-20T16:00:00Z"), ["next", 17, "", "F", 5, false]);
  assert.deepEqual(at("2026-12-26T14:30:00Z"), ["waiting", 17, "", "", 6, true]);
});

test("updated results clear the awaiting state", () => {
  assert.deepEqual(at("2026-12-19T19:30:00Z", season(["A", "B", "C", "D"])), ["next", 16, "", "E", 0, true]);
  assert.deepEqual(at("2026-12-19T16:50:00Z", season(["A", "B", "C"])), ["live", 16, "", "D", 0, true]);
});

test("a match without a kick-off time is never live or awaiting a result", () => {
  assert.equal(matchPhase(m(null, "A"), Date.now()), "tbc");
});
