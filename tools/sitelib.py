"""The site's data: loading it, checking it, and working out the table.

Standard library only, Python 3.9 or later. tools/build.py and tools/approve.py use it; tests/ test it.
"""

import datetime
import hashlib
import json
import os
import re
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# A run's statuses, best first. "untested" is no run at all.
STATUSES = ["works", "caveats", "partial", "broken", "external"]
UNTESTED = "untested"
ORDER = STATUSES + [UNTESTED]
UNTESTED_RANK = len(STATUSES)

# A phone whose model is not known (or whose model string was changed by hand): its class goes by its memory.
UNKNOWN_PHONE = re.compile(r"^Unknown [0-9]+ GB phone$")


# ---------------------------------------------------------------------------------------------------------------------
# JSON files

class DuplicateKey(ValueError):
    pass


def _no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise DuplicateKey("the key %r appears twice" % key)
        out[key] = value
    return out


def parse_json(text):
    """Parses JSON, refusing an object that names a key twice (a hand edit gone wrong)."""
    return json.loads(text, object_pairs_hook=_no_duplicates)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return parse_json(f.read())


def format_json(value):
    """The one way data files are written: two-space indent, UTF-8 as is, a final newline."""
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def write_json(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(format_json(value))


# ---------------------------------------------------------------------------------------------------------------------
# A JSON Schema validator for the part of draft 2020-12 the schemas use. A keyword it does not know is an error in the
# schema, so a schema can never quietly ask for a check that is not made.

class SchemaError(Exception):
    pass


_ANNOTATIONS = {"$schema", "$id", "$comment", "title", "description", "examples", "default", "$defs"}
_KEYWORDS = _ANNOTATIONS | {
    "$ref", "type", "enum", "const", "properties", "required", "additionalProperties", "propertyNames", "items",
    "minItems", "maxItems", "uniqueItems", "pattern", "minLength", "maxLength", "minimum", "maximum", "format",
    "oneOf", "anyOf",
}
_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def _json_type(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _has_type(value, name):
    actual = _json_type(value)
    if name == "number":
        return actual in ("integer", "number")
    if name == "integer" and actual == "number":
        return float(value).is_integer()
    return actual == name


def _same(a, b):
    """JSON equality: true is not 1, 1.0 is 1."""
    ta, tb = _json_type(a), _json_type(b)
    if {ta, tb} <= {"integer", "number"}:
        return a == b
    return ta == tb and json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


class Validator:
    def __init__(self, schema):
        self.root = schema
        self._check_schema(schema, "#")

    def _check_schema(self, schema, where):
        if isinstance(schema, bool):
            return
        if not isinstance(schema, dict):
            raise SchemaError("%s: a schema must be an object" % where)
        for key, sub in schema.items():
            if key not in _KEYWORDS:
                raise SchemaError("%s: the keyword %r is not supported by tools/sitelib.py" % (where, key))
            if key in ("properties", "$defs"):
                for name, s in sub.items():
                    self._check_schema(s, "%s/%s/%s" % (where, key, name))
            elif key in ("items", "additionalProperties", "propertyNames"):
                self._check_schema(sub, "%s/%s" % (where, key))
            elif key in ("oneOf", "anyOf"):
                for i, s in enumerate(sub):
                    self._check_schema(s, "%s/%s/%d" % (where, key, i))
            elif key == "$ref":
                self._resolve(sub)
            elif key == "pattern":
                re.compile(sub)

    def _resolve(self, ref):
        if not ref.startswith("#/"):
            raise SchemaError("only local references are supported: %r" % ref)
        node = self.root
        for part in ref[2:].split("/"):
            if not isinstance(node, dict) or part not in node:
                raise SchemaError("the reference %r leads nowhere" % ref)
            node = node[part]
        return node

    def errors(self, value):
        out = []
        self._check(value, self.root, "$", out)
        return out

    def _check(self, v, s, path, out):
        if s is True:
            return
        if s is False:
            out.append("%s: no value is allowed here" % path)
            return
        if "$ref" in s:
            self._check(v, self._resolve(s["$ref"]), path, out)
        if "type" in s:
            types = s["type"] if isinstance(s["type"], list) else [s["type"]]
            if not any(_has_type(v, t) for t in types):
                out.append("%s: %s where %s is wanted" % (path, _json_type(v), " or ".join(types)))
                return
        if "enum" in s and not any(_same(v, e) for e in s["enum"]):
            out.append("%s: %s is not one of %s" % (path, json.dumps(v, ensure_ascii=False), json.dumps(s["enum"])))
        if "const" in s and not _same(v, s["const"]):
            out.append("%s: %s is not %s" % (path, json.dumps(v, ensure_ascii=False), json.dumps(s["const"])))
        if isinstance(v, str):
            if "minLength" in s and len(v) < s["minLength"]:
                out.append("%s: shorter than %d characters" % (path, s["minLength"]))
            if "maxLength" in s and len(v) > s["maxLength"]:
                out.append("%s: longer than %d characters" % (path, s["maxLength"]))
            if "pattern" in s and not re.search(s["pattern"], v):
                out.append("%s: %r does not match %s" % (path, v, s["pattern"]))
            if s.get("format") == "date":
                ok = bool(_DATE.match(v))
                if ok:
                    try:
                        datetime.date(int(v[:4]), int(v[5:7]), int(v[8:10]))
                    except ValueError:
                        ok = False
                if not ok:
                    out.append("%s: %r is not a date (YYYY-MM-DD)" % (path, v))
        if _json_type(v) in ("integer", "number"):
            if "minimum" in s and v < s["minimum"]:
                out.append("%s: %s is below %s" % (path, v, s["minimum"]))
            if "maximum" in s and v > s["maximum"]:
                out.append("%s: %s is above %s" % (path, v, s["maximum"]))
        if isinstance(v, list):
            if "minItems" in s and len(v) < s["minItems"]:
                out.append("%s: fewer than %d items" % (path, s["minItems"]))
            if "maxItems" in s and len(v) > s["maxItems"]:
                out.append("%s: more than %d items" % (path, s["maxItems"]))
            if s.get("uniqueItems"):
                seen = set()
                for item in v:
                    key = json.dumps(item, sort_keys=True)
                    if key in seen:
                        out.append("%s: %s appears twice" % (path, key))
                    seen.add(key)
            if "items" in s:
                for i, item in enumerate(v):
                    self._check(item, s["items"], "%s[%d]" % (path, i), out)
        if isinstance(v, dict):
            props = s.get("properties", {})
            for name in s.get("required", []):
                if name not in v:
                    out.append("%s: %s is missing" % (path, name))
            for name, item in v.items():
                where = "%s.%s" % (path, name)
                if "propertyNames" in s:
                    sub = []
                    self._check(name, s["propertyNames"], where, sub)
                    if sub:
                        out.append("%s: the name %r is not allowed here" % (where, name))
                        continue
                if name in props:
                    self._check(item, props[name], where, out)
                elif "additionalProperties" in s:
                    extra = s["additionalProperties"]
                    if extra is False:
                        out.append("%s: unknown field" % where)
                    else:
                        self._check(item, extra, where, out)
        if "anyOf" in s or "oneOf" in s:
            key = "oneOf" if "oneOf" in s else "anyOf"
            results = []
            for sub in s[key]:
                errs = []
                self._check(v, sub, path, errs)
                results.append(errs)
            passed = sum(1 for errs in results if not errs)
            if key == "anyOf" and passed == 0 or key == "oneOf" and passed != 1:
                if passed > 1:
                    out.append("%s: matches more than one of the allowed shapes" % path)
                else:
                    # Report the shape the value was meant to have: one whose type it has, with the fewest errors.
                    def wrong_type(errs):
                        return any(e.startswith(path + ": ") and e.endswith(" is wanted") for e in errs)
                    out.extend(min(results, key=lambda errs: (wrong_type(errs), len(errs))))


_validators = {}


def validator(name, root=ROOT):
    """The validator for schemas/<name>.schema.json."""
    path = os.path.join(root, "schemas", name + ".schema.json")
    if path not in _validators:
        _validators[path] = Validator(load_json(path))
    return _validators[path]


# ---------------------------------------------------------------------------------------------------------------------
# Versions, ranks, names

def version_key(version):
    return tuple(int(part) for part in version.split("."))


def rank(status):
    return ORDER.index(status) if status in ORDER else UNTESTED_RANK


def name_key(name):
    """A name folded for comparing where the browser has no collator: no case, no accents."""
    decomposed = unicodedata.normalize("NFKD", name)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


# ---------------------------------------------------------------------------------------------------------------------
# The repository's data

class Problems:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def error(self, where, text):
        self.errors.append("%s: %s" % (where, text))

    def warn(self, where, text):
        self.warnings.append("%s: %s" % (where, text))


def _rel(root, path):
    return os.path.relpath(path, root).replace(os.sep, "/")


def load_repo(root=ROOT):
    """Reads data/, i18n/ and schemas/. Files that cannot be read go to repo['problems'] rather than raising."""
    problems = Problems()
    repo = {"root": root, "problems": problems, "devices": None, "apps": None, "runs": [], "i18n": {}}
    for key, name in (("devices", "devices.json"), ("apps", "apps.json")):
        path = os.path.join(root, "data", name)
        try:
            repo[key] = load_json(path)
        except (OSError, ValueError) as e:
            problems.error("data/" + name, "cannot be read: %s" % e)
    runs_dir = os.path.join(root, "data", "runs")
    for folder, dirs, files in os.walk(runs_dir):
        dirs.sort()
        for name in sorted(files):
            path = os.path.join(folder, name)
            rel = _rel(root, path)
            if name == ".gitkeep":
                continue
            if not name.endswith(".json"):
                problems.error(rel, "only .json files belong in data/runs")
                continue
            try:
                repo["runs"].append((rel, load_json(path)))
            except (OSError, ValueError) as e:
                problems.error(rel, "cannot be read: %s" % e)
    i18n_dir = os.path.join(root, "i18n")
    for name in sorted(os.listdir(i18n_dir)) if os.path.isdir(i18n_dir) else []:
        if not name.endswith(".json"):
            continue
        try:
            repo["i18n"][name[:-5]] = load_json(os.path.join(i18n_dir, name))
        except (OSError, ValueError) as e:
            problems.error("i18n/" + name, "cannot be read: %s" % e)
    return repo


def tier_ids(repo):
    return [t["id"] for t in (repo["devices"] or {}).get("tiers", [])]


def model_tiers(devices):
    """Maps each listed model name to the classes that list it."""
    out = {}
    for tier in devices.get("tiers", []):
        for model in tier.get("models", []):
            out.setdefault(model["name"], []).append(tier["id"])
    return out


def _placeholders(text):
    return set(re.findall(r"\{([a-z]+)\}", text))


def check_i18n(repo, problems):
    langs = repo["i18n"]
    if "en" not in langs:
        problems.error("i18n/en.json", "is missing; English is the language every other falls back to")
        return
    en = langs["en"]

    def walk(base, other, where, code):
        for key, value in other.items():
            if key == "_meta":
                continue
            if key not in base:
                problems.error(where, "%s is not a key of i18n/en.json" % key)
                continue
            if isinstance(base[key], dict):
                if not isinstance(value, dict):
                    problems.error(where, "%s should be a group like in en.json" % key)
                else:
                    walk(base[key], value, where + " " + key, code)
            elif not isinstance(value, str) or not value:
                problems.error(where, "%s should be a non-empty string" % key)
            elif _placeholders(value) != _placeholders(base[key]):
                problems.error(where, "%s has the placeholders %s, en.json has %s"
                               % (key, sorted(_placeholders(value)), sorted(_placeholders(base[key]))))
        for key, value in base.items():
            if key != "_meta" and key not in other:
                problems.warn(where, "%s is not translated (English is shown)" % key)

    for code, strings in sorted(langs.items()):
        where = "i18n/%s.json" % code
        meta = strings.get("_meta")
        if not isinstance(meta, dict) or meta.get("code") != code or not meta.get("name"):
            problems.error(where, '_meta must be {"code": "%s", "name": "<the language\'s own name>"}' % code)
        if not re.match(r"^[a-z]{2,3}(-[A-Z]{2}|-[A-Z][a-z]{3})?$", code):
            problems.error(where, "the file name must be a language tag such as de, pt-BR or zh-CN")
        if code != "en":
            walk(en, strings, where, code)


def check_repo(repo):
    """Schema checks of every file, then the checks across files. Returns the Problems."""
    problems = repo["problems"]
    root = repo["root"]
    devices, apps = repo["devices"], repo["apps"]
    if devices is not None:
        for e in validator("devices", root).errors(devices):
            problems.error("data/devices.json", e)
    if apps is not None:
        for e in validator("apps", root).errors(apps):
            problems.error("data/apps.json", e)
    check_i18n(repo, problems)
    if problems.errors:
        return problems  # The checks below assume well-formed files.

    en = repo["i18n"]["en"]
    tiers = {t["id"]: t for t in devices["tiers"]}
    order = [t["id"] for t in devices["tiers"]]
    if len(set(order)) != len(order):
        problems.error("data/devices.json", "a class is listed twice")
    for tier in devices["tiers"]:
        where = "data/devices.json " + tier["id"]
        if (tier["arch"] == "arm64") != (tier["id"] == "A64"):
            problems.error(where, "A64 and only A64 is the arm64 class")
        if tier["ram_gb"]["min"] > tier["ram_gb"]["max"]:
            problems.error(where, "ram_gb.min is above ram_gb.max")
        if tier["id"] not in en.get("tierNames", {}):
            problems.error(where, "i18n/en.json has no tierNames entry for it")
        for fact in tier["facts"]:
            text = en.get(fact["key"])
            if not isinstance(text, str):
                problems.error(where, "the fact %s is not a string in i18n/en.json" % fact["key"])
            elif ("{n}" in text) != ("n" in fact):
                problems.error(where, "the fact %s and its text in en.json disagree about {n}" % fact["key"])
    models = model_tiers(devices)

    by_package = {}
    for i, app in enumerate(apps["apps"]):
        where = "data/apps.json %s" % app["package"]
        if app["package"] in by_package:
            problems.error(where, "listed twice")
        by_package[app["package"]] = app
        for need in app["needs"]:
            need_id = need if isinstance(need, str) else need["id"]
            text = en.get("needs", {}).get(need_id)
            if text is None:
                problems.error(where, "the need %r has no text in i18n/en.json needs" % need_id)
            elif ("{n}" in text) != (not isinstance(need, str)):
                problems.error(where, "the need %r and its text in en.json disagree about {n}" % need_id)

    seen_ids = {}
    runs_by_app_tier = {}
    for rel, run in repo["runs"]:
        errs = validator("run", root).errors(run)
        for e in errs:
            problems.error(rel, e)
        if errs:
            continue
        parts = rel.split("/")
        if len(parts) != 4 or parts[:2] != ["data", "runs"] or not re.match(r"^[0-9]{4}$", parts[2]):
            problems.error(rel, "a run belongs in data/runs/<yyyy>/<id>.json")
        else:
            if parts[3] != run["id"] + ".json":
                problems.error(rel, "the file name must be the run's id (%s.json)" % run["id"])
            if parts[2] != run["date"][:4]:
                problems.error(rel, "the folder must be the run's year (%s)" % run["date"][:4])
        if run["id"] in seen_ids:
            problems.error(rel, "the id is used by %s too" % seen_ids[run["id"]])
        seen_ids[run["id"]] = rel
        kind = run["id"].split("-", 1)[0] if "-" in run["id"] else None
        if kind in ("lead", "log"):
            n = len(kind) + 1
            if run["source"] != kind:
                problems.error(rel, "a %s-... run has the source %s" % (kind, kind))
            elif run["id"][n:n + 8] != run["date"].replace("-", ""):
                problems.warn(rel, "the id's date is not the run's date")
            if kind == "log" and ("status_confidence" not in run or "status_rule" not in run or not run.get("evidence")):
                problems.error(rel, "a run from a log has status_confidence, status_rule and evidence")
        elif run["source"] != run["id"]:
            problems.error(rel, "a report's run has its report_id as both id and source")
        if run["package"] not in by_package:
            problems.error(rel, "the app %s is not in data/apps.json" % run["package"])
        if run["tier"] not in tiers:
            problems.error(rel, "the class %s is not in data/devices.json" % run["tier"])
        elif tiers[run["tier"]]["arch"] != run["arch"]:
            problems.error(rel, "an %s run cannot be in %s, an %s class" % (run["arch"], run["tier"], tiers[run["tier"]]["arch"]))
        if run["device"] in models and run["tier"] not in models[run["device"]]:
            problems.warn(rel, "%s is listed in %s, the run says %s" % (run["device"], "/".join(models[run["device"]]), run["tier"]))
        elif run["device"] not in models and not UNKNOWN_PHONE.match(run["device"]):
            problems.warn(rel, "the phone %r is not listed in data/devices.json" % run["device"])
        fps = run.get("fps")
        if fps and fps["min"] > fps["max"]:
            problems.error(rel, "fps.min is above fps.max")
        if "confidence_note" in run and not run.get("confidence"):
            problems.error(rel, "confidence_note without confidence")
        runs_by_app_tier.setdefault((run["package"], run["tier"]), []).append(run)

    for app in apps["apps"]:
        where = "data/apps.json %s" % app["package"]
        if not any(key[0] == app["package"] for key in runs_by_app_tier):
            problems.warn(where, "has no runs yet")
        for tier_id, a in sorted(app.get("assessments", {}).items()):
            runs = runs_by_app_tier.get((app["package"], tier_id))
            if not runs:
                problems.error(where, "an assessment for %s, where it has no runs" % tier_id)
                continue
            newest = max(version_key(r["megler"]) for r in runs)
            if version_key(a["as_of"]) > newest:
                problems.error(where, "the %s assessment is as of %s, newer than any run there" % (tier_id, a["as_of"]))
            elif version_key(a["as_of"]) < newest:
                problems.warn(where, "the %s assessment (as of %s) is older than the latest run there and is not shown"
                              % (tier_id, a["as_of"]))
    return problems


# ---------------------------------------------------------------------------------------------------------------------
# The table

# How much a status tells of what a version cannot do, for picking a cell's run among one version's runs: a problem
# someone found outweighs a run that did not meet it, and a refusal outside Megler (a server, a protection, Play
# Integrity) outweighs nothing that Megler itself did.
CELL_WEIGHT = {"broken": 4, "partial": 3, "caveats": 2, "works": 1, "external": 0}


def latest_run(runs):
    """The run a cell shows: the newest Megler version; on that version the run that found the most (broken over partial
    over caveats over works; external last, as it says nothing of Megler), so a quick look that saw nothing wrong never
    hides a problem another user found on the same version; then the later day; then the id, so the choice never
    depends on file order."""
    return max(runs, key=lambda r: (version_key(r["megler"]), CELL_WEIGHT.get(r["status"], 0), r["date"], r["id"]))


def history_order(runs):
    """Newest first: by day, then by Megler version, then by id."""
    return sorted(runs, key=lambda r: (r["date"], version_key(r["megler"]), r["id"]), reverse=True)


def compute_cell(runs, assessment=None):
    """What a cell of the table shows for one app in one class, from its runs there and the optional assessment."""
    latest = latest_run(runs)
    same_version = [r for r in runs if r["megler"] == latest["megler"]]
    graphics = sorted({r["graphics"] for r in same_version if r.get("graphics")})
    current = assessment is not None and version_key(assessment["as_of"]) >= version_key(latest["megler"])
    cell = {
        "status": latest["status"],
        "megler": latest["megler"],
        "graphics": graphics,
        "flags": list(latest.get("flags", [])),
        "settings": list(latest.get("settings", [])),
        "note": latest["notes"],
        "note_from": "run",
        "fix": None,
        "run": latest["id"],
        "date": latest["date"],
    }
    if current:
        cell["note"] = assessment["note"]
        cell["note_from"] = "assessment"
        for key in ("status", "graphics", "flags", "settings"):
            if key in assessment:
                cell[key] = list(assessment[key]) if isinstance(assessment[key], list) else assessment[key]
    fix = (assessment or {}).get("fix")
    if fix:
        if fix["state"] == "awaiting-check" and version_key(fix["megler"]) > version_key(latest["megler"]):
            cell["fix"] = dict(fix)
        elif fix["state"] == "in-progress" and current:
            cell["fix"] = dict(fix)
    return cell


def app_ranks(cells, tier_order):
    """The keys the page sorts by. best: the best status in any class (untested last). worst: the worst status any
    class has seen, problems first (external, broken, partial, caveats, works), untested last."""
    ranks = [rank(cells[t]["status"]) for t in tier_order if t in cells]
    best = min(ranks) if ranks else UNTESTED_RANK
    worst = (len(STATUSES) - 1 - max(ranks)) if ranks else UNTESTED_RANK
    return best, worst


def sort_apps(apps, mode, tier=None):
    """The page's orders, for the tests (web/app.js does the same; without Intl.Collator it compares name_key too).
    mode: best, worst, name, pkg (without case). tier: sort by that class's cell only."""
    def tier_rank(app):
        cell = app["cells"].get(tier)
        return rank(cell["status"]) if cell else UNTESTED_RANK

    def pkg(app):
        return (app["package"].lower(), app["package"])

    def key(app):
        if mode == "pkg":
            return pkg(app)
        if mode == "name":
            return (app["name_key"],) + pkg(app)
        if tier:
            r = tier_rank(app)
            k = r if mode == "best" else (UNTESTED_RANK if r == UNTESTED_RANK else len(STATUSES) - 1 - r)
        else:
            k = app["rank_best"] if mode == "best" else app["rank_worst"]
        return (k, app["name_key"]) + pkg(app)

    return sorted(apps, key=key)


def _public_run(run):
    out = {k: v for k, v in run.items() if k != "package"}
    return out


def build_table(repo):
    """data.json: the classes, then every app with its cells (the latest run per class, with the assessment where it
    still speaks) and its whole history, newest first."""
    devices, apps = repo["devices"], repo["apps"]
    order = tier_ids(repo)
    runs = [run for _, run in repo["runs"]]
    out_apps = []
    for app in sorted(apps["apps"], key=lambda a: a["package"]):
        mine = [r for r in runs if r["package"] == app["package"]]
        cells, latest = {}, {}
        for tier_id in order:
            here = [r for r in mine if r["tier"] == tier_id]
            if here:
                cells[tier_id] = compute_cell(here, app.get("assessments", {}).get(tier_id))
                latest[tier_id] = cells[tier_id]["run"]
        best, worst = app_ranks(cells, order)
        entry = {
            "package": app["package"],
            "name": app["name"],
            "name_key": name_key(app["name"]),
            "aliases": list(app.get("aliases", [])),
            "category": app["category"],
            "needs": [n if isinstance(n, dict) else {"id": n} for n in app["needs"]],
            "abis": app.get("abis"),
            "rank_best": best,
            "rank_worst": worst,
            "cells": cells,
            "latest": latest,
            "history": [_public_run(r) for r in history_order(mine)],
        }
        if app.get("confidence"):
            entry["confidence"] = app["confidence"]
        out_apps.append(entry)
    languages = [{"code": code, "name": strings["_meta"]["name"]} for code, strings in sorted(repo["i18n"].items())]
    languages.sort(key=lambda l: (l["code"] != "en", l["code"]))
    dates = [r["date"] for r in runs]
    return {
        "format": 1,
        "updated": max(dates) if dates else None,
        "statuses": ORDER,
        "languages": languages,
        "tiers": devices["tiers"],
        "apps": out_apps,
    }


def content_hash(*texts):
    h = hashlib.sha256()
    for t in texts:
        h.update(t.encode("utf-8") if isinstance(t, str) else t)
        h.update(b"\0")
    return h.hexdigest()[:12]
