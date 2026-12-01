#!/usr/bin/env python3
"""Turns an approved report issue into a run file.

    python tools/approve.py --body-file BODY.md [--title TITLE] [--root DIR]

The issue's body carries the report's summary (protocol v1, see README.md) in a ```json block. This script takes the
first such block whose object has "v": 1 and a report_id, checks it against schemas/report-summary.schema.json, writes
data/runs/<yyyy>/<report_id>.json (adding the app to data/apps.json when the table does not have it yet), and checks
the whole data set again. When that check fails, nothing stays written.

Exit status: 0 the run was written or was already there; 2 the report cannot become a run (the reason is printed);
1 the data checks failed with the new run. With GITHUB_OUTPUT set, it also writes created, path, package, app_added
and message there for the workflow.

Standard library only.
"""

import argparse
import datetime
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitelib  # noqa: E402

_FENCE = re.compile(r"```[ \t]*json[ \t]*\r?\n(.*?)\r?\n[ \t]*```", re.S | re.I)
_FLAG = re.compile(r"^[a-z0-9][a-z0-9._=:+-]*$")
_OS_BUILD = re.compile(r"^10\.0\.[0-9]{5}(\.[0-9]+)?$")
_ARCH = {"arm": "arm", "arm32": "arm", "armv7": "arm", "arm64": "arm64", "aarch64": "arm64"}
_GRAPHICS = {"angle": "ANGLE", "mesa": "Mesa"}
NO_COMMENT = "Reported from Megler without a comment."


class ReportError(Exception):
    """The report cannot become a run; the message says why, for the issue comment."""


def extract_summary(body):
    """The first ```json block that holds a v1 summary."""
    found_json = False
    for m in _FENCE.finditer(body or ""):
        found_json = True
        try:
            value = sitelib.parse_json(m.group(1))
        except ValueError:
            continue
        if isinstance(value, dict) and value.get("v") == 1 and "report_id" in value:
            return value
    raise ReportError("the issue has no ```json block with a v1 report summary"
                      if not found_json else "no ```json block in the issue is a v1 report summary")


def device_name(device, tier, devices):
    """The model as data/devices.json names it, when exactly one listed model in the report's class matches the
    product code or name Windows gave; otherwise that string as it came. (A phone given a later Windows than its maker
    gave it may report another model's code, so a match in another class does not count.)"""
    raw = " ".join(part for part in (device.get("manufacturer"), device.get("model")) if part).strip()
    text = raw.upper()
    names = set()
    for t in devices["tiers"]:
        if t["id"] != tier:
            continue
        for model in t["models"]:
            hit = model["name"].upper() in text
            for code in model.get("codes", []):
                if re.search(r"(^|[^A-Z0-9])" + re.escape(code.upper()) + r"($|[^0-9])", text):
                    hit = True
            if hit:
                names.add(model["name"])
    if len(names) == 1:
        return names.pop()
    return re.sub(r"\s+", " ", raw)[:120] or "unknown"


def clean_text(text, limit):
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit].rstrip()


def utc_day(created):
    try:
        when = datetime.datetime.fromisoformat(created.replace("Z", "+00:00"))
    except ValueError:  # Python before 3.11 takes only some fractions of a second
        return created[:10]
    return when.astimezone(datetime.timezone.utc).date().isoformat()


def summary_to_run(summary, devices):
    """The run file for a checked summary. Raises ReportError when the summary cannot be a run in this table."""
    rid = summary["report_id"]
    if summary["kind"] != "app" or not isinstance(summary["app"], dict):
        raise ReportError("an all-logs report covers several apps; add their runs by hand")
    tiers = dict((t["id"], t) for t in devices["tiers"])
    tier = summary["tier"]
    if tier not in tiers:
        raise ReportError("the class %r is not one of the table's (%s)" % (tier, ", ".join(tiers)))
    arch = _ARCH.get(str(summary["megler"]["arch"]).strip().lower())
    if arch is None:
        raise ReportError("only Windows 10 Mobile runs (arm, arm64) go in the table; this Megler is %r"
                          % summary["megler"]["arch"])
    if tiers[tier]["arch"] != arch:
        raise ReportError("an %s Megler cannot run in %s" % (arch, tier))
    app = summary["app"]
    os_version = str((summary.get("os") or {}).get("version") or "").strip()
    flags = []
    for flag in summary.get("flags") or []:
        flag = str(flag).strip().lower()
        if _FLAG.match(flag) and len(flag) <= 80 and flag not in flags:
            flags.append(flag)
    run = {
        "id": rid,
        "package": app["package"],
        "app_version": clean_text(app.get("version_name"), 100) or None,
    }
    if isinstance(app.get("version_code"), int):
        run["app_version_code"] = app["version_code"]
    run.update({
        "megler": summary["megler"]["version"],
        "device": device_name(summary["device"], tier, devices),
        "tier": tier,
        "os_build": os_version if _OS_BUILD.match(os_version) else None,
        "arch": arch,
        "graphics": _GRAPHICS.get(str(summary.get("graphics") or "").strip().lower()),
        "status": summary["status"],
        "flags": flags,
        "notes": clean_text(summary.get("comment"), 1000) or NO_COMMENT,
        "date": utc_day(summary["created"]),
        "source": rid,
    })
    return run


def new_app_entry(summary):
    app = summary["app"]
    name = clean_text(app.get("name"), 100) or app["package"]
    return {
        "package": app["package"],
        "name": name,
        "category": "app",
        "needs": [],
        "confidence": {"category": "unverified"},
        "confidence_note": "Added from report %s; the name is as Megler sent it and the category was not checked."
                           % summary["report_id"],
    }


def _output(values):
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as f:
        for key, value in values.items():
            f.write("%s=%s\n" % (key, re.sub(r"[\r\n]+", " ", str(value))))


def approve(body, root, title=None):
    """Returns (exit status, outputs)."""
    out = {"created": "false", "path": "", "package": "", "app_added": "false", "message": ""}
    try:
        summary = extract_summary(body)
        errors = sitelib.validator("report-summary", root).errors(summary)
        if errors:
            raise ReportError("the summary does not match schemas/report-summary.schema.json: " + "; ".join(errors[:5]))
        rid = summary["report_id"]
        if title:
            ids = re.findall(r"\b[0-9a-f]{32}\b", title)
            if ids and rid not in ids:
                raise ReportError("the title names another report than the summary (%s)" % rid)
        devices = sitelib.load_json(os.path.join(root, "data", "devices.json"))
        run = summary_to_run(summary, devices)
    except ReportError as e:
        out["message"] = "Not added: %s." % e
        return 2, out

    rel = "data/runs/%s/%s.json" % (run["date"][:4], run["id"])
    path = os.path.join(root, *rel.split("/"))
    out.update(path=rel, package=run["package"])
    if os.path.exists(path):
        out["message"] = "Already in the table as %s." % rel
        return 0, out

    apps_path = os.path.join(root, "data", "apps.json")
    with open(apps_path, encoding="utf-8") as f:
        apps_text = f.read()
    apps = sitelib.parse_json(apps_text)
    added = not any(a["package"] == run["package"] for a in apps["apps"])
    if added:
        apps["apps"].append(new_app_entry(summary))
        sitelib.write_json(apps_path, apps)
    sitelib.write_json(path, run)

    repo = sitelib.load_repo(root)
    problems = sitelib.check_repo(repo)
    if problems.errors:
        os.remove(path)
        with open(apps_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(apps_text)
        out["message"] = "Not added: the data checks failed: " + "; ".join(problems.errors[:5])
        return 1, out
    out.update(created="true", app_added="true" if added else "false",
               message="Added as %s%s." % (rel, " (a new app in data/apps.json)" if added else ""))
    return 0, out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--body-file", required=True, help="the issue's body")
    parser.add_argument("--title", default=None, help="the issue's title, checked against the report_id when it has one")
    parser.add_argument("--root", default=sitelib.ROOT, help="the repository (default: the one this script is in)")
    args = parser.parse_args(argv)
    with open(args.body_file, encoding="utf-8") as f:
        body = f.read()
    status, out = approve(body, args.root, args.title)
    print(out["message"])
    _output(out)
    return status


if __name__ == "__main__":
    sys.exit(main())
