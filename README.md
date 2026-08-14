# ClassAI (v2 — multi-tenant SaaS)

What changed from your original ClassAI:

- **Real auth**: bcrypt-hashed passwords, signed session cookies. The old
  login route accepted any password — that's fixed.
- **Database-backed, multi-tenant**: `Organization → ClassRoom → Users`.
  Any instructor can sign up and create their own class(es); students join
  with a per-class join code. This is the same shape as your certificate
  platform (Org / Template / Certificate), just for class Q&A instead.
- **Real AI answers, grounded in the class's own data**: uses Groq's free
  API (Llama 3.3 70B) with the class info injected as context, so it won't
  invent dates/links. If you don't set a `GROQ_API_KEY`, it automatically
  falls back to keyword matching (your original logic, bug-fixed — the old
  version lowercased the query then checked for `"HOD"` uppercase, so that
  branch never matched).
- **AI web search for books/PDFs/links**: the AI can now actually search the
  internet using DuckDuckGo (free, no API key) when a student asks it to find
  something — a textbook, a PDF, a tutorial. It's wired in as a real tool call:
  the model decides when it needs to search, gets real results back, and only
  cites URLs that actually came from search — it won't invent links.
- **Group chat per class**: a shared thread visible to the instructor and
  every enrolled student. Typing `@ai <question>` publicly asks the AI and
  posts its answer in the thread for everyone to see.
- **QR code join**: students and instructors can both generate/share a QR
  code (`/classes/{id}/share`) that lets anyone scan-to-join instantly.
- **Courses → Sections**: instructors now have a teaching profile of
  Courses (e.g. "Software Engineering"), and each Course can have multiple
  Sections (offerings with their own schedule/students/join-code) — instead
  of instructors creating flat, one-off "classes."

## Setup

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`:
- `SECRET_KEY` — any long random string.
- `GROQ_API_KEY` — free key from https://console.groq.com/keys (no card
  required). Leave blank to run in keyword-fallback mode.
- `DATABASE_URL` — defaults to a local SQLite file, works out of the box.
  For production, point it at a free Postgres instance (Render, Railway,
  Supabase, Neon all have free tiers).

Run it:

```bash
uvicorn app.main:app --reload
```

Visit `http://localhost:8000`.

## How it works

1. An instructor signs up (creates an Organization + becomes its first
   user), then creates a class from the dashboard. Each class gets a random
   join code like `A1B2C3`.
2. Students sign up with that join code, which enrolls them in the class.
3. Students ask questions on `/classes/{id}` — the app builds a context
   string from that class's stored info (schedule, assignments, dates,
   materials, etc.) and sends it + the question to Groq's API, so answers
   stay grounded in real data instead of hallucinating.

## Setting up feedback emails (Gmail API)

The `/feedback` form emails you via the Gmail API instead of SMTP (SMTP is
blocked on Render/Railway free tiers). Recommended: use a dedicated Google
account for ClassAI rather than your personal one — keeps things separated
and makes the "From: ClassAI" sender name legitimate.

1. Create a Google account for the project (e.g. `classai.app@gmail.com`).
2. In [Google Cloud Console](https://console.cloud.google.com), create a
   project, then enable the **Gmail API** (APIs & Services → Library).
3. Configure the **OAuth consent screen** (External type), add scope
   `https://www.googleapis.com/auth/gmail.send`, and add the ClassAI
   account as a test user.
4. **Credentials → Create Credentials → OAuth client ID**, type
   **Desktop app**. Save the Client ID and Client Secret.
5. Run `scripts/get_gmail_refresh_token.py` locally (see the script's
   docstring) to get your refresh token via a one-time browser login.
6. Put all six values in `.env`:
   `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`,
   `GMAIL_SENDER_EMAIL`, `EMAIL_FROM_NAME`, `ADMIN_EMAIL`.

## Deploying

Any host that runs a standard ASGI app works (Render, Railway, Fly.io).
Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
Add `SECRET_KEY`, `GROQ_API_KEY`, and `DATABASE_URL` as environment
variables on the host — don't commit `.env`.

## Notes / next steps if you want to keep pushing this

- Add rate limiting on `/classes/{id}/ask` if you open this up publicly —
  free API tiers have limits.
- Add "forgot password" (currently there's no reset flow).
- Add an admin role for organizations with multiple instructors.
