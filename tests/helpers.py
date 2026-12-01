"""Shared bits of the tests: the repository's paths and small data sets built in memory."""

import copy
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import sitelib  # noqa: E402

REAL = sitelib.load_repo(ROOT)


def run(id_suffix="a", **fields):
    """A valid lead run of com.example.app on the HP Elite x3 (T4), changed by fields."""
    date = fields.get("date", "2026-11-30")
    out = {
        "id": "lead-%s-example-%s" % (date.replace("-", ""), id_suffix),
        "package": "com.example.app",
        "app_version": None,
        "megler": "0.1.0.844",
        "device": "HP Elite x3",
        "tier": "T4",
        "os_build": "10.0.15254",
        "arch": "arm",
        "graphics": "ANGLE",
        "status": "works",
        "notes": "Runs.",
        "date": date,
        "source": "lead",
    }
    out.update(fields)
    return out


def app(package="com.example.app", **fields):
    out = {"package": package, "name": "Example", "category": "app", "needs": []}
    out.update(fields)
    return out


def repo(apps=None, runs=None, i18n=None, devices=None):
    """A repository in memory: the real devices and translations, the given apps and runs. runs: run dicts (each
    filed at its canonical path) or (path, run) pairs."""
    pairs = []
    for r in runs or []:
        if isinstance(r, tuple):
            pairs.append(r)
        else:
            pairs.append(("data/runs/%s/%s.json" % (r["date"][:4], r["id"]), r))
    return {
        "root": ROOT,
        "problems": sitelib.Problems(),
        "devices": copy.deepcopy(devices if devices is not None else REAL["devices"]),
        "apps": {"apps": copy.deepcopy(apps if apps is not None else [app()])},
        "runs": copy.deepcopy(pairs),
        "i18n": copy.deepcopy(i18n if i18n is not None else REAL["i18n"]),
    }


def checked(r):
    return sitelib.check_repo(r)


class TempCopy:
    """A copy of the repository's files (without site/ and .git) to change on disk."""

    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix="megler-site-test-")
        for name in ("schemas", "i18n", "web", "data"):
            shutil.copytree(os.path.join(ROOT, name), os.path.join(self.dir, name))
        return self.dir

    def __exit__(self, *exc):
        shutil.rmtree(self.dir, ignore_errors=True)
