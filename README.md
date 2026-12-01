# Megler compatibility

The table at **https://megler-reports.github.io/** shows how Android apps run on
[Megler](https://github.com/Computershik73/megler-w10m), the Android layer for Windows 10 Mobile, for each class of
phone. Each cell is the latest run of an app on that class; a row opens into notes and every run.

Everything on the page is built from the files in this repository by GitHub Actions. Runs come from the Megler
developers' own tests, from saved Megler logs (see [Runs from saved logs](#runs-from-saved-logs)) and from reports
sent from Megler itself with a real log (see [Reports](#reports-from-megler)).

## How the data is organized

| Path | What it holds |
|---|---|
| `data/devices.json` | The classes of phone, in column order: T1 (1 GB), T2 (2 GB), T3 (3 GB), T4 (4 GB, Snapdragon 820), A64 (the ARM64 build of Windows 10 Mobile), each with its SoCs and phones (and the product codes Windows reports, such as `RM-1152`). Megler works out a phone's class itself; this file names the classes for the page and the checks. |
| `data/apps.json` | One entry per app: `package`, `name`, `aliases` (other names people search for), `category` (`game` or `app`), `needs` (ids whose texts are in `i18n/en.json` under `needs`), `abis` (native code ABIs, when known) and optional per-class `assessments`. |
| `data/runs/<yyyy>/<id>.json` | One run per file: what one app did on one Megler version on one phone. |
| `schemas/` | JSON Schemas for the three kinds of data file and for a report's summary. |
| `i18n/<lang>.json` | The page's strings, one file per language. |
| `web/` | The page: `index.html` (template), `app.js`, `style.css`. |
| `tools/` | `build.py` (checks and builds), `approve.py` (report issue to run file), `sitelib.py` (shared code). Python 3.9+, standard library only. |
| `tests/` | `python -m unittest discover -s tests`; with Node installed it runs `tests/test_app.js` too. |

### A run

```json
{
  "id": "lead-20261201-wotblitz-t4-844-angle",
  "package": "app.wotblitz.com",
  "app_version": null,
  "megler": "0.1.0.844",
  "device": "HP Elite x3",
  "tier": "T4",
  "os_build": "10.0.15254",
  "arch": "arm",
  "graphics": "ANGLE",
  "status": "broken",
  "fps": { "min": 21, "max": 24 },
  "notes": "Crash after an ad in the hangar (out of memory).",
  "date": "2026-12-01",
  "source": "lead",
  "confidence": { "date": "approximate" },
  "confidence_note": "Run in the morning local time (UTC+4); the UTC day is assumed the same."
}
```

- `id` is the file name: a report's `report_id` (32 hex characters), or `lead-<yyyymmdd>-<words>` for a run added by
  hand, or `log-<yyyymmdd>-<words>` for a run worked out from a saved log. `source` is then that `report_id`, `lead`
  or `log`.
- `status`: `works`, `caveats` (works, with something to know), `partial` (some of it works), `broken`, `external`
  (stopped by something outside Megler: a server, the app's own protection, Play Integrity). A class with no run shows
  "not tested".
- `graphics`: `ANGLE`, `Mesa`, or `null` where it does not matter or is not known.
- Optional: `app_version`, `app_version_code`, `flags` (Megler's per-app flags; left out means not recorded),
  `settings` (the app's own settings that mattered, in English), `fps`.
- `notes` are in English. The page shows them in every language with an "EN" mark.
- `date` is the UTC day of the run.
- Anything uncertain goes in `confidence` (`approximate`, `inferred` or `unverified` per field), with the reason in
  `confidence_note`, instead of a guess that looks certain.

A run is a fact and is not rewritten later; a newer run is added instead.

### What a cell shows

The cell of an app in a class is one run there: the newest Megler version; on that version the run that **found the
most** -- broken over partial over caveats over works, so a quick look that saw nothing wrong never hides a problem
another user met on the same version (a function that does not work is "caveats" or "partial", not "broken"); a refusal
outside Megler (external) counts least, as it says nothing of Megler; then the later day. A cell whose status is not
"works" shows that run's note, so the problem is seen without opening the row. Every run stays in the row's history, and
the owner's assessment (below) still has the last word.

An **assessment** in `data/apps.json` (`as_of`, `note`, and optionally `status`, `graphics`, `flags`, `settings`,
`fix`) sums up several runs where the last one alone would mislead. It speaks for the cell only while no run newer
than `as_of` exists in that class; the first newer run replaces it without anyone editing anything (the build then
warns that the assessment is stale, so it can be updated or removed). A `fix` of state `awaiting-check` with a
Megler version shows as a blue note until a run on that version or a later one arrives; `in-progress` shows while the
assessment speaks.

## Runs from saved logs

Runs with the source `log` were worked out by a script from saved Megler logs. **Nobody watched these runs**: a log
tells crashes well, but not what was on the screen. A wrong picture, a failed sign-in or a server's refusal can look
like `works`. Each run has `status_confidence`, `status_rule` and `evidence`. The first rule that fits decides:

| Rule | Status | Confidence | What the log says |
|---|---|---|---|
| X1 | external | medium | A fault in a known protection library, or an uncaught exception in a protection class |
| B1 | broken | high | A crash before 3 minutes on screen or before 200 pictures |
| P1 | partial | medium | A crash after that |
| B2 | broken | low | The log stops within 30 s of Windows saying the app was over its memory limit: probably ended for memory |
| B4 | broken | low | The app ended by itself (status 0), with no picture counted and no first-picture line |
| C1 | caveats | medium | As W1, but Megler's UI thread stopped answering 5 times or more, or once for 10 s, or the app's own watchdog reported it not responding |
| P3 | partial | medium | The same in a shorter run (30-60 s), or one that showed nothing |
| P4 | partial | low | 30 s or more on screen, with no picture counted and no first-picture line |
| W1 | works | medium | 60 s or more on screen with pictures and a clean end (low before 0.1.0.675, where pictures are not used) |

Not judged, so not here: shorter runs with a clean end, and other logs that stop with no end line (a copy taken while
the app ran looks the same as a process that ended without a report). `high` is about the crash itself, not its cause.

A hand-added run of the same app, class and Megler version replaces the log's. A clean log (W1, C1) is also left out
where a hand-added run on the same or an older version saw the app not working fully: a log cannot show that what
someone saw is fixed. A logged crash on a newer version does count. Otherwise the latest run per status and
graphics driver is kept, for the latest 3 Megler versions that have runs. Where a phone's model string and its memory
disagree, the memory decides the class and the phone is named "Unknown 1 GB phone". `fps` is the 10th-90th percentile
of Megler's picture counts over about 5 s, menus and loading included.

## Adding a run by hand

1. Create `data/runs/<yyyy>/lead-<yyyymmdd>-<words>.json` (lowercase words, such as
   `lead-20261205-whatsapp-t4-845`) with the fields above, `"source": "lead"`.
2. If the app is new, add it to `data/apps.json`. A need without a text yet gets one in `i18n/en.json` under `needs`
   (and, ideally, in the other languages).
3. If the app has an assessment for that class that the run outdates, update or remove it.
4. Check: `python tools/build.py --check`. Errors stop the build; warnings do not. `python tools/build.py --format`
   rewrites the data files in the one layout the tools write.
5. Commit and push to `main`. The Pages workflow tests, builds and deploys; the page changes within a few minutes.

## Previewing locally

```sh
python tools/build.py                          # checks the data and writes site/
python -m http.server 8000 --directory site    # then open http://localhost:8000/
python -m unittest discover -s tests           # the tests (Node optional)
```

Opening `site/index.html` as a file works in English (the data and the English strings are inside the page); other
languages are loaded with XMLHttpRequest, which browsers refuse for local files, so use the server for them.
`#<package>` in the address opens that app's row, and `?lang=<code>` picks a language.

## Translations

The page starts in the visitor's saved choice, else the browser's language, else English. To add a language:

1. Copy `i18n/en.json` to `i18n/<tag>.json`, where `<tag>` is a language tag such as `it`, `pl`, `pt-BR` or `zh-TW`.
2. Set `_meta` to `{"code": "<tag>", "name": "<the language's own name>"}`.
3. Translate the values. Keep the `{placeholders}` (`{n}`, `{v}`, `{date}`) as they are; `decimal` is the decimal
   separator.
4. `python tools/build.py --check`: a key that `en.json` does not have, a placeholder that differs or a wrong `_meta`
   is an error; a key left out is a warning and shows in English.

The build adds the language to the switcher by itself. Notes and run texts stay in English.

## Reports from Megler

Reports are sent from Megler itself, anonymously and only with a real log: one app's log (from its page in the
library or its crash screen) or all logs. On their way:

1. Megler scrubs personal data from the log, encrypts it with the project's public key and opens an issue in
   `megler-reports/inbox` with a summary (protocol v1) and the encrypted log in parts.
2. The worker (GitHub Actions in `inbox`) checks that the log is Megler's and matches the summary, scrubs it again,
   stores it in the private `logs` repository and opens an issue **here**, labelled `report`, with the summary in a
   ` ```json ` block (no log), a link to the stored log and its verdicts. The inbox issue is deleted.
3. The owner reads it and adds `approved` or `rejected`.

The summary fields `tools/approve.py` reads (the rest pass through; `schemas/report-summary.schema.json`):
`v` (1), `report_id`, `kind` (`app`; an `all` report covers several apps and is added by hand), `created` (UTC),
`megler.version`, `megler.arch` (`ARM` or `ARM64`), `os.version`, `device.manufacturer`, `device.model`, `tier`,
`app.package`, `app.name`, `app.version_name`, `app.version_code`, `graphics`, `flags`, `status`, `comment`.

### Approving reports

- **approved** (`.github/workflows/approve.yml`): the run file `data/runs/<yyyy>/<report_id>.json` is written from the
  summary (the comment becomes `notes`; the phone's product code becomes its name when the report's class lists
  it), an unknown app is added to `data/apps.json` marked `unverified`, the data is checked, and the worker app
  commits to `main`, comments and closes the issue. Its push starts the Pages workflow.
- **rejected**: the issue is closed, nothing changes.
- Before approving, the summary in the issue body can be edited, for example to put the comment into English. When a
  report cannot become a run, the workflow says why in a comment and leaves the issue open; after fixing the body,
  take `approved` off and add it again.
- Only issues the worker app opened become runs.

## Setting up on GitHub (the owner)

1. Push this repository's `main` to `megler-reports/megler-reports.github.io`.
2. Settings > Pages > Build and deployment > Source: **GitHub Actions**. The first push (or Actions > Pages > Run
   workflow) deploys the page.
3. Create the labels `report`, `approved` and `rejected` (Issues > Labels).
4. When the worker app exists: install it on this repository with Contents: read and write and Issues: read and
   write; add the repository variable `WORKER_APP_CLIENT_ID` (the app's Client ID) and the repository secret
   `WORKER_APP_PRIVATE_KEY` (its private key, the whole .pem). Until then an approval stops at its first step and says
   so.
5. If `main` gets a ruleset or branch protection, let the worker app bypass it: it pushes run files directly.

Every action in the workflows is from GitHub (`actions/*`) and pinned to a full commit SHA, with the release in a
comment:

| Action | Release | Commit |
|---|---|---|
| actions/checkout | v7.0.1 | `3d3c42e5aac5ba805825da76410c181273ba90b1` |
| actions/setup-python | v7.1.0 | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` |
| actions/configure-pages | v6.0.0 | `45bfe0192ca1faeb007ade9deae92b16b8254a0d` |
| actions/upload-pages-artifact | v5.0.0 | `fc324d3547104276b827a68afc52ff2a11cc49c9` |
| actions/deploy-pages | v5.0.1 | `368f82528645a54fb793d4d04e342629a3f51346` |
| actions/create-github-app-token | v3.4.0 | `f418cff399f7aef4c2f0ad47e25ca7a6abbdd6fc` |

To update one, take the new release's commit (`git ls-remote https://github.com/actions/<name> refs/tags/<tag>`)
and change both the SHA and the comment.

## Old browsers

The page must work in Edge on Windows 10 Mobile (EdgeHTML 14-16). So `web/app.js` is plain ES5 (no arrow functions,
template literals, `let`/`const`, `fetch`, `Promise`, `Element.closest`, `NodeList.forEach`, `String.includes`), and
`web/style.css` spaces things with margins instead of flex `gap` and uses no grid or `clamp()`. The build writes a
plain value before each `var(--x)` for browsers without custom properties. `tests/test_web.py` checks these rules.
