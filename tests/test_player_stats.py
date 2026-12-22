# Stats Sportmonks only recorded for some matches must stay unknown, never zero; cards come from the match events.
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

with patch.object(sys, "path", [str(Path("src/players").resolve()), *sys.path]):
    import Load_sportmonks as sm


# one row per match, the stat present in the first `have` of `n` matches of each season
def rows(stat, seasons):
    return pd.DataFrame([{"league": "Premier League", "season": s, "sportmonks_fixture_id": f"{s}-{i}",
                          stat: 5 if i < have else None} for s, (have, n) in seasons.items() for i in range(n)])


def gaps(stat, seasons):
    out = sm.fill_zeros(rows(stat, seasons), [stat])
    return out[stat].isna().groupby(out["season"]).sum().to_dict()


class Recorded(unittest.TestCase):
    def test_few_matches_of_an_every_match_stat_are_not_a_season(self):
        self.assertEqual(gaps("touches", {"2020-21": (15, 380), "2021-22": (150, 380), "2022-23": (380, 380)}),
                         {"2020-21": 365, "2021-22": 230, "2022-23": 0})

    def test_recorded_values_are_kept(self):
        out = sm.fill_zeros(rows("touches", {"2020-21": (15, 380), "2022-23": (380, 380)}), ["touches"])
        self.assertEqual(out.loc[out["season"].eq("2020-21"), "touches"].sum(), 75)

    def test_rare_stats_keep_their_zeros(self):
        self.assertEqual(gaps("penalties_saved", {"2023-24": (8, 380), "2024-25": (17, 380), "2026-27": (3, 160)}),
                         {"2023-24": 0, "2024-25": 0, "2026-27": 0})

    def test_rare_stat_with_a_clear_hole(self):
        self.assertEqual(gaps("penalties_scored", {"2020-21": (88, 380), "2021-22": (1, 380)}), {"2020-21": 0, "2021-22": 379})

    def test_early_season_is_not_mistaken_for_a_hole(self):
        self.assertEqual(gaps("penalties_scored", {"2025-26": (88, 380), "2026-27": (1, 20)}), {"2025-26": 0, "2026-27": 0})

    def test_player_of_the_match_needs_nearly_every_match(self):
        self.assertEqual(gaps("man_of_the_match", {"2025-26": (20, 380), "2026-27": (53, 160)}), {"2025-26": 360, "2026-27": 107})


class Cards(unittest.TestCase):
    def test_cards(self):
        def player(game, pid, name):
            return {"sportmonks_fixture_id": game, "sportmonks_player_id": pid, "team": "A", "player_name": name}

        def event(game, kind, pid, name=None, section="event"):
            return {"sportmonks_fixture_id": game, "event": kind, "sportmonks_player_id": pid, "team": "A",
                    "player_name": name, "section": section}
        players = pd.DataFrame([player(1, 10, "Booked"), player(1, 11, "Two yellows"), player(1, 12, "Straight red"),
                                player(1, 13, "Clean"), player(1, 14, "No id"), player(2, 10, "Booked")])
        events = pd.DataFrame([event(1, "yellowcard", 10), event(1, "yellowcard", 11), event(1, "yellowredcard", 11),
                               event(1, "redcard", 12), event(1, "yellowcard", None, "No id"),
                               event(1, "yellowcard", None, "Manager"), event(1, "redcard", 13, section="other")])
        out = sm.cards_from_events(players, events)
        self.assertEqual(out["yellow_cards"].tolist()[:5], [1, 1, 0, 0, 1])
        self.assertEqual(out["second_yellows"].tolist()[:5], [0, 1, 0, 0, 0])
        self.assertEqual(out["red_cards"].tolist()[:5], [0, 1, 1, 0, 0])
        # a match without events is unknown
        self.assertTrue(out.loc[5, ["yellow_cards", "second_yellows", "red_cards"]].isna().all())


if __name__ == "__main__":
    unittest.main()
