"""tools/build.py: the CSS fallbacks, the page template, and a whole build."""

import contextlib
import io
import json
import os
import re
import shutil
import tempfile
import unittest

from helpers import REAL, ROOT, TempCopy, sitelib

import build  # noqa: E402  (tools/ is on sys.path through helpers)


class CssFallbackTest(unittest.TestCase):
    def test_a_plain_declaration_goes_first(self):
        css = ":root { --fg: #111; --line: #ccc; }\n@media (prefers-color-scheme: dark) { :root { --fg: #eee; } }\n" \
              "body { color: var(--fg); border: 1px solid var(--line); }\n.x{color:var(--fg)}\n"
        out = build.css_with_fallbacks(css)
        self.assertIn("color: #111; color: var(--fg);", out)
        self.assertIn("border: 1px solid #ccc; border: 1px solid var(--line);", out)
        self.assertIn("color: #111; color: var(--fg)}", out)
        self.assertIn(":root { --fg: #eee; }", out, "custom property definitions stay as they are")

    def test_values_that_refer_to_others_resolve(self):
        out = build.css_with_fallbacks(":root { --a: #123; --b: var(--a); }\np { color: var(--b); }")
        self.assertIn("color: #123; color: var(--b);", out)

    def test_an_unknown_property_is_an_error(self):
        with self.assertRaises(ValueError):
            build.css_with_fallbacks(":root { --a: #123; }\np { color: var(--nope); }")

    def test_the_real_stylesheet_has_a_fallback_for_every_var(self):
        with open(os.path.join(ROOT, "web", "style.css"), encoding="utf-8") as f:
            out = build.css_with_fallbacks(f.read())
        tail = out[out.index("}") + 1:]
        uses = re.findall(r"(?<![-\w])([a-z][a-z-]*)\s*:\s*[^;{}]*\bvar\(", tail)
        self.assertTrue(uses)
        for m in re.finditer(r"(?<![-\w])([a-z][a-z-]*)\s*:\s*([^;{}]*\bvar\([^;{}]*)", tail):
            before = tail[:m.start()].rstrip()
            self.assertTrue(before.endswith(";"), m.group(0))
            prev = before[:-1].rsplit(";", 1)[-1].rsplit("{", 1)[-1].strip()
            self.assertTrue(prev.startswith(m.group(1) + ":") and "var(" not in prev, (prev, m.group(0)))


class TemplateTest(unittest.TestCase):
    TEMPLATE = ('<html><h1 data-i="title"></h1><p class="x" data-i="lede"></p><a href="@@REPO@@" data-i="sourceLink"></a>'
                '<link href="s.css?v=@@BUILD@@">@@DATA@@</html>')

    def test_english_text_data_and_build_id_go_in(self):
        en = {"title": "A & B", "lede": "<b>", "sourceLink": "Source"}
        page = build.render_index(self.TEMPLATE, en, '{"x":"<\\/script>"}', "{}", "abc123")
        self.assertIn('<h1 data-i="title">A &amp; B</h1>', page)
        self.assertIn('<p class="x" data-i="lede">&lt;b&gt;</p>', page)
        self.assertIn('href="%s"' % build.REPO_URL, page)
        self.assertIn("s.css?v=abc123", page)
        self.assertIn('id="megler-data">{"x":"<\\/script>"}</script>', page)

    def test_a_missing_string_or_placeholder_fails(self):
        with self.assertRaises(ValueError):
            build.render_index(self.TEMPLATE, {"title": "T"}, "{}", "{}", "b")
        with self.assertRaises(ValueError):
            build.render_index("<p></p>", {}, "{}", "{}", "b")

    def test_script_json_cannot_close_the_element(self):
        text = build._script_json({"notes": "</script><script>alert(1)</script> <!--"})
        self.assertNotIn("</", text)
        self.assertNotIn("<!--", text)
        self.assertEqual(json.loads(text)["notes"], "</script><script>alert(1)</script> <!--")


class WholeBuildTest(unittest.TestCase):
    def test_build_writes_the_site(self):
        out = tempfile.mkdtemp(prefix="megler-site-out-")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                code = build.main(["--out", out])
            self.assertEqual(code, 0)
            for name in ("index.html", "app.js", "style.css", "data.json"):
                self.assertTrue(os.path.isfile(os.path.join(out, name)), name)
            self.assertEqual(sorted(os.listdir(os.path.join(out, "i18n"))), sorted(c + ".json" for c in REAL["i18n"]))
            with open(os.path.join(out, "data.json"), encoding="utf-8") as f:
                data = json.load(f)
            with open(os.path.join(out, "index.html"), encoding="utf-8") as f:
                page = f.read()
            embedded = re.search(r'<script type="application/json" id="megler-data">(.*?)</script>', page, re.S).group(1)
            self.assertEqual(json.loads(embedded), data)
            self.assertIn("app.js?v=%s" % data["build"], page)
            self.assertNotIn("@@", page)
            self.assertIn('<h1 data-i="title">Megler compatibility</h1>', page)
        finally:
            shutil.rmtree(out, ignore_errors=True)

    def test_bad_data_stops_the_build(self):
        with TempCopy() as root:
            path = os.path.join(root, "data", "runs", "2026", "lead-20261201-wotblitz-t4-844-angle.json")
            r = sitelib.load_json(path)
            r["status"] = "fine"
            sitelib.write_json(path, r)
            out = os.path.join(root, "site")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(build.main(["--root", root, "--out", out]), 1)
            self.assertFalse(os.path.exists(out))

    def test_format_rewrites_the_canonical_layout(self):
        with TempCopy() as root:
            path = os.path.join(root, "data", "apps.json")
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f)
            self.assertEqual(build.format_files(root), ["data/apps.json"])
            self.assertEqual(build.format_files(root), [])

    def test_report_counts(self):
        p = sitelib.Problems()
        p.warn("x", "y")
        sink = io.StringIO()
        self.assertFalse(build.report(p, False, sink))
        self.assertTrue(build.report(p, True, sink))


if __name__ == "__main__":
    unittest.main()
