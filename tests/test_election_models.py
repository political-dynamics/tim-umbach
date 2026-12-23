import json
import sys
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import election_candidates  # noqa: E402
import collect_election_models  # noqa: E402


class SeatProjectionTests(unittest.TestCase):
    def test_threshold_exemption_and_remainders(self):
        seats = collect_election_models.allocate_seats(
            {"CDU": 42, "SPD": 35, "FDP": 4.9, "BSW": 5, "SSW": 3, "Sonstige": 10.1},
            69, ["SSW"],
        )
        self.assertEqual(seats, {"CDU": 34, "SPD": 28, "BSW": 4, "SSW": 3})

    def test_subthreshold_parties_cannot_enable_governments(self):
        target = dict(collect_election_models.TARGETS["bundestag"], coalitions=[
            {"name": "With FDP", "parties": ["CDU/CSU", "SPD", "FDP"], "prior": .5},
            {"name": "Without FDP", "parties": ["CDU/CSU", "SPD"], "prior": .5},
        ])
        for link in ("logit", "probit"):
            with self.subTest(link=link):
                model = collect_election_models.simulate_model(
                    {"CDU/CSU": 30, "SPD": 26, "AfD": 36, "BSW": 4, "FDP": 4},
                    {"BSW": 1.3, "FDP": 1.3}, target, link, seed=7, draws_count=500,
                )
                parties = {row["party"]: row for row in model["parties"]}
                self.assertEqual(sum(row["seats"] for row in parties.values()), 630)
                for party in ("FDP", "BSW"):
                    self.assertGreater(parties[party]["threshold_probability"], 0)
                    self.assertLess(parties[party]["vote"], 5)
                    self.assertEqual(parties[party]["seats"], 0)
                for row in model["coalitions"]:
                    bloc = row["parties"] + row["tolerated_by"]
                    seats = sum(parties[party]["seats"] for party in bloc)
                    self.assertEqual(row["seat_share"], round(seats / 630 * 100, 1))
                    if set(bloc) & {"FDP", "BSW"}:
                        self.assertTrue(row["missing_parties"])
                        self.assertEqual(row["formation_probability"], 0)
                        self.assertEqual(row["majority_probability"], 0)
                    else:
                        self.assertGreater(row["formation_probability"], 0)


class MinorityGovernmentTests(unittest.TestCase):
    def test_support_requires_seats_and_strict_combined_majority(self):
        viable = collect_election_models.minority_viable
        self.assertTrue(viable({"AfD": 42, "FDP": 9}, ["FDP"], 100))
        self.assertTrue(viable({"AfD": 42, "BSW": 9}, ["BSW"], 100))
        self.assertFalse(viable({"AfD": 42, "BSW": 8}, ["BSW"], 100))
        self.assertFalse(viable({"AfD": 51, "BSW": 9}, ["BSW"], 100))
        self.assertFalse(viable({"CDU": 55}, ["CDU"], 100))
        self.assertFalse(viable({"AfD": 42, "CDU": 14}, ["BSW", "CDU"], 100))
        self.assertTrue(viable({"AfD": 35, "BSW": 8, "CDU": 10}, ["BSW", "CDU"], 100))

    def test_only_cabinet_party_can_supply_government_head(self):
        for slug, union in [("bundestag", "CDU/CSU"), ("hamburg", "CDU")]:
            for link in ("logit", "probit"):
                with self.subTest(slug=slug, link=link):
                    target = dict(collect_election_models.TARGETS[slug], coalitions=[])
                    votes = {"AfD": 25, union: 27, "BSW": 9, "FDP": 18, "SPD": 21}
                    result = collect_election_models.simulate_model(
                        votes, dict.fromkeys(votes, 0), target, link, seed=13, draws_count=100
                    )
                    rows = {tuple(row["tolerated_by"]): row for row in result["coalitions"]}
                    self.assertEqual(set(rows), {
                        ("BSW",), (union,), ("FDP",), ("BSW", union),
                        ("BSW", "FDP"), (union, "FDP"), ("BSW", union, "FDP"),
                    })
                    self.assertEqual(rows[("FDP",)]["formation_probability"], 0)
                    self.assertGreater(rows[("BSW", "FDP")]["formation_probability"], 0)
                    self.assertGreater(rows[(union, "FDP")]["formation_probability"], 0)
                    self.assertGreater(rows[("BSW", union, "FDP")]["formation_probability"], 0)
                    self.assertEqual(rows[("BSW",)]["formation_probability"], 0)
                    self.assertGreater(rows[(union,)]["formation_probability"], 0)
                    self.assertGreater(rows[("BSW", union)]["formation_probability"], 0)
                    self.assertTrue(all(row["parties"] == ["AfD"] for row in rows.values()))
                    self.assertEqual([row["party"] for row in result["candidates"]], ["AfD"])
                    self.assertAlmostEqual(
                        result["candidates"][0]["probability"],
                        sum(row["formation_probability"] for row in rows.values()), delta=0.85,
                    )


class ElectionModelSnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads((ROOT / "data" / "election_models.json").read_text(encoding="utf-8"))

    def test_contains_federal_and_state_models(self):
        elections = self.payload["elections"]
        snapshot_day = date.fromisoformat(self.payload["meta"]["generated_at"][:10])
        active = collect_election_models.active_targets(snapshot_day)
        self.assertTrue(elections)
        self.assertLessEqual(set(elections), set(active))
        if "bundestag" in active:
            self.assertIn("bundestag", elections)
        if set(active) - {"bundestag"}:
            self.assertTrue(set(elections) - {"bundestag"})

    def test_model_outputs_are_bounded_and_complete(self):
        for election in self.payload["elections"].values():
            for model_name in ("poll_only", "economy"):
                with self.subTest(election=election["slug"], model=model_name):
                    model = election[model_name]
                    self.assertTrue(model["parties"])
                    self.assertTrue(model["coalitions"])
                    self.assertTrue(model["candidates"])
                    self.assertIn("source_status", model["candidates"][0])
                    self.assertAlmostEqual(sum(row["vote"] for row in model["parties"]), 100, delta=0.8)
                    for coalition in model["coalitions"]:
                        self.assertGreaterEqual(coalition["formation_probability"], 0)
                        self.assertLessEqual(coalition["formation_probability"], 100)
                        self.assertGreaterEqual(coalition["majority_probability"], 0)
                        self.assertLessEqual(coalition["majority_probability"], 100)

    def test_backtests_report_both_specifications(self):
        summary = self.payload["backtest_summary"]
        self.assertGreaterEqual(summary["count"], 8)
        self.assertGreater(summary["logit_mae"], 0)
        self.assertGreater(summary["probit_mae"], 0)
        self.assertEqual(summary["count"], len(self.payload["backtests"]))

    def test_completed_elections_are_retired_from_live_targets(self):
        self.assertNotIn("sachsen-anhalt", self.payload["elections"])
        active = collect_election_models.active_targets(date(2026, 9, 12))
        self.assertNotIn("sachsen-anhalt", active)
        self.assertIn("berlin", active)

    def test_september_elections_retire_after_election_day(self):
        for slug in ("berlin", "mecklenburg-vorpommern"):
            with self.subTest(election=slug):
                self.assertIn(slug, collect_election_models.active_targets(date(2026, 9, 20)))
                self.assertNotIn(slug, collect_election_models.active_targets(date(2026, 9, 21)))

    def test_brave_result_verifies_only_known_candidate_name(self):
        payload = {
            "web": {
                "results": [
                    {
                        "title": "Steffen Krach ist SPD-Spitzenkandidat für Berlin",
                        "description": "Kandidat für das Amt des Regierenden Bürgermeisters",
                        "url": "https://example.org/krach",
                    },
                    {
                        "title": "An unrelated candidate",
                        "description": "No match here",
                        "url": "https://example.org/unrelated",
                    },
                ]
            }
        }
        evidence = election_candidates.verify_candidates(
            payload,
            {"SPD": "Steffen Krach", "CDU": "Stefan Evers"},
            "2026-07-27T10:00:00+00:00",
        )
        self.assertEqual(evidence["SPD"]["status"], "brave_verified")
        self.assertEqual(evidence["SPD"]["source_url"], "https://example.org/krach")
        self.assertNotIn("CDU", evidence)

    def test_candidate_search_respects_shared_daily_budget(self):
        targets = {
            "one": {
                "label": "One",
                "election_label": "Election one",
                "election_date": "2027",
                "candidates": {"SPD": "Example One"},
            },
            "two": {
                "label": "Two",
                "election_label": "Election two",
                "election_date": "2027",
                "candidates": {"CDU": "Example Two"},
            },
            "three": {
                "label": "Three",
                "election_label": "Election three",
                "election_date": "2027",
                "candidates": {"Grüne": "Example Three"},
            },
        }
        response = {
            "web": {
                "results": [
                    {
                        "title": "Example One SPD Kandidat Example Two CDU Kandidat Example Three Grüne Kandidat",
                        "description": "Spitzenkandidaten",
                        "url": "https://example.org/candidates",
                    }
                ]
            }
        }
        with TemporaryDirectory() as directory:
            cache_path = Path(directory) / "candidates.json"
            state_path = Path(directory) / "state.json"
            state_path.write_text(
                json.dumps(
                    {
                        "request_date_utc": "2026-07-27",
                        "request_count": 8,
                        "daily_attempted_queries": ["job:1", "job:2"],
                    }
                ),
                encoding="utf-8",
            )
            with (
                patch.object(election_candidates, "read_api_key", return_value="test-key"),
                patch.object(election_candidates, "request_search", return_value=response),
            ):
                cache, _ = election_candidates.discover_candidates(
                    targets,
                    cache_path=cache_path,
                    state_path=state_path,
                    target_date=date(2026, 7, 27),
                )
            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(state["request_count"], 10)
            self.assertEqual(cache["meta"]["requests_used"], 2)
            self.assertEqual(len(cache["elections"]), 2)

    def test_candidate_search_skips_until_weekly_refresh_is_due(self):
        with TemporaryDirectory() as directory:
            cache_path = Path(directory) / "candidates.json"
            state_path = Path(directory) / "state.json"
            cache_path.write_text(
                json.dumps(
                    {
                        "meta": {"last_successful_at": "2026-07-25T09:00:00+00:00"},
                        "elections": {},
                    }
                ),
                encoding="utf-8",
            )
            with patch.object(election_candidates, "read_api_key") as read_api_key:
                cache, status = election_candidates.discover_candidates(
                    {},
                    cache_path=cache_path,
                    state_path=state_path,
                    target_date=date(2026, 7, 27),
                )

            read_api_key.assert_not_called()
            self.assertIn("weekly refresh not due", status)
            self.assertEqual(cache["meta"]["last_successful_at"][:10], "2026-07-25")
            self.assertFalse(state_path.exists())


if __name__ == "__main__":
    unittest.main()
