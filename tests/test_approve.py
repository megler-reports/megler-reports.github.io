"""tools/approve.py: from a report issue's summary to a run file."""

import contextlib
import io
import json
import os
import unittest

from helpers import REAL, TempCopy, sitelib

import approve  # noqa: E402  (tools/ is on sys.path through helpers)

RID = "a3f1c9e07b2d4e5f8a9b0c1d2e3f4a5b"


def summary(**fields):
    out = {
        "v": 1,
        "report_id": RID,
        "kind": "app",
        "created": "2026-12-02T08:15:00Z",
        "megler": {"version": "0.1.0.845", "arch": "ARM", "build": "abc"},
        "os": {"name": "Windows 10 Mobile", "version": "10.0.15254.603", "arch": "ARM"},
        "device": {"manufacturer": "HP", "model": "HP Elite x3", "ram_mb": 4096, "soc": "Snapdragon 820", "gpu": "Adreno 530"},
        "tier": "T4",
        "app": {"package": "app.wotblitz.com", "name": "World of Tanks Blitz", "version_name": "11.5.0.420",
                "version_code": 1105420},
        "graphics": "Mesa",
        "flags": ["trace-draws", "Trace-Draws", "bad flag"],
        "status": "partial",
        "comment": "  Hangar fine,\n\tbattle at 45 fps. ",
        "log": {"enc": "rsa3072-oaep-sha256+aes256-gcm", "parts": 3, "ct_sha256": "00", "pt_size": 1},
        "device_key": {"kind": "none"},
    }
    out.update(fields)
    return out


def body(s, before="Verdicts: log checked.\n\n", after="\n\nLog: logs/2026/12/x/"):
    return before + "```json\n" + json.dumps(s, indent=2, ensure_ascii=False) + "\n```" + after


class ExtractTest(unittest.TestCase):
    def test_the_first_v1_block_wins(self):
        text = "```json\n{\"verdicts\": [1]}\n```\n" + body(summary()) + body(summary(report_id="b" * 32))
        self.assertEqual(approve.extract_summary(text)["report_id"], RID)

    def test_crlf_bodies(self):
        self.assertEqual(approve.extract_summary(body(summary()).replace("\n", "\r\n"))["report_id"], RID)

    def test_no_summary(self):
        for text in ("", "just words", "```json\n{\"v\": 2, \"report_id\": \"x\"}\n```", "```json\nnot json\n```"):
            with self.assertRaises(approve.ReportError):
                approve.extract_summary(text)


class DeviceTest(unittest.TestCase):
    devices = REAL["devices"]

    def test_product_codes_and_names(self):
        self.assertEqual(approve.device_name({"manufacturer": "Microsoft Corporation", "model": "RM-1152_1149"}, "T1", self.devices), "Lumia 650")
        self.assertEqual(approve.device_name({"manufacturer": "Microsoft Corporation", "model": "RM-1116_11258"}, "A64", self.devices), "Lumia 950 XL")
        self.assertEqual(approve.device_name({"manufacturer": "HP", "model": "HP Elite x3"}, "T4", self.devices), "HP Elite x3")

    def test_a_code_from_another_class_keeps_the_raw_name(self):
        """A Lumia 930 given 15254 may say it is a 950 XL; its class (T2) does not list that code."""
        self.assertEqual(approve.device_name({"manufacturer": "Microsoft Corporation", "model": "RM-1085_1000"}, "T2", self.devices),
                         "Microsoft Corporation RM-1085_1000")

    def test_a_code_must_end_where_the_number_ends(self):
        self.assertEqual(approve.device_name({"manufacturer": "Microsoft", "model": "RM-11520"}, "T1", self.devices), "Microsoft RM-11520")

    def test_unknown(self):
        self.assertEqual(approve.device_name({"model": "  Phone   X "}, "T3", self.devices), "Phone X")
        self.assertEqual(approve.device_name({"model": ""}, "T3", self.devices), "unknown")


class ConvertTest(unittest.TestCase):
    devices = REAL["devices"]

    def test_a_full_summary(self):
        run = approve.summary_to_run(summary(), self.devices)
        self.assertEqual(run, {
            "id": RID, "package": "app.wotblitz.com", "app_version": "11.5.0.420", "app_version_code": 1105420,
            "megler": "0.1.0.845", "device": "HP Elite x3", "tier": "T4", "os_build": "10.0.15254.603", "arch": "arm",
            "graphics": "Mesa", "status": "partial", "flags": ["trace-draws"],
            "notes": "Hangar fine, battle at 45 fps.", "date": "2026-12-02", "source": RID,
        })
        self.assertEqual(sitelib.validator("run").errors(run), [])

    def test_the_day_is_utc(self):
        run = approve.summary_to_run(summary(created="2026-12-01T01:30:00+04:00"), self.devices)
        self.assertEqual(run["date"], "2026-11-30")

    def test_defaults_for_what_is_missing(self):
        s = summary(comment=None, graphics=None, flags=None, os={"version": "Windows 10"})
        s["app"] = {"package": "app.wotblitz.com"}
        run = approve.summary_to_run(s, self.devices)
        self.assertEqual((run["notes"], run["graphics"], run["flags"], run["os_build"], run["app_version"]),
                         (approve.NO_COMMENT, None, [], None, None))
        self.assertNotIn("app_version_code", run)

    def test_arm64_goes_to_a64(self):
        s = summary(tier="A64", megler={"version": "0.1.0.845", "arch": "ARM64"},
                    device={"manufacturer": "Microsoft Corporation", "model": "RM-1085_1009"})
        run = approve.summary_to_run(s, self.devices)
        self.assertEqual((run["arch"], run["tier"], run["device"]), ("arm64", "A64", "Lumia 950 XL"))

    def test_what_cannot_be_a_run(self):
        cases = [
            summary(kind="all", app=["app.wotblitz.com", "com.whatsapp"]),
            summary(megler={"version": "0.1.0.845", "arch": "x64"}),
            summary(tier="D64"),
            summary(tier="T4", megler={"version": "0.1.0.845", "arch": "arm64"}),
        ]
        for s in cases:
            with self.assertRaises(approve.ReportError):
                approve.summary_to_run(s, self.devices)


class ApproveTest(unittest.TestCase):
    def call(self, root, text, title=None):
        with contextlib.redirect_stdout(io.StringIO()):
            return approve.approve(text, root, title)

    def test_writes_the_run_and_a_new_app(self):
        with TempCopy() as root:
            s = summary()
            s["app"] = {"package": "org.example.newapp", "name": "New App", "version_name": "2.0"}
            code, out = self.call(root, body(s), "report v1 " + RID)
            self.assertEqual(code, 0, out)
            self.assertEqual((out["created"], out["app_added"], out["path"]), ("true", "true", "data/runs/2026/%s.json" % RID))
            run = sitelib.load_json(os.path.join(root, "data", "runs", "2026", RID + ".json"))
            self.assertEqual(run["package"], "org.example.newapp")
            apps = sitelib.load_json(os.path.join(root, "data", "apps.json"))["apps"]
            self.assertEqual(apps[-1]["name"], "New App")
            self.assertEqual(sitelib.check_repo(sitelib.load_repo(root)).errors, [])
            # Again: nothing new.
            code, out = self.call(root, body(s))
            self.assertEqual((code, out["created"]), (0, "false"))
            self.assertIn("Already in the table", out["message"])

    def test_a_known_app_is_not_added_twice(self):
        with TempCopy() as root:
            code, out = self.call(root, body(summary()))
            self.assertEqual((code, out["created"], out["app_added"]), (0, "true", "false"))
            repo = sitelib.load_repo(root)
            table = sitelib.build_table(repo)
            wot = [a for a in table["apps"] if a["package"] == "app.wotblitz.com"][0]
            self.assertEqual(wot["cells"]["T4"]["run"], RID, "a run on 845 is the latest")
            self.assertEqual(wot["cells"]["T4"]["note_from"], "run", "the 844 assessment no longer speaks")

    def test_refusals_write_nothing(self):
        with TempCopy() as root:
            before = sorted(os.listdir(os.path.join(root, "data", "runs", "2026")))
            for text, title in [(body(summary(status="untested")), None),
                                (body(summary(kind="all", app=["a.b"])), None),
                                (body(summary()), "report v1 " + "c" * 32),
                                ("no json here", None)]:
                code, out = self.call(root, text, title)
                self.assertEqual(code, 2, out)
                self.assertTrue(out["message"].startswith("Not added:"), out)
            self.assertEqual(sorted(os.listdir(os.path.join(root, "data", "runs", "2026"))), before)

    def test_failed_checks_roll_back(self):
        with TempCopy() as root:
            apps_path = os.path.join(root, "data", "apps.json")
            with open(apps_path, encoding="utf-8") as f:
                apps_before = f.read()
            # Break the data elsewhere so the check after writing fails.
            bad = os.path.join(root, "data", "runs", "2026", "lead-20261130-tbank-t4-836.json")
            r = sitelib.load_json(bad)
            r["tier"] = "A64"
            sitelib.write_json(bad, r)
            s = summary()
            s["app"] = {"package": "org.example.newapp", "name": "New App"}
            code, out = self.call(root, body(s))
            self.assertEqual(code, 1, out)
            self.assertFalse(os.path.exists(os.path.join(root, "data", "runs", "2026", RID + ".json")))
            with open(apps_path, encoding="utf-8") as f:
                self.assertEqual(f.read(), apps_before)

    def test_github_output(self):
        with TempCopy() as root:
            path = os.path.join(root, "out.txt")
            old = os.environ.get("GITHUB_OUTPUT")
            os.environ["GITHUB_OUTPUT"] = path
            try:
                body_path = os.path.join(root, "body.md")
                with open(body_path, "w", encoding="utf-8") as f:
                    f.write(body(summary()))
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(approve.main(["--body-file", body_path, "--root", root]), 0)
            finally:
                if old is None:
                    del os.environ["GITHUB_OUTPUT"]
                else:
                    os.environ["GITHUB_OUTPUT"] = old
            with open(path, encoding="utf-8") as f:
                lines = dict(line.rstrip("\n").split("=", 1) for line in f)
            self.assertEqual(lines["created"], "true")
            self.assertEqual(lines["path"], "data/runs/2026/%s.json" % RID)


if __name__ == "__main__":
    unittest.main()
