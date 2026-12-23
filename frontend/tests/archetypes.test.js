import assert from "node:assert/strict";
import test from "node:test";
import { STATS, STYLES, basis, figure, headline, tagBasis, wingLine } from "../src/helpers/archetypes.js";

const season = (style, more) => ({ season: "2025-26", current: false, summary: { appearances: 1, minutes: 45 }, style, ...more });
const tagged = { status: "tagged", tag: "stopper", style_group: "CB", matches: 12, this_season_only: true, reasons: [{ stat: "tackles", value: 2.66, average: 1.8 }] };

test("every status has a heading and a sentence", () => {
  const styles = [tagged, { status: "all_round", style_group: "CB", matches: 9, reasons: [] }, { status: "all_round", style_group: "GK", matches: 9, reasons: [] },
    { status: "early", minutes: 420 }, { status: "unranked" }, { status: "no_data" }];
  for (const style of styles) for (const current of [true, false]) {
    const [title, about] = headline({ style: null }, season(style, { current }));
    assert.ok(title && about);
    assert.doesNotMatch(title + about + basis(season(style, { current })), /undefined|null|NaN/);
  }
  assert.equal(headline({}, season(tagged))[0], "Stopper");
  assert.equal(headline({}, season({ status: "all_round", style_group: "GK" }))[0], "No clear style");
  assert.match(headline({}, season({ status: "unranked" }))[1], /1 match and 45 minutes/);
  // some have thousands of older minutes, so it can't say he's new to the league
  assert.match(headline({}, season({ status: "early", minutes: 490 }))[1], /recent.*490 this season/);
});

test("an older tag is explained while he hasn't played enough this season", () => {
  const p = { style: { tag: "stopper", season: "2024-25", current: false } };
  assert.match(headline(p, season({ status: "unranked" }, { current: true }))[1], /from 2024-25/);
  assert.match(tagBasis(p.style), /2024-25/);
  assert.match(tagBasis({ current: true, matches: 12, this_season_only: true }), /12 matches this season only/);
});

test("the note names the season and explains adjusted figures", () => {
  assert.match(basis(season(tagged)), /12 matches in 2025-26.*average centre-back.*that season only.*\*Adjusted/);
  assert.match(basis(season({ ...tagged, reasons: [{ stat: "fouls", value: 1, average: 1 }], this_season_only: false }, { current: true })), /this season, .*earlier seasons.*not how well\.$/);
  assert.equal(basis(season({ status: "unranked" })), "");
});

test("figures use their own unit, and wingers say foot and side", () => {
  assert.equal(figure("inside", 83.23), "83%");
  assert.equal(figure("offsides", .456), "0.46");
  assert.equal(wingLine("left", "right"), "Left-footed, plays mainly on the right.");
  assert.equal(wingLine(null, "both"), "Plays on both wings.");
  assert.equal(wingLine("left", null), null);
  assert.ok(Object.values(STYLES).every(s => s.length === 2) && Object.values(STATS).every(s => s.length === 3));
});
