"""Working out the table: the latest run, the cells, the history, the sort keys and orders."""

import random
import unittest

from helpers import REAL, app, repo, run, sitelib


class LatestRunTest(unittest.TestCase):
    def test_versions_compare_as_numbers(self):
        runs = [run("a", megler="0.1.0.99"), run("b", megler="0.1.0.100")]
        self.assertEqual(sitelib.latest_run(runs)["megler"], "0.1.0.100")
        self.assertLess(sitelib.version_key("0.1.0.844"), sitelib.version_key("0.1.1.0"))

    def test_a_newer_version_beats_a_later_day(self):
        runs = [run("a", megler="0.1.0.844", date="2026-11-01"), run("b", megler="0.1.0.843", date="2026-12-01")]
        self.assertEqual(sitelib.latest_run(runs)["id"], runs[0]["id"])

    def test_on_one_version_the_problem_found_wins_over_a_later_day(self):
        runs = [run("a", date="2026-11-30", status="caveats"), run("b", date="2026-12-01", status="works")]
        self.assertEqual(sitelib.latest_run(runs)["status"], "caveats")

    def test_on_one_version_the_worst_status_wins(self):
        runs = [run("a", graphics="ANGLE", status="partial"), run("b", graphics="Mesa", status="caveats"),
                run("c", graphics="Mesa", status="broken"), run("d", status="works")]
        self.assertEqual(sitelib.latest_run(runs)["status"], "broken")

    def test_an_outside_cause_does_not_hide_what_megler_did(self):
        runs = [run("a", status="external"), run("b", status="works")]
        self.assertEqual(sitelib.latest_run(runs)["status"], "works")
        self.assertEqual(sitelib.latest_run([run("a", status="external")])["status"], "external")

    def test_on_one_version_and_status_the_later_day_wins(self):
        runs = [run("a", date="2026-11-30", status="partial"), run("b", date="2026-12-01", status="partial")]
        self.assertEqual(sitelib.latest_run(runs)["id"], runs[1]["id"])

    def test_a_newer_version_that_works_replaces_an_older_problem(self):
        runs = [run("a", megler="0.1.0.843", status="broken"), run("b", megler="0.1.0.844", status="works")]
        self.assertEqual(sitelib.latest_run(runs)["status"], "works")

    def test_the_choice_does_not_depend_on_order(self):
        runs = [run(s, status="works") for s in "abcde"]
        first = sitelib.latest_run(runs)["id"]
        for _ in range(10):
            random.shuffle(runs)
            self.assertEqual(sitelib.latest_run(runs)["id"], first)

    def test_history_is_newest_first(self):
        runs = [run("a", date="2026-11-06", megler="0.1.0.650"), run("b", date="2026-11-30", megler="0.1.0.836"),
                run("c", date="2026-11-30", megler="0.1.0.843")]
        self.assertEqual([r["megler"] for r in sitelib.history_order(runs)], ["0.1.0.843", "0.1.0.836", "0.1.0.650"])


class CellTest(unittest.TestCase):
    def test_the_cell_is_the_latest_run(self):
        runs = [run("a", megler="0.1.0.843", status="partial", notes="Old."),
                run("b", megler="0.1.0.844", status="broken", notes="New.", flags=["trace-draws"])]
        cell = sitelib.compute_cell(runs)
        self.assertEqual((cell["status"], cell["megler"], cell["note"], cell["note_from"], cell["flags"], cell["run"]),
                         ("broken", "0.1.0.844", "New.", "run", ["trace-draws"], runs[1]["id"]))
        self.assertIsNone(cell["fix"])

    def test_graphics_are_those_of_the_latest_version(self):
        runs = [run("a", megler="0.1.0.843", graphics="Mesa"), run("b", graphics="ANGLE"), run("c", graphics="Mesa"),
                run("d", graphics=None)]
        self.assertEqual(sitelib.compute_cell(runs)["graphics"], ["ANGLE", "Mesa"])

    def test_a_current_assessment_speaks_for_the_cell(self):
        runs = [run("a", status="broken", notes="Crash.")]
        a = {"as_of": "0.1.0.844", "status": "partial", "graphics": ["ANGLE", "Mesa"], "note": "Summary.",
             "fix": {"state": "awaiting-check", "megler": "0.1.0.845"}}
        cell = sitelib.compute_cell(runs, a)
        self.assertEqual((cell["status"], cell["note"], cell["note_from"], cell["graphics"]),
                         ("partial", "Summary.", "assessment", ["ANGLE", "Mesa"]))
        self.assertEqual(cell["fix"], {"state": "awaiting-check", "megler": "0.1.0.845"})

    def test_a_newer_run_replaces_the_assessment_and_its_fix(self):
        a = {"as_of": "0.1.0.844", "status": "partial", "note": "Summary.",
             "fix": {"state": "awaiting-check", "megler": "0.1.0.845"}}
        cell = sitelib.compute_cell([run("a"), run("b", megler="0.1.0.845", status="works", notes="Fixed.")], a)
        self.assertEqual((cell["status"], cell["note"], cell["note_from"], cell["fix"]), ("works", "Fixed.", "run", None))

    def test_an_awaited_fix_shows_until_a_run_on_its_version(self):
        a = {"as_of": "0.1.0.836", "note": "S.", "fix": {"state": "awaiting-check", "megler": "0.1.0.839"}}
        cell = sitelib.compute_cell([run("a", megler="0.1.0.836")], a)
        self.assertEqual(cell["fix"]["megler"], "0.1.0.839")

    def test_work_in_progress_shows_only_while_the_assessment_is_current(self):
        a = {"as_of": "0.1.0.844", "note": "S.", "fix": {"state": "in-progress"}}
        self.assertEqual(sitelib.compute_cell([run("a")], a)["fix"], {"state": "in-progress"})
        self.assertIsNone(sitelib.compute_cell([run("a"), run("b", megler="0.1.0.850")], a)["fix"])


def table_app(name, package, statuses):
    """An app as data.json has it, with cells of the given statuses ({tier: status})."""
    cells = dict((t, {"status": s}) for t, s in statuses.items())
    best, worst = sitelib.app_ranks(cells, ["T1", "T2", "T3", "T4", "A64"])
    return {"name": name, "name_key": sitelib.name_key(name), "package": package, "cells": cells,
            "rank_best": best, "rank_worst": worst}


SAMPLE = [
    table_app("Zeta", "com.zeta", {"T4": "works"}),
    table_app("alpha", "com.Alpha", {"T1": "broken", "T4": "works"}),
    table_app("Beta", "com.beta", {"T4": "partial"}),
    table_app("Gamma", "com.gamma", {"T4": "external"}),
    table_app("Delta", "com.delta", {}),
    table_app("Épsilon", "com.epsilon", {"T1": "caveats"}),
]


def names(apps):
    return [a["name"] for a in apps]


class SortTest(unittest.TestCase):
    def test_rank_keys(self):
        self.assertEqual(sitelib.app_ranks({"T1": {"status": "broken"}, "T4": {"status": "works"}}, ["T1", "T4"]), (0, 1))
        self.assertEqual(sitelib.app_ranks({"T4": {"status": "external"}}, ["T4"]), (4, 0))
        self.assertEqual(sitelib.app_ranks({}, ["T4"]), (5, 5))

    def test_working_first(self):
        self.assertEqual(names(sitelib.sort_apps(SAMPLE, "best")), ["alpha", "Zeta", "Épsilon", "Beta", "Gamma", "Delta"])

    def test_problems_first(self):
        self.assertEqual(names(sitelib.sort_apps(SAMPLE, "worst")), ["Gamma", "alpha", "Beta", "Épsilon", "Zeta", "Delta"])

    def test_by_name_folds_case_and_accents(self):
        self.assertEqual(names(sitelib.sort_apps(SAMPLE, "name")), ["alpha", "Beta", "Delta", "Épsilon", "Gamma", "Zeta"])

    def test_by_package_folds_case(self):
        self.assertEqual([a["package"] for a in sitelib.sort_apps(SAMPLE, "pkg")],
                         ["com.Alpha", "com.beta", "com.delta", "com.epsilon", "com.gamma", "com.zeta"])

    def test_one_class(self):
        self.assertEqual(names(sitelib.sort_apps(SAMPLE, "best", "T1")), ["Épsilon", "alpha", "Beta", "Delta", "Gamma", "Zeta"])
        self.assertEqual(names(sitelib.sort_apps(SAMPLE, "worst", "T1")), ["alpha", "Épsilon", "Beta", "Delta", "Gamma", "Zeta"])

    def test_name_key(self):
        self.assertEqual(sitelib.name_key("Épsilon"), "epsilon")
        self.assertEqual(sitelib.name_key("Т-Банк"), "т-банк")
        self.assertEqual(sitelib.name_key("STRASSE"), sitelib.name_key("straße"))


class BuildTableTest(unittest.TestCase):
    def setUp(self):
        self.table = sitelib.build_table(REAL)
        self.apps = dict((a["package"], a) for a in self.table["apps"])

    def test_shape(self):
        self.assertEqual([t["id"] for t in self.table["tiers"]], ["T1", "T2", "T3", "T4", "A64"])
        self.assertEqual(self.table["languages"][0]["code"], "en")
        self.assertEqual(self.table["statuses"], sitelib.ORDER)
        # The newest run's day: it grows with every approved report.
        newest = max(r["date"] for a in self.table["apps"] for r in a["history"])
        self.assertEqual(self.table["updated"], newest)

    def test_world_of_tanks(self):
        wot = self.apps["app.wotblitz.com"]
        cell = wot["cells"]["T4"]
        self.assertEqual(cell["status"], "partial", "the assessment as of 844 speaks")
        self.assertEqual(cell["run"], "lead-20261201-wotblitz-t4-844-angle")
        self.assertEqual(wot["latest"], {"T4": "lead-20261201-wotblitz-t4-844-angle"})
        self.assertEqual(cell["fix"], {"state": "awaiting-check", "megler": "0.1.0.845"})
        self.assertEqual(len(wot["history"]), 5)
        self.assertNotIn("package", wot["history"][0])
        self.assertEqual(sorted(wot["cells"]), ["T4"])

    def test_every_app_has_a_cell_and_ranks(self):
        for a in self.table["apps"]:
            self.assertTrue(a["cells"], a["package"])
            self.assertLessEqual(a["rank_best"], 4)

    def test_an_app_without_runs(self):
        t = sitelib.build_table(repo(apps=[app()], runs=[]))
        self.assertEqual((t["apps"][0]["cells"], t["apps"][0]["rank_best"], t["apps"][0]["rank_worst"]), ({}, 5, 5))
        self.assertIsNone(t["updated"])


if __name__ == "__main__":
    unittest.main()
