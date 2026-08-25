# Training & Assessment Portal

A Flask 3 web app: learners read training content, sit a randomised
assessment drawn from a question bank, and get a scored, printable
result — with a verifiable certificate on a pass.

## Stack

Flask 3 (app factory + blueprints) · Flask-SQLAlchemy 2.x · SQLite (dev)
behind `DATABASE_URL` · Flask-Migrate/Alembic · Flask-Login · Flask-WTF
(CSRF) · Jinja2, server-rendered · Bootstrap 5 via CDN (grid/utilities/JS
behaviours only — its visual identity is fully overridden) · vanilla JS
only. No SPA framework, no raw SQL, no secrets in code.

### Design system

The UI/UX is the same design system as the sibling **Learning Portal**
project (`../Learning Portal`), carried over so the two internal tools
read as one product family:

- `static/css/tokens.css` — colour ramps, semantic tokens (chrome /
  data-surface zoning, four status colours, four category colours),
  type scale, spacing, dark mode (follows the OS preference, no toggle).
- `static/css/app.css` — Bootstrap variable overrides plus this app's
  own additions (`.lesson-content` prose, the timer, question-nav grid)
  at the bottom, clearly marked as this project's own on top of the
  copied base.
- Self-hosted variable fonts (Inter for body/table text, Archivo for
  page titles and the two ranked KPI numerals), copied from the source
  project's already-subsetted `.woff2` files.
- Two-band masthead + footer (`templates/partials/_header.html` /
  `_footer.html`), a toast-based flash system (`static/js/toast.js`,
  `templates/macros/_toast.html`), and a shared macro library
  (`templates/macros/`) — status badges, category chips, KPI cards,
  empty states — adapted from the Learning Portal's inventory to this
  app's domain (module/attempt status instead of assignment status).
- The footer's Help/Policies links point to real stub routes
  (`app/info/`), not `#` anchors, matching the source project's rule
  that a chrome link needs a real destination.
- `static/css/print.css` and the certificate/print layouts are
  **unchanged** — printing has its own, deliberately separate
  black-on-white/ink-conscious design already built for this project
  (see section 8 below), and the Learning Portal has no printable
  output to match against.

Full rationale for every token/contrast/dark-mode decision lives in the
source project's `DESIGN.md` — not duplicated here since this app didn't
originate the system, it adopted it.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pip check

cp .env.example .env               # Windows: copy .env.example .env
# edit .env and set a real SECRET_KEY

flask db upgrade
python seed.py
pytest
```

Then run the dev server:

```bash
python run.py
# or: flask run
```

### A note on Python 3.14 and Windows

This was built and tested on Windows with Python 3.14 (no older Python
was available in the environment). Everything installed and ran cleanly
with one addition: **`tzdata`** had to be added to `requirements.txt`.
Windows has no system IANA timezone database, so `zoneinfo.ZoneInfo(...)`
(used in `app/services/time_utils.py` to render UTC-stored timestamps in
a configurable local timezone) raises `ZoneInfoNotFoundError` without it.
`tzdata` is a no-op on Linux/macOS, where the system database is used
instead — it's simply required for Windows correctness. This is the one
deviation from the dependency list as originally specified.

## Environment variables

See `.env.example`. Key ones:

| Variable | Meaning | Default |
|---|---|---|
| `SECRET_KEY` | Flask session/CSRF signing key | insecure dev default — **set a real one** |
| `DATABASE_URL` | SQLAlchemy database URL | SQLite at `instance/training.db` |
| `DISPLAY_TIMEZONE` | Timezone used to render stored UTC timestamps | `UTC` |
| `PDF_ENABLED` | Reserved for a future server-side PDF route | `false` |

## Migrations

```bash
flask db upgrade                          # apply
flask db migrate -m "description"         # generate a new migration after model changes
```

## Seed data

```bash
python seed.py
```

Idempotent — safe to re-run. Creates:

- **3 users**, one shared demo password, printed to stdout when the
  script runs (also: `TrainingDemo!2026` — see `seed.py`'s `DEMO_PASSWORD`).
- **3 courses**, each exercising a different rule path:
  - `SEC-AWARE` — Information Security Awareness: timed (20 min), 70%
    pass mark, 3 attempts, 60-minute cooldown between attempts.
  - `DATA-PROT` — Data Protection Fundamentals: untimed, unlimited
    attempts.
  - `INC-RESP` — Incident Response Essentials: timed (15 min), strict
    80% pass mark, **single attempt**, answers not revealed after
    submission.
- **5 modules per course** with real prose content (sanitised via
  `bleach` on write).
- **40 active questions per course** (course draws only 10 — a 4×
  margin), spread across 4 topics, all 3 difficulties, all 3 question
  types.
- A few historical attempts for `alice.morgan@example.com`: one
  expired, one passed, one failed (the failed one also exhausts
  `INC-RESP`'s single-attempt limit, so her account demonstrates that
  eligibility state too).

The other two seeded users start with no progress at all, so logging in
as one of them shows the "complete all modules first" gated state.

## Demo credentials

| Email | Password | Notes |
|---|---|---|
| `alice.morgan@example.com` | `TrainingDemo!2026` | Has history: 1 expired, 1 passed, 1 failed attempt |
| `ben.oduya@example.com` | `TrainingDemo!2026` | Fresh — no progress |
| `chen.wei@example.com` | `TrainingDemo!2026` | Fresh — no progress |

## Route map

| Route | Method | Purpose |
|---|---|---|
| `/login`, `/register`, `/logout` | GET/POST | Auth |
| `/training/` | GET | Course catalogue |
| `/training/<code>` | GET | Course overview, modules, assessment rules, Start/Resume |
| `/training/<code>/module/<order_index>` | GET | Lesson viewer |
| `/training/<code>/module/<order_index>/complete` | POST | Mark module complete, advance |
| `/assessment/<code>/start` | POST | Start (or resume) an attempt — never GET |
| `/assessment/attempt/<id>/q/<position>` | GET | One question, with progress/nav/timer |
| `/assessment/attempt/<id>/answer` | POST | Autosave an answer (JSON via fetch, or plain form) |
| `/assessment/attempt/<id>/flag` | POST | Toggle flag-for-review on a question |
| `/assessment/attempt/<id>/review` | GET | Answered/unanswered/flagged summary, final Submit |
| `/assessment/attempt/<id>/submit` | POST | Grade and close the attempt (idempotent) |
| `/results/attempt/<id>` | GET | Score, per-topic breakdown, per-question review |
| `/results/attempt/<id>/print` | GET | Standalone printable result (`window.print()`) |
| `/results/attempt/<id>/certificate` | GET | Printable certificate (pass only) |
| `/verify/<code>` | GET | Public certificate verification — no login required |
| `/help` | GET | Footer stub: contact the training team |
| `/policies/<slug>` | GET | Footer stub: assessment / privacy / accessibility policy placeholders |

## The integrity model, and its limits

Every attempt's question set and option order is drawn **once**, at
`POST /assessment/<code>/start`, by `app/services/selection.py`, and
persisted to the `attempt_questions` table. Every later render — a
refresh, the back button, a resumed session, a second tab — reads that
snapshot; nothing is ever reshuffled at render time. The same file
drives stratified-by-topic, weighted-by-difficulty selection from a
`random.Random(seed)` instance, with the seed stored on the attempt so
any draw can be reproduced exactly.

Grading happens entirely server-side in `app/services/grading.py`,
reading `Option.is_correct` from the database. The client only ever
sees option `id` and `text` (see `_ordered_options` in
`app/assessment/routes.py`) — never `is_correct`, never the
explanation, until after submission and only when
`course.show_answers_after_submit` is true. `tests/test_integrity.py`
asserts this directly against rendered response bodies. Ownership is
checked on every attempt route (403, not a 404 that happens to hide the
same thing) and answer writes are validated against the attempt's own
option set (400 on anything else) — also covered by
`test_integrity.py`.

The timer is server-authoritative: `services/eligibility.is_expired`
and `close_if_expired` are called on every access to an attempt, so an
expired in-progress attempt is graded and closed the moment anyone
touches it, with a 30-second grace window for clock skew. The browser
countdown is display-only.

**What this app deliberately does not do:** fake proctoring. No
tab-blur detection, no copy/paste blocking, no fullscreen enforcement.
All of that is trivially bypassed client-side, punishes legitimate
multi-monitor users, and creates a false sense of assurance. The real
defences are the ones above, plus a bank kept far larger than the draw
(40 vs. 10 in the seed data) so memorising one attempt doesn't help
much with the next. If real proctoring is a requirement, that's a
different product with a different threat model — worth a separate
conversation before building it.

## Printing and certificates

`/results/attempt/<id>/print` and `/results/attempt/<id>/certificate`
render a standalone layout (`print_base.html`, no nav/footer) styled by
`static/css/print.css`: black on white, no background fills,
`page-break-inside: avoid` on question/score blocks, a repeating table
header on the multi-page question review (via the CSS
`display: table-header-group` trick), and external links shown with
their URL after the link text. Page numbers are attempted via the CSS
Paged Media `@page { @bottom-right { content: counter(page) ... } }`
margin-box syntax — this is honoured by Firefox but currently ignored
by Chromium-based browsers' print rendering, which is a real
engine-support gap, not a bug in this app. If Chromium page numbers are
required, the pragmatic fallback is the browser's own print dialog
"Headers and footers" option, which every major browser provides
natively without any code here.

No PDF library is wired in. `weasyprint` is deliberately left commented
out in `requirements.txt` — it needs system Pango/Cairo/GDK-PixBuf
libraries that install cleanly on Linux but are genuinely painful on
Windows, and `window.print()` already covers this feature. If
server-side/emailed PDFs are needed later: uncomment it, install the
system packages (see the [WeasyPrint install docs](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#installation)
for your platform), and gate the new route behind the existing
`PDF_ENABLED` config flag with the current browser-print route kept as
the fallback.

## Known deviations from the spec

- **`tzdata` added as a dependency** — required for `zoneinfo` to work
  at all on Windows (see above). Not a substitution, an addition.
- **Progress indicator is a linear bar, not a literal ring.** The
  catalogue and course overview show module completion as a labelled
  Bootstrap progress bar rather than an SVG ring. Functionally
  equivalent; flagged in case a literal ring graphic was expected.
- **Per-topic result links go to the course overview**, not a specific
  module. The data model doesn't map a question `topic` to a specific
  `Module` (modules are ordered lesson content, topics are a
  question-bank taxonomy) — the spec didn't ask for that mapping, and
  the seed content's module titles already correspond closely to their
  course's topics. If tighter linking is wanted, adding an optional
  `Module.topic` column would let `results/show.html` link precisely.
- **A basic self-registration route (`/register`) was added**,
  alongside login, so the app is usable beyond the three seeded users.
  Section 11 of the spec doesn't mention registration (only
  self-enrolment into courses once logged in); this seemed like a
  reasonable, low-risk addition rather than a scope violation, since
  the alternative was an app only the seed script could ever add users
  to.

## Tests

```bash
pytest              # 31 tests, all passing
pytest --cov=app    # with coverage
```

Covers: selection stability and distribution, seed reproducibility,
bank-shortfall handling, grading (all question types, unanswered,
exact pass-mark boundary), the timer and grace window (via
`freezegun`), idempotent submission, eligibility (attempt limits,
cooldown, resume-not-duplicate), ownership on every attempt route,
tampering rejection, question-bank write-time validation, and
certificate verification (valid and invalid codes).

## End-to-end verification

Ran the full journey against the real seeded dev database as a
throwaway script (not part of the app): logged in as a fresh seeded
user, read a course and completed its modules, confirmed the assessment
button was disabled beforehand and enabled afterward, started an
attempt, answered everything wrong and got a **Failed** result,
retook it (confirmed as a genuinely new attempt), answered everything
correctly and got a **Passed** result, opened the print view and the
certificate, and confirmed the certificate's verification code via the
public, unauthenticated `/verify/<code>` route — plus a bogus code
correctly returning a clean 404. All steps passed with no deviations
required.
