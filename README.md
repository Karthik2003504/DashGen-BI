# DashGen BI — an AI Agent for Power BI Dashboard Creation

A runnable Flask web app built around a single AI agent: users sign up,
complete a profile, connect an AI provider (Claude, Gemini, or Groq), then
work with the agent - chat with it and/or attach a CSV/Excel file - to get a
Power BI-ready dashboard (summary stats + charts) built automatically. The
agent is the product: a connected, active provider is required before chat
or dashboard/Power BI generation will do anything at all. A separate
"Hoster" panel lets the platform owner see everyone who has signed up.

## Features

- **Account system** — email/password signup with a strong-password policy
  (8+ characters, upper, lower, number, special character), passwords hashed
  with Werkzeug (PBKDF2), never stored in plain text.
- **Profile** — after first login, collects name, age, and company name.
- **Power BI Dashboard Agent** — a chat interface with:
  - **Chat history** — every conversation is saved and listed in a sidebar
    (title, last-active time), with a **New chat** button to start a fresh
    one. A conversation is only created once you actually send a first
    message — clicking "New chat" and changing your mind leaves nothing
    behind. Each message shows its timestamp.
  - Text prompts
  - 🎙️ Voice input (browser speech-to-text, Chrome/Edge)
  - 📎 File attachment (CSV / XLSX get a full auto-dashboard; TXT is read as
    context; other types are just referenced by name)
  - Automatically generated charts (bar/line/pie) from uploaded data, using
    pandas to pick sensible defaults based on column types
  - **Download for Power BI** — every auto-generated dashboard has a download
    link that exports it as an `.xlsx` workbook (real Excel Tables + native
    charts on every sheet), ready to open directly or import into Power BI
    Desktop via *Get Data → Excel Workbook*. (Power BI's own `.pbix` format
    is an undocumented, Power-BI-Desktop-only binary container - see
    `powerbi_export.py` for why this app deliberately targets `.xlsx`
    instead of trying to fake a `.pbix`.)
- **Settings → API Keys** — three boxes (Claude / Gemini / Groq). Keys are
  encrypted at rest (Fernet/AES via the `cryptography` package). Only **one**
  provider is "active" at a time — that's the one the chat actually calls.
  Until a key is added and set active, `/api/chat` and the Power BI export
  both refuse to run (see `ai_providers.has_active_key()`).
- **Hoster panel** — a separate login (`/hoster/login`) for the platform
  owner, showing a read-only table of every registered user's name, email,
  age, and company.
- CSRF protection on every form, session-based auth, SQL database (SQLite by
  default, swappable for MySQL/Postgres).

## Tech stack

Python + Flask, SQLAlchemy (SQLite by default), server-rendered HTML/CSS/JS
(no Node/npm build step needed), Chart.js (via CDN) for charts. AI providers
are called directly over HTTPS with `requests` — no provider SDKs required.

## Project structure

```
DashGen-BI/
├── app.py                  # Flask app factory + entry point
├── config.py                # Settings loaded from .env
├── extensions.py             # SQLAlchemy instance
├── models.py                 # User, ChatMessage
├── security.py               # password hashing, API-key encryption, CSRF
├── auth_utils.py              # login/hoster decorators
├── ai_providers.py            # Claude / Gemini / Groq REST calls
├── dashboard_engine.py         # pandas auto-dashboard + text summaries
├── powerbi_export.py            # builds the "Download for Power BI" .xlsx file
├── migrations.py                 # one-time schema upgrade for the chat-history feature
├── routes_auth.py              # register / login / logout / profile
├── routes_main.py               # workspace, chat API, settings, API keys
├── routes_hoster.py              # hoster login + user list
├── requirements.txt
├── .env.example                   # copy to .env and edit
├── static/{css,js,images}/
└── templates/
```

## Setup

**1. Create a virtual environment and install dependencies**

```bash
cd DashGen-BI
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

**2. Configure environment variables**

```bash
cp .env.example .env
```

Open `.env` and set a real `SECRET_KEY` (any long random string). The
defaults for `HOSTER_EMAIL` / `HOSTER_PASSWORD` match what you specified —
**change these** before putting this anywhere other people can reach.

**3. Run it**

```bash
python app.py
```

Open **http://127.0.0.1:5000**. The SQLite database (`instance/dashgen.db`)
and the encryption key for API keys (`instance/secret.key`) are created
automatically on first run.

## Using it

1. **Register** at `/register` with an email + a password meeting the
   strength rules (checklist updates live as you type).
2. You'll land on **profile setup** — enter your name, age, and company.
3. Go to **Settings → API Keys** to paste a key for Claude, Gemini, and/or
   Groq, then pick one as the **active provider**. This step isn't optional:
   until a key is set active, the **agent** shows a locked input and
   `/api/chat` rejects every request, so neither chat nor an attached
   CSV/XLSX will produce a dashboard. Only one provider is used at a time;
   switching the radio button and saving swaps which key the backend calls
   next.
4. Back on the agent's page, attach a CSV/XLSX (or just type a message) to
   chat with it and get an auto-generated dashboard, complete with a
   **Download for Power BI** link on the result.
5. Visit **`/hoster/login`** (linked from the bottom of the login page) with
   the hoster credentials to see the read-only list of everyone who's signed
   up — name, email, age, company.

## Security notes

- Passwords are hashed (never stored or logged in plain text).
- API keys are encrypted at rest with a locally generated Fernet key
  (`instance/secret.key`) — keep that file private; anyone with it *and*
  database access can decrypt stored keys. It's excluded from version
  control via `.gitignore`.
- All state-changing forms are protected with a CSRF token.
- The hoster login compares credentials with `hmac.compare_digest`
  (timing-attack resistant), but they're still a single hardcoded
  email/password pulled from `.env`. For anything beyond local/demo use,
  replace this with a hashed credential, a real admin-user table, and
  ideally MFA.
- This ships with Flask's built-in dev server (`app.run(debug=True)`).
  Don't use that in production — run it behind a real WSGI server (e.g.
  `gunicorn app:app`) with `debug=False`, and put it behind HTTPS.

## Swapping the database

Defaults to SQLite (zero setup). To use MySQL or Postgres instead, install
the driver and set `DATABASE_URL` in `.env`:

```
# MySQL
pip install pymysql
DATABASE_URL=mysql+pymysql://user:password@localhost/dashgen

# Postgres
pip install psycopg2-binary
DATABASE_URL=postgresql+psycopg2://user:password@localhost/dashgen
```

## About the AI model names

`.env` sets `CLAUDE_MODEL`, `GEMINI_MODEL`, and `GROQ_MODEL`. Providers
update their model lineups often, so double-check the current identifiers
before relying on this in production:

- Claude: https://docs.claude.com
- Gemini: https://ai.google.dev/gemini-api/docs/models
- Groq: https://console.groq.com/docs/models

## Known limitations (things to build on)

- The auto-dashboard is heuristic (pandas dtype pattern-matching), not ML —
  it picks the first date/categorical/numeric columns it finds. Good default
  behavior, but not a substitute for a human picking the "right" chart.
- File context passed to the AI is scoped to the message where you attach
  the file — for a follow-up question later in the conversation, mention the
  figures again or reattach the file.
- Voice input relies on the browser's Web Speech API, which is well
  supported in Chrome/Edge but not in Firefox/Safari.
- No email verification, rate limiting, or password-reset flow yet.
