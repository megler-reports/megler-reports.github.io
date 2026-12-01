"""The JSON Schema validator in tools/sitelib.py and the schemas themselves."""

import unittest

from helpers import ROOT, run, sitelib


def errors(name, value):
    return sitelib.validator(name, ROOT).errors(value)


class ValidatorTest(unittest.TestCase):
    def test_a_good_run_passes(self):
        self.assertEqual(errors("run", run()), [])

    def test_a_report_run_passes(self):
        rid = "0123456789abcdef0123456789abcdef"
        self.assertEqual(errors("run", run(id=rid, source=rid, app_version="1.2.3", app_version_code=123)), [])

    def test_missing_and_unknown_fields(self):
        r = run()
        del r["status"]
        r["colour"] = "blue"
        found = errors("run", r)
        self.assertTrue(any("status is missing" in e for e in found), found)
        self.assertTrue(any("colour: unknown field" in e for e in found), found)

    def test_enums_patterns_and_dates(self):
        self.assertTrue(errors("run", run(status="untested")), "untested is no run")
        self.assertTrue(errors("run", run(tier="T5")))
        self.assertTrue(errors("run", run(megler="0.1.844")))
        self.assertTrue(errors("run", run(id="Lead-1")))
        self.assertTrue(errors("run", run(date="2026-02-30")))
        self.assertTrue(errors("run", run(date="30.11.2026")))
        self.assertTrue(errors("run", run(os_build="15254")))
        self.assertEqual(errors("run", run(os_build=None, graphics=None)), [])

    def test_types_keep_booleans_apart_from_numbers(self):
        self.assertTrue(errors("run", run(app_version_code=True)))
        self.assertTrue(errors("run", run(graphics=True)))
        self.assertEqual(errors("run", run(app_version_code=7.0)), [], "7.0 is an integer in JSON")

    def test_fps_is_null_or_a_range(self):
        self.assertEqual(errors("run", run(fps=None)), [])
        self.assertEqual(errors("run", run(fps={"min": 29.5, "max": 29.5})), [])
        found = errors("run", run(fps={"min": 20}))
        self.assertTrue(any("max is missing" in e for e in found), found)

    def test_flags_are_unique(self):
        self.assertTrue(errors("run", run(flags=["a", "a"])))
        self.assertTrue(errors("run", run(flags=["Has Space"])))
        self.assertEqual(errors("run", run(flags=["device-midrange", "trace-draws"])), [])

    def test_confidence_names_fields(self):
        self.assertEqual(errors("run", run(confidence={"date": "approximate"}, confidence_note="Why.")), [])
        self.assertTrue(errors("run", run(confidence={"weather": "approximate"})))
        self.assertTrue(errors("run", run(confidence={"date": "maybe"})))

    def test_assessments_and_fixes(self):
        good = {"apps": [{"package": "a.b", "name": "A", "category": "app", "needs": ["webview", {"id": "game-data", "n": 2}],
                          "assessments": {"T4": {"as_of": "0.1.0.844", "note": "N.",
                                                 "fix": {"state": "awaiting-check", "megler": "0.1.0.845"}},
                                          "A64": {"as_of": "0.1.0.826", "note": "N.", "fix": {"state": "in-progress"}}}}]}
        self.assertEqual(errors("apps", good), [])
        bad = {"apps": [{"package": "a.b", "name": "A", "category": "app", "needs": [],
                         "assessments": {"T9": {"as_of": "0.1.0.844", "note": "N."},
                                         "T4": {"as_of": "0.1.0.844", "note": "N.", "fix": {"state": "awaiting-check"}}}}]}
        found = errors("apps", bad)
        self.assertTrue(any("T9" in e for e in found), found)
        self.assertTrue(any("fix" in e for e in found), found)

    def test_unsupported_keywords_are_refused(self):
        with self.assertRaises(sitelib.SchemaError):
            sitelib.Validator({"type": "string", "if": {}})
        with self.assertRaises(sitelib.SchemaError):
            sitelib.Validator({"$ref": "#/$defs/nowhere"})
        with self.assertRaises(sitelib.SchemaError):
            sitelib.Validator({"$ref": "other.json#/x"})

    def test_every_schema_loads(self):
        for name in ("run", "apps", "devices", "report-summary"):
            sitelib.validator(name, ROOT)

    def test_duplicate_keys_are_refused(self):
        with self.assertRaises(ValueError):
            sitelib.parse_json('{"a": 1, "a": 2}')


if __name__ == "__main__":
    unittest.main()
