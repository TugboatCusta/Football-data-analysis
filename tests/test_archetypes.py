"""Playing-style rules on made-up players, without a database."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "players"))
import archetypes as at  # noqa: E402
import Build_archetypes as build  # noqa: E402

NOW, LAST = "2026-27", "2025-26"


def index(*rows):
    return pd.MultiIndex.from_tuples(rows, names=["player_id", "season"])


# one player in one match; every stat is 1 unless given
def match(player, season=NOW, minutes=90, **stats):
    return {"player_id": player, "season": season, "minutes": minutes, "team_passes": 500., "possession": 50.,
            **{c: 1. for c in at.COUNTS}, "passes": 50., "accurate_passes": 40., "touches": 60.,
            **{z: 1. for z in at.ZONES}, **stats}


class Pick(unittest.TestCase):
    def pick(self, now=1., **scores):
        row = pd.Series(scores)
        return at.pick(row, pd.Series(now, index=row.index))

    def test_strongest_style_over_its_own_bar(self):
        self.assertEqual(self.pick(stopper=.9, ball_playing_defender=.6), "stopper")
        # the less steady styles need more, so the next one down can still win
        self.assertEqual(self.pick(stopper=.7, ball_playing_defender=.6), "ball_playing_defender")
        self.assertIsNone(self.pick(stopper=.7, ball_playing_defender=.49))

    def test_earlier_seasons_alone_do_not_earn_a_tag(self):
        self.assertIsNone(self.pick(now=-.1, wing_back=1.5))
        self.assertIsNone(self.pick(now=np.nan, wing_back=1.5))


class Blend(unittest.TestCase):
    def blend(self, now, minutes, past=()):
        i = index((1, NOW))
        rows = [((1, NOW), now, minutes), *(((1, season), score, m) for season, score, m in past)]
        all_ = index(*(r[0] for r in rows))
        scores = pd.DataFrame({"winger": [r[1] for r in rows]}, index=all_)
        blended, earlier = at.blend(scores.loc[i], pd.Series([minutes], index=i), scores, pd.Series([r[2] for r in rows], index=all_))
        return blended["winger"].iloc[0], earlier.iloc[0]

    def test_little_playing_time_pulls_towards_average(self):
        self.assertAlmostEqual(self.blend(1., 300.)[0], .5)
        self.assertAlmostEqual(self.blend(1., 2700.)[0], .9)

    def test_last_season_counts_half(self):
        score, earlier = self.blend(1., 900., [(LAST, 0., 1200.)])
        self.assertEqual(earlier, 600)
        self.assertAlmostEqual(score, 900 / 1800)

    def test_unknown_is_not_zero(self):
        self.assertTrue(np.isnan(self.blend(np.nan, 900.)[0]))
        # an unknown season is left out rather than counted as average
        self.assertAlmostEqual(self.blend(1., 900., [(LAST, np.nan, 3000.)])[0], .75)


class Features(unittest.TestCase):
    def one(self, *matches):
        return at.features(pd.DataFrame(matches)).loc[(1, NOW)]

    def test_a_stat_missing_from_one_match_is_unknown(self):
        f = self.one(match(1), match(1, fouls=np.nan))
        self.assertTrue(np.isnan(f["fouls"]))
        self.assertEqual(f["offsides"], 1)

    def test_positions_count_only_matches_with_a_heatmap(self):
        f = self.one(match(1, z_box=4.), match(1, **{z: np.nan for z in at.ZONES}))
        self.assertEqual(f["box"], 4)

    def test_defending_allows_for_possession(self):
        self.assertAlmostEqual(self.one(match(1, tackles=3., possession=75.))["tackles"], 6)

    def test_wing(self):
        self.assertEqual([at.wing(x) for x in (80, 20, 50, np.nan)], ["left", "right", "both", None])

    def test_zones_follow_the_heatmap_cells(self):
        z = dict(zip(at.ZONES, at.zones([0, 7 * 24 + 22, 1 * 24 + 20])))
        self.assertEqual((z["z_own"], z["z_box"], z["z_high_wide"], z["z_left"], z["z_right"]), (1, 1, 1, 1, 0))


# ten full-backs over ten matches: player 0 crosses most and gets highest up the wing
class Assign(unittest.TestCase):
    def setUp(self):
        self.pm = pd.DataFrame([match(p, total_crosses=10. - p, z_high_wide=10. - p, key_passes=10. - p)
                                for p in range(10) for _ in range(12)])
        self.groups = {p: "FB" for p in range(10)}
        self.ranked = index(*((p, NOW) for p in range(10)))

    def assign(self, positions=True, pm=None):
        return at.assign(self.pm if pm is None else pm, self.groups, self.ranked, positions)

    def test_tag_and_reasons(self):
        tags, _, f = self.assign()
        first = tags.loc[(0, NOW)]
        self.assertEqual((first["status"], first["tag"], first["this_season_only"]), ("tagged", "wing_back", True))
        why = at.reasons(f, self.groups, self.ranked, tags["tag"].dropna())
        self.assertEqual({s for s, _, _ in why[(0, NOW)]}, {"high_wide", "crosses", "key_passes"})
        for stat, his, average in why[(0, NOW)]:
            self.assertGreater(his, average, stat)

    def test_newcomers_need_900_minutes(self):
        few = self.pm.groupby("player_id").head(5)
        self.assertEqual(set(self.assign(pm=few)[0]["status"]), {"early"})
        # the same minutes are enough with a season behind him
        before = self.pm[self.pm["player_id"] == 0].assign(season=LAST, minutes=130)
        known = self.assign(pm=pd.concat([few, before]))[0].loc[(0, NOW)]
        self.assertEqual((known["status"], known["this_season_only"]), ("tagged", False))

    def test_without_heatmaps(self):
        bare = self.pm.assign(**{z: np.nan for z in at.ZONES})
        self.assertEqual(self.assign(positions=False, pm=bare)[0].loc[(0, NOW), "tag"], "wing_back")
        self.assertFalse({"inverted_full_back", "inside_forward"} & set(at.rules(False)))
        zones = {"inside", "wide", "high_wide", "box", "both_ends"}
        self.assertFalse(zones & {s for _, _, weights in at.rules(False).values() for s in weights})

    def test_a_season_without_heatmaps_drops_positions_for_all(self):
        bare = self.pm.assign(**{z: np.nan for z in at.ZONES})
        with (patch.object(build, "has_positions", return_value=True), patch.object(at, "load", return_value=bare),
              patch.object(build.pd, "read_sql", return_value=self.ranked.to_frame(index=False)),
              patch.object(at, "style_groups", return_value=self.groups), patch("builtins.print")):
            rows = [dict(zip(build.FIELDS, r)) for r in build.build(None)]
        self.assertEqual({r["uses_positions"] for r in rows}, {False})
        self.assertTrue(json.loads(rows[0]["reasons"]))


class Wording(unittest.TestCase):
    # the site needs a name for every style and a label for every stat
    def test_site_knows_every_style_and_stat(self):
        text = (Path(__file__).resolve().parent.parent / "frontend/src/helpers/archetypes.js").read_text(encoding="utf-8")
        stats = {s for g in (at.rules(True), at.rules(False)) for _, _, weights in g.values() for s in weights}
        shown = {x for s in stats for x in at.SHOWN_AS.get(s, [s])}
        for name in [*at.RULES, *shown]:
            self.assertRegex(text, rf"\b{name}: \[")


if __name__ == "__main__":
    unittest.main()
