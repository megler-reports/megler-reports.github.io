"""The page's code stays within what old browsers run (Edge on Windows 10 Mobile), its strings exist, and its sorting
matches tools/sitelib.py. Runs tests/test_app.js under Node when Node is installed."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from helpers import REAL, ROOT, sitelib

WEB = os.path.join(ROOT, "web")
NODE = shutil.which("node")


def read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        return f.read()


_REGEX_BEFORE = set("(,=:[!&|?{};+-*%<>~^")
_REGEX_WORDS = ("return", "typeof", "case", "in", "of", "delete", "void", "throw", "new")


def js_code_only(src):
    """The source with comments, strings and regular expressions blanked out, so checks see only code."""
    out, i, n = [], 0, len(src)
    last = ""  # the last significant code character or word
    while i < n:
        c, nxt = src[i], src[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if c == "/" and nxt == "*":
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
            continue
        if c in "'\"`":
            j = i + 1
            while j < n and src[j] != c:
                j += 2 if src[j] == "\\" else 1
            out.append(c + " " + (c if c != "`" else "`"))  # keep template quotes visible to the checks
            i = j + 1
            last = "a"
            continue
        regex_ok = last == "" or last in _REGEX_BEFORE or any(last == w for w in _REGEX_WORDS)
        if c == "/" and regex_ok:
            j, in_class = i + 1, False
            while j < n and (src[j] != "/" or in_class):
                if src[j] == "\\":
                    j += 1
                elif src[j] == "[":
                    in_class = True
                elif src[j] == "]":
                    in_class = False
                j += 1
            j += 1
            while j < n and src[j].isalpha():
                j += 1
            out.append("/r/")
            i = j
            last = "a"
            continue
        if c.isalnum() or c in "_$":
            j = i
            while j < n and (src[j].isalnum() or src[j] in "_$"):
                j += 1
            last = src[i:j]
            out.append(last)
            i = j
            continue
        if not c.isspace():
            last = c
        out.append(c)
        i += 1
    return "".join(out)


FORBIDDEN_JS = [
    (r"=>", "arrow function"),
    (r"`", "template literal"),
    (r"\blet\b", "let"),
    (r"\bconst\b", "const"),
    (r"\bclass\b", "class"),
    (r"\.\.\.", "spread or rest"),
    (r"\?\.(?![0-9])", "optional chaining"),
    (r"\?\?", "nullish coalescing"),
    (r"\bfor\s*\([^)]*\bof\b", "for-of"),
    (r"\basync\b|\bawait\b|\byield\b", "async functions or generators"),
    (r"\bPromise\b|\bfetch\s*\(", "Promise or fetch"),
    (r"\bnew\s+(Set|Map|WeakMap|Proxy)\b|\bSymbol\b", "ES2015 built-ins"),
    (r"\.(closest|includes|startsWith|endsWith|padStart|find|findIndex|entries|forEach)\s*\(", "a method old Edge lacks or NodeLists lack"),
    (r"\b(Array\.from|Object\.assign|Object\.entries|Object\.values|Number\.isNaN)\b", "ES2015+ static methods"),
    (r"\.dataset\b", "dataset (use getAttribute)"),
]


class Es5Test(unittest.TestCase):
    def test_the_blanker_sees_through_strings_and_regexes(self):
        code = js_code_only("var a = 'x => y'; /* let */ var r = /[`'\"]/g; // const\nvar b = a / 2 / 3;")
        self.assertNotIn("=>", code)
        self.assertNotIn("let", code)
        self.assertNotIn("const", code)
        self.assertNotIn("`", code)
        self.assertIn("a / 2 / 3", code)
        self.assertIn("`", js_code_only("var t = `x${1}`;"))

    def test_app_js_is_es5(self):
        code = js_code_only(read("app.js"))
        for pattern, what in FORBIDDEN_JS:
            m = re.search(pattern, code)
            self.assertIsNone(m, "web/app.js uses %s: ...%s..." % (what, code[max(0, m.start() - 40):m.end() + 40] if m else ""))

    def test_strings_the_page_uses_exist_in_english(self):
        src = read("app.js")
        en = REAL["i18n"]["en"]
        keys = set(re.findall(r"\btr\('([A-Za-z0-9]+)'\)", src))
        keys |= set(re.findall(r"'(h[A-Z][A-Za-z]+)'", src))  # the history table's headings
        self.assertTrue(keys)
        for key in keys:
            self.assertIsInstance(en.get(key), str, key)
        for group in re.findall(r"\btrIn\('([A-Za-z]+)'", src):
            self.assertIsInstance(en.get(group), dict, group)
        for key in re.findall(r'data-i="([A-Za-z0-9]+)"', read("index.html")):
            self.assertIsInstance(en.get(key), str, key)
        for t in REAL["devices"]["tiers"]:
            for fact in t["facts"]:
                self.assertIsInstance(en.get(fact["key"]), str, fact["key"])


class CssTest(unittest.TestCase):
    def test_no_layout_features_old_edge_lacks(self):
        css = re.sub(r"/\*.*?\*/", "", read("style.css"), flags=re.S)
        for pattern, what in [
            (r"(?<![-\w])gap\s*:", "gap (flex gap breaks old Edge's spacing; use margins)"),
            (r"display\s*:\s*(-ms-)?grid", "grid"),
            (r"\b(clamp|min|max)\(", "math functions"),
            (r"(?<![-\w])inset\s*:", "inset"),
            (r"aspect-ratio", "aspect-ratio"),
            (r":(is|where|has)\(", "newer selectors"),
        ]:
            self.assertIsNone(re.search(pattern, css), what)

    def test_newer_selectors_stand_alone(self):
        """A selector an old browser does not know drops its whole rule, so it never shares a rule with others."""
        css = re.sub(r"/\*.*?\*/", "", read("style.css"), flags=re.S)
        for selector in re.findall(r"([^{}]+)\{", css):
            if ":focus-visible" in selector:
                self.assertNotIn(",", selector, selector)


@unittest.skipUnless(NODE, "Node is not installed")
class NodeTest(unittest.TestCase):
    def node(self, *args):
        return subprocess.run([NODE] + list(args), cwd=ROOT, capture_output=True, text=True, encoding="utf-8")

    def test_app_js_parses(self):
        res = self.node("--check", os.path.join(WEB, "app.js"))
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_unit_tests_under_node(self):
        res = self.node(os.path.join(ROOT, "tests", "test_app.js"))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_the_page_sorts_like_sitelib(self):
        table = sitelib.build_table(REAL)
        folder = tempfile.mkdtemp(prefix="megler-site-sort-")
        try:
            path = os.path.join(folder, "data.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(table, f, ensure_ascii=False)
            res = self.node(os.path.join(ROOT, "tests", "test_app.js"), "--orders", path)
            self.assertEqual(res.returncode, 0, res.stderr)
            orders = json.loads(res.stdout)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        for key, packages in orders.items():
            mode, tier = (key.split(":") + [""])[:2]
            expected = [a["package"] for a in sitelib.sort_apps(table["apps"], mode, tier or None)]
            self.assertEqual(packages, expected, key)


if __name__ == "__main__":
    unittest.main()
