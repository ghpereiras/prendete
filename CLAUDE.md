# CLAUDE.md

Guide for working in this repo. For end-user features and setup see [README.md](README.md); for the deployment notes, [DEPLOY.md](DEPLOY.md). This file is about how to work on the code, not what the app does.

## Stack

- Backend: FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL, at the repo root (`app/`). Venv in `.venv/` (`source .venv/bin/activate`).
- Frontend: React 19 + Vite + TypeScript in `frontend/`, react-router-dom v6, react-i18next (es/en, default es). Node's version lives in `.node-version` at the repo root, one file for the CI, Render and local machines (see "CI/CD" in DEPLOY.md); don't hard-code a Node version anywhere else.
- Auth: JWT (PyJWT) + bcrypt.

## Commands

```bash
source .venv/bin/activate && python -m pytest -q       # backend tests (fast, always run after touching app/)
ruff check .                                             # Python lint (CI runs it; rules in ruff.toml)
cd frontend && npx tsc -b --noEmit                       # frontend typecheck (always run after touching frontend/src)
cd frontend && npm run lint                              # oxlint; CI fails on any warning (see "CI/CD" in DEPLOY.md)
cd frontend && npm run dev                               # dev server
cd frontend && npm test                                  # frontend tests (Vitest + Testing Library on jsdom; CI runs them)
alembic upgrade head                                     # apply pending migrations
alembic revision --autogenerate -m "message"             # new migration
```

## Project conventions

- **Language**: the user writes in Spanish, and the UI strings (i18n) are in es/en, but code comments, variable names, commit messages and the repo's documentation are in English.
- **Self-service endpoints**: for actions on the authenticated user's own resource, prefer `PATCH`/`DELETE /events/{event_id}/attendance` (it acts on the current user's row, with no ID) over a generic `/attendance/{id}`. Same pattern for `/users/me/*`.
- **No "soft-delete" rows**: the `Attendee` model has no `status` — leaving an event deletes the row outright. Don't reintroduce pending/declined-style states unless the user explicitly asks for it (it was already simplified once at their request).
- **Confirmation modals**: reuse the CSS classes `.confirm-modal-backdrop` / `.confirm-modal` / `.confirm-modal-actions` (defined in `App.css`) for any new popup. The `ConfirmModal.tsx` component itself is only for destructive confirmations (it forces the button to the red `.danger` style) — for a neutral popup (like `NotificationPrompt.tsx`), copy the class pattern but don't import the component.
- **Form validation**: no native HTML5 validation (`required`, `minLength`, `type="email"` without `noValidate`) — the browser's tooltips are always in English and can't be styled. Every form uses `noValidate` + a `fieldErrors` state + `<span className="field-error">`; see `Login.tsx`/`Register.tsx`/`Profile.tsx`/`CreateEvent.tsx` as a reference. If the backend doesn't validate something (e.g. password length), add the check on the frontend too — don't assume the backend covers it.
- **React state and effects** (oxlint enforces these, CI fails on any warning): work out what you can while rendering instead of copying it into state; never call `setState` synchronously in an effect body (`react/set-state-in-effect`), put it in the callback of the asynchronous thing the effect started, or derive the value (see `VerifyEmail.tsx`, `NotificationPrompt.tsx`). Read the current time through `useNow` (`hooks/useNow.ts`), never `Date.now()` in render (`react/purity`). A file that exports a component exports nothing else: a context's hook lives in `useX.ts` next to its `XContext.tsx` provider (`react/only-export-components`).
- **A 401 means "the session died"**: `api/client.ts` answers every 401 by clearing the token and sending the user to `/login`. A call whose endpoint can answer 401 for another reason (a rejected Google credential, a wrong password) must pass `{ unauthenticated: true }` (see `loginWithGoogle`), or its caller never gets to show the error. `login` avoids the helper and uses a bare `fetch` for the same reason.
- **Migrations**: there IS a production database (Neon), and its start command runs `alembic upgrade head` on every deploy. Never edit or consolidate a migration that has already been applied; add a new one instead, additive when possible (see "Rollbacks" in DEPLOY.md). Watch the manual `create_foreign_key`/`drop_constraint` at the end of `upgrade`/start of `downgrade` for the circular FK `event_polls.resolved_date_option_id` (`use_alter=True`) in the initial migration — `op.create_table()` renders it inline but silently drops it because there is no `metadata.create_all()` in between to add it afterwards; it has to be added back by hand if a migration is ever regenerated with autogenerate.
- **AI: the model reads, the code decides.** Anything with a single right answer that can be written as a rule belongs in `app/plan_draft.py` as tested code. If the model keeps getting a rule wrong, don't add more prompt: make the model report a fact (a flag, a part of the day) and apply the rule in code. The reasoning and the cases behind it are in `docs/create-with-ai.md`.
- **AI endpoints**: every model call goes through the per-user and global daily limits in `app/routers/ai.py` and is logged in `ai_requests` (never the user's text). A new AI feature must reuse that, not call the model directly from a router.
- **Demo (guest) accounts**: `users.is_guest` marks the visitor's throwaway account and the made-up friends created with it (`guest_of_id` points at their guest, ON DELETE CASCADE). Demo and real data must never mix: any route that acts on someone else's event or poll through its token must call `ensure_demo_isolation` (`app/auth.py`), and anything that hands out an invite token must return the dummy (`"demo"`) for a guest-owned item. New admin figures must exclude guests (`REAL_USER_IDS` in `app/routers/admin.py`). Never add an endpoint that lists users or reads another user's profile: it would expose every email, and the demo makes accounts free. Design in the README's "Demo mode".
- **Uploaded images**: never open one with a bare `Image.open(...)`. `app/utils/avatar.py` passes `formats=ALLOWED_FORMATS` and caps the pixels, because the sign-up route is public and Pillow's rarely used decoders (TIFF, FPX, EPS, PDF...) have had memory-safety bugs. Any new upload must go through the same checks.
- **Push notifications**: never assume "the browser has a `PushSubscription`" means "the current user enabled it" — a browser keeps only one subscription per origin, shared by every user who logs in on that device. Always use `getMyPushSubscription()` (it checks against `GET /users/me/push-subscriptions`), never a bare `getPushSubscription()`, to decide what to show in the UI.

## Testing

- pytest with mocks (`unittest.mock.patch`) for anything that hits external services — never real calls to `webpush`/push services or to the email provider in tests. See `tests/test_push.py`.
- `tests/conftest.py` truncates the tables between tests against a real test DB (`prendete_test`); it uses neither sqlite nor DB mocks.
- **Never hard-code a calendar date in a test.** Creating an event or poll validates "in the future", so a fixed date turns the suite red the day it passes (it happened). Use `in_days(n)` from `tests/conftest.py`.
- **The AI feature**: the model is reached only through `app.llm.call_tool`; mock that (`patch("app.llm.call_tool")`) and never call Bedrock in tests. A change to the prompt, the tool schema or the model should be followed by `python -m evals.run_eval` and a comparison with the previous run; that needs real AWS credentials, so ask the user to run it. The rules with a right answer belong in `app/plan_draft.py` as code with tests, not in the prompt. Examples written into the prompt must never repeat an input from `evals/cases.jsonl` or `evals/cases_en.jsonl` (`tests/test_eval_cases.py` enforces it for quoted examples; it happened, and it flattered the score); the eval only measures something while the model hasn't seen its answers.
- **Frontend tests** (`frontend/`, `npm test`): Vitest + Testing Library on jsdom, files next to the code as `*.test.tsx`. They pin the flows that are hard to check by hand: `AuthContext` (token, login, logout, account language), `GoogleCallback`, `VerifyEmail` and `NotificationPrompt`. Mock the module boundary (`vi.mock("../api/auth")`, `../context/useAuth`), never the network; assert on the app's own strings through `i18n.t(...)`, since `src/test/setup.ts` pins the language to English. A test that cannot fail proves nothing: after writing one, break the code it covers on purpose and confirm it goes red (the StrictMode test of `GoogleCallback` only became meaningful once it was made to fail without the `started` guard).

## Known environment limitation

Claude Code's built-in browser pane (Claude Desktop) **blocks Service Worker registration** at the engine level (it fails with a generic "unknown error" even though `/sw.js` is served fine) and `Notification.permission` is always `"denied"` by default. It isn't an app bug. To verify push/PWA changes in this environment: test the backend endpoints directly with `requests`/curl, and for the UI, temporarily hardcode the component's state (with a backup of the original file) to check it visually, then revert. Ask the user to confirm in a real browser when the change depends on real Service Worker/Notification APIs.
