#!/usr/bin/env python3
"""Checks the data and builds the page.

    python tools/build.py              check, then build into site/
    python tools/build.py --check      check only
    python tools/build.py --strict     warnings fail too (to tidy up by hand; the workflows do not use it, since
                                       a new run makes an older assessment stale, which is a warning)
    python tools/build.py --format     rewrite data files in the one canonical layout, then check
    python tools/build.py --out DIR    build somewhere else

Standard library only. Exit status 1 when the data has errors (or warnings, with --strict).
"""

import argparse
import html
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitelib  # noqa: E402

REPO_URL = "https://github.com/megler-reports/megler-reports.github.io"


# ---------------------------------------------------------------------------------------------------------------------
# CSS for old browsers: Edge before EdgeHTML 15 has no custom properties, so every declaration that uses var(--x) gets
# a plain one before it with the light theme's value. Browsers with custom properties take the second.

_ROOT_BLOCK = re.compile(r":root\s*\{([^}]*)\}")
_CUSTOM = re.compile(r"(--[A-Za-z0-9-]+)\s*:\s*([^;]+);")
_USES_VAR = re.compile(r"(?<![-\w])([a-z][a-z-]*)\s*:\s*([^;{}]*\bvar\(--[^;{}]*?)\s*(?=[;}])")
_VAR = re.compile(r"var\(\s*(--[A-Za-z0-9-]+)\s*(?:,\s*([^()]*))?\)")


def css_with_fallbacks(css):
    block = _ROOT_BLOCK.search(css)
    if not block:
        return css
    values = dict((name, value.strip()) for name, value in _CUSTOM.findall(block.group(1)))

    def resolve(text, depth=0):
        if depth > 10:
            raise ValueError("custom properties refer to each other in a loop")

        def one(m):
            name, fallback = m.group(1), m.group(2)
            if name in values:
                return resolve(values[name], depth + 1)
            if fallback is not None:
                return fallback.strip()
            raise ValueError("var(%s) has no value in the first :root block" % name)
        return _VAR.sub(one, text)

    def add(m):
        prop, value = m.group(1), m.group(2)
        return "%s: %s; %s: %s" % (prop, resolve(value), prop, value)

    head, tail = css[:block.end()], css[block.end():]
    return head + _USES_VAR.sub(add, tail)


# ---------------------------------------------------------------------------------------------------------------------
# The page

def _script_json(value):
    """JSON for a <script type="application/json"> element: "</" cannot end the element early, nor "<!--" change how
    the parser reads it. Both stay valid JSON: <\\/ and \\u003c."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return text.replace("</", "<\\/").replace("<!--", "\\u003c!--")


_DATA_I = re.compile(r'(<([a-z0-9]+)\b[^>]*\bdata-i="([A-Za-z0-9]+)"[^>]*>)(</\2>)')


def render_index(template, en, data_text, en_text, build):
    """Fills the template: English text into data-i elements (for browsers without script and for search engines),
    the data and the English strings as JSON, the build id for cache busting."""
    def fill(m):
        value = en.get(m.group(3))
        if not isinstance(value, str):
            raise ValueError("index.html: data-i=%r has no string in i18n/en.json" % m.group(3))
        return m.group(1) + html.escape(value, quote=False) + m.group(4)

    page = _DATA_I.sub(fill, template)
    blobs = ('<script type="application/json" id="megler-data">%s</script>\n'
             '<script type="application/json" id="megler-i18n-en">%s</script>') % (data_text, en_text)
    for key, value in (("@@DATA@@", blobs), ("@@BUILD@@", build), ("@@REPO@@", REPO_URL)):
        if key not in page:
            raise ValueError("index.html: %s is missing" % key)
        page = page.replace(key, value)
    return page


def build_site(repo, out_dir):
    root = repo["root"]
    web = os.path.join(root, "web")
    table = sitelib.build_table(repo)
    with open(os.path.join(web, "app.js"), encoding="utf-8") as f:
        app_js = f.read()
    with open(os.path.join(web, "style.css"), encoding="utf-8") as f:
        style = css_with_fallbacks(f.read())
    with open(os.path.join(web, "index.html"), encoding="utf-8") as f:
        template = f.read()
    i18n = dict((code, json.dumps(strings, ensure_ascii=False, separators=(",", ":")))
                for code, strings in repo["i18n"].items())
    build = sitelib.content_hash(json.dumps(table, sort_keys=True), app_js, style, template,
                                 *[i18n[c] for c in sorted(i18n)])
    table["build"] = build
    data_text = json.dumps(table, ensure_ascii=False, separators=(",", ":"))

    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(os.path.join(out_dir, "i18n"))

    def write(name, text):
        with open(os.path.join(out_dir, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    write("index.html", render_index(template, repo["i18n"]["en"], _script_json(table), _script_json(repo["i18n"]["en"]), build))
    write("app.js", app_js)
    write("style.css", style)
    write("data.json", data_text + "\n")
    for code, text in i18n.items():
        write(os.path.join("i18n", code + ".json"), text + "\n")
    return table


# ---------------------------------------------------------------------------------------------------------------------

def format_files(root):
    """Rewrites every data file in the canonical layout. Returns the files that changed."""
    changed = []
    paths = [os.path.join(root, "data", "devices.json"), os.path.join(root, "data", "apps.json")]
    for folder, _, files in os.walk(os.path.join(root, "data", "runs")):
        paths += [os.path.join(folder, n) for n in files if n.endswith(".json")]
    paths += [os.path.join(root, "i18n", n) for n in os.listdir(os.path.join(root, "i18n")) if n.endswith(".json")]
    for path in sorted(paths):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        canonical = sitelib.format_json(sitelib.parse_json(text))
        if text != canonical:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(canonical)
            changed.append(os.path.relpath(path, root).replace(os.sep, "/"))
    return changed


def report(problems, strict, out=None):
    out = out or sys.stdout
    for e in problems.errors:
        print("error: " + e, file=out)
    for w in problems.warnings:
        print("warning: " + w, file=out)
    failed = bool(problems.errors) or (strict and bool(problems.warnings))
    print("%d errors, %d warnings%s" % (len(problems.errors), len(problems.warnings),
                                       " (strict: warnings count)" if strict and problems.warnings else ""), file=out)
    return failed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=sitelib.ROOT, help="the repository (default: the one this script is in)")
    parser.add_argument("--out", default=None, help="where to build (default: <root>/site)")
    parser.add_argument("--check", action="store_true", help="check the data, build nothing")
    parser.add_argument("--strict", action="store_true", help="fail on warnings too")
    parser.add_argument("--format", action="store_true", help="rewrite data files canonically first")
    args = parser.parse_args(argv)

    if args.format:
        for path in format_files(args.root):
            print("formatted " + path)
    repo = sitelib.load_repo(args.root)
    problems = sitelib.check_repo(repo)
    if report(problems, args.strict):
        return 1
    if args.check:
        return 0
    out_dir = args.out or os.path.join(args.root, "site")
    table = build_site(repo, out_dir)
    print("built %s: %d apps, %d runs, %d languages" % (out_dir, len(table["apps"]), len(repo["runs"]), len(repo["i18n"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
