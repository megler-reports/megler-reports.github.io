"""The checks across files (tools/sitelib.py check_repo), and the repository's own data."""

import copy
import os
import unittest

from helpers import REAL, ROOT, app, checked, repo, run, sitelib


def has(messages, *words):
    return any(all(w in m for w in words) for m in messages)


class RealDataTest(unittest.TestCase):
    def test_the_data_has_no_errors(self):
        problems = sitelib.check_repo(sitelib.load_repo(ROOT))
        self.assertEqual(problems.errors, [])

    def test_data_files_are_in_the_canonical_layout(self):
        """Hand edits and tools/approve.py write the same layout (python tools/build.py --format fixes it)."""
        paths = [os.path.join(ROOT, "data", "devices.json"), os.path.join(ROOT, "data", "apps.json")]
        for folder, _, files in os.walk(os.path.join(ROOT, "data", "runs")):
            paths += [os.path.join(folder, n) for n in files if n.endswith(".json")]
        paths += [os.path.join(ROOT, "i18n", n) for n in os.listdir(os.path.join(ROOT, "i18n"))]
        for path in paths:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            self.assertEqual(text, sitelib.format_json(sitelib.parse_json(text)), path)

    def test_the_languages_the_page_starts_with(self):
        self.assertEqual(sorted(REAL["i18n"]), ["de", "en", "es", "fr", "pt-BR", "ru", "vi", "zh-CN"])


class CrossFileTest(unittest.TestCase):
    def test_a_good_repo_is_clean(self):
        p = checked(repo(runs=[run()]))
        self.assertEqual((p.errors, p.warnings), ([], []))

    def test_a_run_of_an_unknown_app(self):
        p = checked(repo(runs=[run(package="com.example.other")]))
        self.assertTrue(has(p.errors, "com.example.other", "not in data/apps.json"), p.errors)

    def test_file_name_and_folder(self):
        r = run()
        p = checked(repo(runs=[("data/runs/2025/%s.json" % r["id"], r), ("data/runs/2026/other.json", run("b"))]))
        self.assertTrue(has(p.errors, "the folder must be the run's year"), p.errors)
        self.assertTrue(has(p.errors, "the file name must be the run's id"), p.errors)
        p = checked(repo(runs=[("data/runs/%s.json" % r["id"], r)]))
        self.assertTrue(has(p.errors, "data/runs/<yyyy>/<id>.json"), p.errors)

    def test_ids_are_unique(self):
        r = run()
        p = checked(repo(runs=[r, ("data/runs/2026/x/%s.json" % r["id"], r)]))
        self.assertTrue(has(p.errors, "the id is used by"), p.errors)

    def test_source_matches_the_id(self):
        rid = "0123456789abcdef0123456789abcdef"
        self.assertTrue(has(checked(repo(runs=[run(source=rid)])).errors, "source lead"))
        self.assertTrue(has(checked(repo(runs=[run(id=rid, source="lead")])).errors, "report_id"))
        self.assertEqual(checked(repo(runs=[run(id=rid, source=rid)])).errors, [])

    def test_a_run_from_a_log(self):
        log = dict(id="log-20261130-example-t4-844", source="log", status_confidence="medium", status_rule="W1",
                   evidence=["app: suspending"])
        p = checked(repo(runs=[run(**log)]))
        self.assertEqual((p.errors, p.warnings), ([], []))
        self.assertTrue(has(checked(repo(runs=[run(**dict(log, source="lead"))])).errors, "source log"))
        bare = run(**log)
        del bare["evidence"]
        self.assertTrue(has(checked(repo(runs=[bare])).errors, "status_confidence, status_rule and evidence"))
        p = checked(repo(runs=[run(**dict(log, status_confidence="sure"))]))
        self.assertTrue(p.errors)

    def test_an_unknown_phone_by_memory_is_no_warning(self):
        p = checked(repo(runs=[run(device="Unknown 1 GB phone", tier="T1")]))
        self.assertEqual((p.errors, p.warnings), ([], []))

    def test_class_and_architecture_agree(self):
        p = checked(repo(runs=[run(arch="arm64")]))
        self.assertTrue(has(p.errors, "arm64 run cannot be in T4"), p.errors)
        p = checked(repo(runs=[run(tier="A64", device="Lumia 950 XL")]))
        self.assertTrue(has(p.errors, "arm run cannot be in A64"), p.errors)
        p = checked(repo(runs=[run(tier="A64", arch="arm64", device="Lumia 950 XL")]))
        self.assertEqual((p.errors, p.warnings), ([], []), "the 950 XL is listed in A64 too")

    def test_a_phone_in_another_class_or_unlisted_is_a_warning(self):
        p = checked(repo(runs=[run(device="Lumia 650")]))
        self.assertEqual(p.errors, [])
        self.assertTrue(has(p.warnings, "Lumia 650 is listed in T1"), p.warnings)
        p = checked(repo(runs=[run(device="Microsoft Corporation RM-9999_1000")]))
        self.assertTrue(has(p.warnings, "not listed in data/devices.json"), p.warnings)

    def test_fps_range(self):
        self.assertTrue(has(checked(repo(runs=[run(fps={"min": 30, "max": 20})])).errors, "fps.min"))

    def test_assessments_need_runs_and_go_stale(self):
        a = app(assessments={"T1": {"as_of": "0.1.0.844", "note": "N."}})
        self.assertTrue(has(checked(repo(apps=[a], runs=[run()])).errors, "assessment for T1", "no runs"))
        a = app(assessments={"T4": {"as_of": "0.1.0.845", "note": "N."}})
        self.assertTrue(has(checked(repo(apps=[a], runs=[run()])).errors, "newer than any run"))
        a = app(assessments={"T4": {"as_of": "0.1.0.843", "note": "N."}})
        p = checked(repo(apps=[a], runs=[run()]))
        self.assertEqual(p.errors, [])
        self.assertTrue(has(p.warnings, "older than the latest run"), p.warnings)

    def test_needs_have_english_texts(self):
        p = checked(repo(apps=[app(needs=["teleport"])], runs=[run()]))
        self.assertTrue(has(p.errors, "teleport", "no text"), p.errors)
        p = checked(repo(apps=[app(needs=["game-data"])], runs=[run()]))
        self.assertTrue(has(p.errors, "game-data", "{n}"), p.errors)
        p = checked(repo(apps=[app(needs=[{"id": "game-data", "n": 1.8}])], runs=[run()]))
        self.assertEqual(p.errors, [])

    def test_apps_are_unique(self):
        p = checked(repo(apps=[app(), app()], runs=[run()]))
        self.assertTrue(has(p.errors, "listed twice"), p.errors)

    def test_translations(self):
        i18n = copy.deepcopy(REAL["i18n"])
        i18n["de"]["tittle"] = "Tippfehler"
        del i18n["de"]["lede"]
        i18n["fr"]["fixWait"] = "correction"
        i18n["vi"]["_meta"]["code"] = "vn"
        p = checked(repo(runs=[run()], i18n=i18n))
        self.assertTrue(has(p.errors, "i18n/de.json", "tittle is not a key"), p.errors)
        self.assertTrue(has(p.warnings, "i18n/de.json", "lede is not translated"), p.warnings)
        self.assertTrue(has(p.errors, "i18n/fr.json", "fixWait", "placeholders"), p.errors)
        self.assertTrue(has(p.errors, "i18n/vi.json", "_meta"), p.errors)

    def test_english_is_required(self):
        i18n = copy.deepcopy(REAL["i18n"])
        del i18n["en"]
        self.assertTrue(has(checked(repo(runs=[run()], i18n=i18n)).errors, "en.json", "is missing"))


if __name__ == "__main__":
    unittest.main()
