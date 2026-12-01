# Deployment notes

How Prendete runs in production at [prendete.ar](https://prendete.ar), and how to set it up from scratch.

## Stack

- **Frontend**: Render Static Site (free, never sleeps — it only serves static files, there is no process running).
- **Backend**: Render Web Service, free tier (it sleeps after ~15 min without requests, and waking up takes anywhere from about 30 seconds to a few minutes; the workspace has 750 free hours/month shared across free services: that is enough for a single service running 24 hours a day (744 hours in a 31-day month), which is why it is kept awake all day — see "Keeping the backend awake").
- **DB**: [Neon](https://neon.tech) (serverless Postgres, permanent free tier).
- **Domain**: `prendete.ar`, bought at nic.ar, with DNS on Cloudflare.

### Backend cold start

Besides keeping it awake all day (next section), the UX softens the problem: the frontend pings `/health` as soon as the app loads (`frontend/src/App.tsx`, fire-and-forget) so the backend starts waking up before the user finishes logging in, and if login still takes more than ~4s a notice is shown ("the server may take a few seconds...") instead of leaving the button hanging with no explanation (`frontend/src/pages/Login.tsx`). Pages that load data retry while the server wakes up instead of showing a false "not found" (`loadWhileServerWakes` in `frontend/src/api/client.ts`). Already implemented.

Neon suspends its compute after ~5 minutes without queries and drops every open connection. The SQLAlchemy engine uses `pool_pre_ping` and a short `pool_recycle` (`app/database.py`) so the first request after a quiet period reconnects instead of failing.

### Keeping the backend awake (24 hours)

Render puts the backend to sleep after ~15 min without external requests (Render's own internal health checks, IP `10.233.x`, don't count: the logs showed the app shutting down exactly 15 min after the last external request). An external cron sends `HEAD https://api.prendete.ar/health` every 10 minutes, around the clock, and with that it never goes to sleep.

**Why 24 hours and not just usage hours**: the cron keeps an already-awake app awake, but it **does not wake it up if it is asleep**. On 2026-10-04 the pings from 08:00 to 12:50 received a 502 from Render (`x-render-routing: no-deploy`) without starting anything (there isn't a single log line in those hours), and the app only started when somebody opened it at 12:57. It could not be determined why Render doesn't wake up for cron-job.org's pings when a manual `curl -I` did. Since waking up isn't reliable, the design is for it to never sleep. If for some reason it goes down or sleeps anyway (a failed deploy, for example), the cron failures raise an alert and the first user to open the app wakes it up.

- **Render hours**: 24 hours × 31 days = 744 hours/month against the workspace's 750 free ones, a margin of 6 hours in 31-day months. The workspace currently has only 2 services (this web service and the static site, which doesn't use hours). **Don't add another free web service to the same workspace.** The month's usage is visible in Workspace Settings → Billing → "Monthly Included Usage" → "Free Instance Hours"; Render charges for usage above what is included.
- **`/health` doesn't touch the database** (`app/main.py`), and it has to stay that way: if it queried Neon, the pings would keep the database compute awake and use up its free hours (Neon suspends by itself after ~5 min without queries). It also answers `HEAD`, because uptime pingers and Render's wake-up page probe with it.
- **Why not GitHub Actions**: a ping every 10 min is ~100 runs a day, each billed for at least 1 min (~3000 min/month against 2000 free in private repos), and GitHub's cron runs late or skips executions, which is exactly what matters here.
- **Chosen service**: [cron-job.org](https://cron-job.org) (free). A single job:
  - Title `prendete-keepalive`, method **HEAD**, URL `https://api.prendete.ar/health`. HEAD avoids cron-job.org receiving the large HTML "Application loading" page that Render returns while the service is asleep: with GET that response exceeds the maximum size and shows up as "Failed (output too large)".
  - Cron `*/10 * * * *` (every day, at every hour). The time zone no longer matters.
  - 30 s timeout (cron-job.org's maximum). With the app awake it answers in milliseconds; if the service is asleep the ping fails (502) and doesn't wake it.
  - Email alerts after 3 consecutive failures: with the 24-hour scheme, a sustained failure means the app went down.

### SPA fallback (frontend routes)

Render's static site serves files by exact path — opening a React Router route directly (e.g. an invite link `/invite/:token` in another browser, not reached by clicking inside the app) returns 404 because there is no physical file at that path. It is fixed with `frontend/public/_redirects` (Vite copies it to `dist/` on build):

```
/*    /index.html   200
```

That way any path returns `index.html` and React Router takes over routing on the client side. Already implemented — if the static site is recreated from scratch nothing else needs configuring in Render's dashboard, it travels with the build.

### Why Neon and not Render's Postgres

Render's free Postgres tier **expires after 30 days** (it deletes the database unless you upgrade to a paid plan) — unlike its web services, which sleep but don't expire. That is why the DB is hosted elsewhere.

Among the free alternatives that were evaluated:
- **Neon**: the compute suspends when idle but **wakes up by itself on the next connection**, with no manual action. Chosen for this reason.
- **Supabase**: also has a free tier, but if the project has no activity for 7 days it is paused and **has to be reactivated by hand** from the dashboard — not suitable for a low-traffic app that should run on its own.

## Notifications (context for the cron)

- Notifications triggered by a user action (someone joins an event, leaves a comment) need no extra infrastructure: the server is already awake handling that request.
- Notifications scheduled by time (reminders like "your event starts in 1 hour") are not implemented. If they are added, note that Render sleeps the free tier, so an internal scheduler (`setInterval`/cron inside the same process) wouldn't fire while the service is asleep; the existing keep-alive cron or a dedicated one would have to call an endpoint of its own (e.g. `/check-and-send-notifications`) every 5-15 min.

## Deploy configuration

1. Connect the GitHub repo to both Render services (web service + static site) with **Auto-Deploy set to "Off"**: production is deployed by `.github/workflows/deploy.yml` once the CI has passed, through each service's deploy hook (see "Deploy" under "CI/CD").
2. Backend — *start command*:
   ```
   alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT
   ```
   That way migrations run by themselves on every deploy, no need to remember to apply them by hand.
3. Frontend — *build command*: `npm run build`, *publish directory*: `dist`.
4. Set the backend's *health check path* to `/health` (it already exists in `app/main.py`) — Render uses it to avoid promoting a broken deploy. Check Render's docs on whether zero-downtime behavior differs between the free plan and a paid one.

### Environment variables to set in Render

- Backend:
  - `DATABASE_URL`: Neon's connection string — use the *direct connection*, not the *pooled* one, because the backend already keeps its own connection pool with SQLAlchemy. Mind the `postgresql+psycopg://` prefix instead of `postgresql://`; it is the driver this project uses.
  - `SECRET_KEY`: a new one generated for prod — never the dev one.
  - `VAPID_PUBLIC_KEY`/`VAPID_PRIVATE_KEY`/`VAPID_CONTACT_EMAIL`: a new VAPID pair too, not the dev one.
  - `CORS_ORIGINS`: the production frontend's URL (`https://prendete.ar`), with no trailing slash.
  - `FRONTEND_URL`: `https://prendete.ar`, used to build the links inside emails.
  - `BREVO_API_KEY`, `EMAIL_FROM_ADDRESS`, `EMAIL_FROM_NAME`: transactional email (see "Email").
  - `GUEST_TTL_HOURS`, `GUEST_MAX_PER_IP_PER_HOUR`, `GUEST_DAILY_LIMIT_GLOBAL`: the demo accounts (see "Demo mode"). Optional, with defaults of 24, 5 and 200.
  - `BEDROCK_MODEL_ID`, `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AI_DAILY_LIMIT_PER_USER`, `AI_DAILY_LIMIT_GLOBAL`: the "Create with AI" feature (see "AI feature"). Optional: with `BEDROCK_MODEL_ID` empty the feature answers 503 and nothing else changes.
- Frontend (build-time): `VITE_API_URL` (the backend's URL in prod), `VITE_GOOGLE_MAPS_API_KEY`, **`VITE_VAPID_PUBLIC_KEY`** (it has to be exactly the prod backend's `VAPID_PUBLIC_KEY` — if it doesn't match, `pushManager.subscribe()` fails in the browser).
- In Google Cloud Console, add the real domain to the API key's allowed "HTTP referrers" (it may only have `localhost:5173/*`).
- **Metrics dashboard** (`/admin`): set `ADMIN_EMAILS` in the backend with the email(s) allowed to open it (comma-separated). The account must have a verified email; Google accounts already do.
- **Google Sign-In** ("Continue with Google"): create an OAuth Client ID of type "Web" in Google Cloud Console (APIs & Services → Credentials; external consent screen with basic email/profile scopes, which doesn't require Google verification). Authorized JavaScript origins: `https://prendete.ar` and `http://localhost:5173`. Authorized redirect URIs: `https://prendete.ar/auth/google/callback` and `http://localhost:5173/auth/google/callback`. Set the same Client ID as `GOOGLE_CLIENT_ID` in the backend and `VITE_GOOGLE_CLIENT_ID` in the frontend (build-time); with the variable empty the button isn't shown. Migration `fbfa7bab5f4e` (makes `users.hashed_password` nullable) has to run before deploying the backend. The consent screen also needs the privacy policy and terms pages (`https://prendete.ar/privacy` and `/terms`).

## AI feature (AWS Bedrock)

"Create with AI" calls a Claude model through AWS Bedrock. It costs cents: a full 48-case eval run measured about 3,050 input and 95 output tokens per request, which is roughly US$0.0035 with a small model at US$1 / US$5 per million tokens (check the model's current price on the Bedrock pricing page and compare with Billing), so US$5 covers around 1,400 requests. At the default `AI_DAILY_LIMIT_GLOBAL` of 300 a day the worst case is far above US$5 a month, so set the limit to match your budget (about 45 a day keeps a month under US$5 with that model). The prompt grows as rules are added, so re-measure after changing it. Switch it off at any time by emptying `BEDROCK_MODEL_ID`.

1. **AWS account**: it asks for a card. Create a monthly budget of US$5 with an email alert at 80% (`infra/bedrock/` does it with Terraform). The alert only emails you; the real ceiling is `AI_DAILY_LIMIT_PER_USER` and `AI_DAILY_LIMIT_GLOBAL`, which the app enforces before calling the model.
2. **Model access**: in the Bedrock console, request access to the Claude model you want, in the region you will use. Newer models are called through a *cross-region inference profile* (its id starts with `us.` or `global.`); use that id as `BEDROCK_MODEL_ID`, and confirm it in the console, because ids change between model releases.
3. **IAM user**: only `bedrock:InvokeModel` on that model. `infra/bedrock/` creates it. The inference profile's ARN contains the region the call is made from, so the policy has to match it in any region (`arn:aws:bedrock:*:<account>:inference-profile/<id>`) plus the region-less foundation-model ARN for a `global.` profile; pinning one region fails with `AccessDeniedException` as soon as `AWS_REGION` differs. IAM can take a minute to propagate an edit, and until then a run may mix allowed and denied calls, so retry before debugging. Then create its access key *in the console* (Terraform would write the secret into its state file) and paste it into Render as `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`. Never commit it: this repository is public.
4. **Migration** `0594fb97682d` (table `ai_requests`) runs by itself on deploy; it is additive.
5. **Privacy policy**: the text of the plan is sent to AWS to draft it. It is not stored (only token counts and latency are), and the policy in the app already names AWS Bedrock as a provider.
6. **Watching it**: each call logs `AI plan draft user=... in=... out=... latency_ms=...`, and the `ai_requests` table has the totals.

## Demo mode

The landing page's "Try it without signing up" button creates a throwaway guest account with sample data (design in the README, [Demo mode](README.md#demo-mode)). Notes for running it:

- **Migration** `3c9e5b7a21d4` (`users.is_guest` and `users.guest_of_id`) runs by itself on deploy; it is additive, and every existing user stays a regular user.
- **It needs no new service or key.** Guests and their made-up friends are deleted after `GUEST_TTL_HOURS` whenever a new guest starts (there is no scheduler), and the friends cascade from their guest.
- **Cost.** Each guest is about five small rows plus its events, so the table grows by a few hundred rows a day at most with the default `GUEST_DAILY_LIMIT_GLOBAL`. The guest's AI calls count against the same per-user and global limits as everyone's, so the spending ceiling does not change.
- **Switching it off.** Set `GUEST_DAILY_LIMIT_GLOBAL=0`: starting a guest then answers 429 and the button shows an error. Existing guests keep working until they expire.
- **The per-IP limit is a speed bump.** It lives in memory (one Render instance, resets on restart) and reads the first entry of `X-Forwarded-For`, which a client can forge. The daily global limit, counted in the database, is the real ceiling.
- **Seeing who tried it.** Guests are left out of the admin dashboard on purpose. To count them, query `users` where `is_guest` and `guest_of_id` is null.

## CI/CD

Built in steps; this describes what exists today.

**CI** (`.github/workflows/ci.yml`) runs on every pull request and every push to `main`: a small `Changes` job that decides what to test (see below), then four jobs in parallel:

| Job | What it does |
| --- | --- |
| `Python lint` | `ruff check .` (rules in `ruff.toml`; lint only, `ruff format` is not enforced yet) |
| `Backend tests` | Postgres 16 service with the same credentials as `docker-compose.yml`, then `pytest` |
| `Migrations` | `alembic upgrade head` on an empty database, `alembic check` (models and migrations agree), then `downgrade base` and `upgrade head` again. The tests build their tables with `create_all`, so they never exercise a migration; this job does. |
| `Frontend` | `npm ci`, `npm run lint`, `npm run build` (the build runs `tsc -b`, so it is also the type check) and `npm test` (Vitest) |

Things worth knowing:

- **Settings in CI.** `app/config.py` requires `SECRET_KEY`, the three VAPID values and `BREVO_API_KEY`, with no defaults, so the app refuses to start in production without them. The workflow sets throwaway values for them; they are not secrets, because tests mock the email and push providers. The real ones live only in Render.
- **oxlint runs with `--deny-warnings`.** The frontend has no warnings, and any new one fails the run. (When CI was added there were 11, and the step was a ceiling, `--max-warnings N`, lowered with each fix: 11, 7, 4, 0.) Fix a warning instead of silencing it; if a rule really does not apply to a line, add a narrow `// oxlint-disable-next-line` with the reason next to it.
- **Actions are pinned by commit SHA**, with the version in a comment, and the workflow token is read-only.
- **One Node version everywhere: `.node-version`** (repo root, currently `26`, the LTS line). The CI reads it (`setup-node` with `node-version-file` and `check-latest`, so every run takes the newest 26.x patch), Render reads it, and fnm/nvm read it on a developer's machine. Before it existed there were three versions: Render's default (chosen by the date the service was created), the CI's and the OS package's on the dev machine. The file holds the major, not an exact version, so security patches arrive without an edit. **Render's order of precedence puts the `NODE_VERSION` environment variable of the dashboard above the file**, so it must not be set on the static site, or the file is ignored. The build log's first lines print the version used; check them after changing it.
- **Moving to a new Node LTS** is a one-line change in `.node-version` (a new even-numbered major becomes LTS every October): open a pull request, wait for the CI, and check the Render build log after the merge. Rolling back is Render's usual "Rollback" button.
- **Reproducing a run locally** from a clean checkout (no `.env`): export the five variables above, then run the commands in the table.

### Rules for `main`

Nothing reaches `main` except through a pull request. The rule is versioned in `.github/rulesets/main.json` (GitHub: Settings, Rules, Rulesets, `main`):

| Rule | Why |
| --- | --- |
| Pull request required, 0 approvals | one maintainer: the gate is the CI, not a reviewer; nobody pushes straight to `main`, administrators included |
| The four CI jobs must pass (`Python lint`, `Backend tests`, `Migrations`, `Frontend`) | pinned to the GitHub Actions app, so no other source can satisfy them. The names must match the `name:` of each job in `ci.yml` |
| Branch up to date with `main` before merging | the CI result is for the code that will actually land. The "Update branch" button, or `git merge origin/main`, brings it up to date and re-runs the CI |
| Merge commit or squash; no rebase | merge commits keep the branch's commits and their hashes, so a branch stacked on another needs no `git rebase --onto` after the first one lands. Squash stays available for noisy branches. A "linear history" rule is deliberately not enabled: it forbids merge commits |
| No bypass actors, no deleting `main`, no force push | there is no way around the rule from the repository. For a real emergency, set the ruleset to "Disabled" in Settings (it stays in the audit log) and enable it again afterwards |

**Only the side that changed is tested.** The `Changes` job (`.github/scripts/ci-changes.sh`) looks at the files a pull request changes and skips the jobs of the side it does not touch: a frontend-only pull request does not run `Python lint`, `Backend tests` or `Migrations` (about 2.5 minutes of tests), and a backend-only one does not run `Frontend`. A pull request that touches neither (documentation) runs none of the four and can be merged at once.

- **It is done with job conditions, not with `paths:` on the workflow.** A skipped job counts as passed for a required check, so the ruleset keeps working with the same four names. A `paths:` filter on the workflow would leave a pull request that matches none of the paths waiting forever for checks that never start.
- **It only skips when it is sure.** The backend runs for `app/`, `alembic/`, `alembic.ini`, `tests/`, `evals/`, `scripts/`, `requirements.txt`, `ruff.toml` and `pytest.ini`; the frontend for `frontend/` and `.node-version`; **everything** runs if a file in `.github/workflows/` changes, if the `Changes` job itself fails, and on every push to `main` (a net under the filter, and the deploy waits for that run). If a test ever starts reading a file outside these lists, add it to `ci-changes.sh`, or a change to that file would skip the test that depends on it.
- **A skipped job is not a green check.** It shows as "Skipped" in the list. `Changes` writes what it decided to the run's summary.

The path filter of the deploy (see "Deploy") is a different one: it decides what goes to production, from the files changed since the last deploy.

To recreate the rule (a new repository, or after someone deleted it), use the JSON file with the API, or import it in Settings, Rules, Rulesets, "New ruleset", "Import a ruleset":

```bash
gh api -X POST repos/ghpereiras/prendete/rulesets --input .github/rulesets/main.json
```

If the rule is edited in the UI, update the file in the same pull request so they do not drift apart.

### Other workflows

These are not required checks: they report, and a person decides.

| Workflow | When | What |
| --- | --- | --- |
| `codeql.yml` | pull requests, `main`, weekly | CodeQL for Python, TypeScript and the workflows themselves; findings appear under Security, Code scanning |
| `dependency-audit.yml` | pull requests that touch a manifest, weekly, by hand | `pip-audit` on the installed Python packages and `npm audit --audit-level=high` |
| `dependabot.yml` | Mondays | one pull request per ecosystem (pip, npm, GitHub Actions), minor and patch bumps grouped, a release must be a week old |
| `dora.yml` | Mondays, after every `Deploy` run, by hand | the delivery metrics (see "DORA metrics"), as tables in the run's summary and a JSON artifact |

Dependabot's pull requests go through the same rule as yours: they wait for the four checks and are merged by hand. Secret scanning and push protection are enabled in the repository settings.

### Deploy

`deploy.yml` deploys production, and only a commit on `main` whose CI is green. Render's own auto-deploy is off on both services. Before, every push to `main` deployed, tested or not, docs-only commits included.

```
merge to main → CI (4 jobs) → green? → what changed since the last deploy? → deploy hook → wait until the service reports that commit
```

- **Only what changed.** It compares the commit with the last one this workflow deployed successfully (the run title is `Deploy <sha>`). The backend deploys if `app/`, `alembic/`, `alembic.ini` or `requirements.txt` changed; the frontend if `frontend/` or `.node-version` did. A commit that touches neither (docs, tests of the other side, workflows) deploys nothing. The paths are in the `env` block of the workflow.
- **Backend first, then frontend**, each waited for, so a new frontend never talks to an old API. Migrations run in the backend's start command, as before.
- **It checks that it worked.** `GET /health` returns the commit the backend was built from (`RENDER_GIT_COMMIT`), and the frontend publishes `/version.json` with the same. The workflow waits up to 15 minutes for each to report the commit it deployed; if it never does, the run is red. A deploy Render refused to promote (the health check failed) shows up there.
- **A red CI deploys nothing**, and its changes are not lost: the next green commit is compared with the last *successful* deploy, so it carries them. The base is that, and not "what Render reports" on purpose: after a rollback in Render, the next unrelated commit must not put the reverted code back.
- **By hand:** Actions, Deploy, "Run workflow", from `main`, choosing `both`, `backend` or `frontend`. It deploys what you choose whatever changed. Use it when a deploy failed for a reason that is now fixed, or to put back a service that was rolled back once the cause is fixed on `main`.
- **Security.** It runs on `workflow_run`, which has access to the secrets, so it is limited to a successful CI run caused by a push (never a pull request), checks out only the merged commit and runs nothing from the repository except `.github/scripts/deploy-lib.sh`. Hook URLs are repository secrets; anyone with one can trigger a deploy of the code already on `main`, so rotate them in Render if one leaks.

One-time setup, in this order (the workflow fails loudly if a secret is missing, and a second automatic deploy would race it):

1. In Render, for **each** service: Settings, Build & Deploy, **Auto-Deploy: Off**; then copy its **Deploy Hook** URL (same page).
2. In GitHub, Settings, Secrets and variables, Actions, add the repository secrets `RENDER_DEPLOY_HOOK_BACKEND` and `RENDER_DEPLOY_HOOK_FRONTEND`.
3. Merge. The first run has no earlier deploy to compare with, so it deploys both services.

The hook is called with `ref=<commit>`, so Render builds exactly the commit that passed the CI, not whatever `main` is by then. If Render ignored that parameter, the wait for the commit would catch it.

Baseline before CI existed (measured 2026-11-30): no automated check on pull requests, and every push to `main` deployed straight to production, docs-only commits included.

| Measure | Before |
| --- | --- |
| Backend suite (local machine) | 2 min 43 s |
| Frontend lint / build (local machine) | 0.6 s / 7 s |
| Render deploy, backend (last 8: install + migrations + start) | median 1 min 26 s, range 1:15 to 1:52 |
| Render deploy, static site (last 9) | median 18 s, range 13 to 22 s |
| Commit to production | the deploy time above, with no test gate |

### DORA metrics

`dora.yml` runs `scripts/dora.py`, which asks GitHub for what it already knows (the runs of the deploy and CI workflows, the merged pull requests and their commits) and computes the delivery metrics. **To see them**: the web page at <https://ghpereiras.github.io/prendete/> (the link to share; one self-contained HTML file with the four metrics, two small charts and links to the pull requests, commits and runs behind each number), or Actions, "DORA metrics", the latest run, "Summary". The same data is kept as the `dora-metrics` artifact (JSON, 90 days). It runs every Monday, after every `Deploy` run, and by hand with the number of days to look back. Locally, with the `gh` CLI signed in: `python scripts/dora.py --days 30`.

| Metric | How it is computed here |
| --- | --- |
| Deployment frequency | Runs of the deploy workflow in which a service was deployed, per week and by service. A manual recovery run counts, as it is a deployment |
| Lead time for changes | From the first commit of a pull request until every service it touches runs a commit that contains it. Only pull requests that change something a service runs from count (the same path lists as the deploy; a documentation-only one never reaches production). Median and p90, and the median without bot pull requests, which wait for a person to merge them |
| Change failure rate | (Failed deploys + merged pull requests titled `Revert ...`) over the deployments tried |
| Failed deployment recovery time | From a failed deploy until a later deployment of the same service succeeds |

Next to them, the CI duration on pull requests and on `main`, because it is most of the lead time.

What it cannot see, so that the numbers are read with care:

- **History starts with the first run of the deploy workflow.** Before it Render deployed by itself and left no record. Changes merged earlier are not given a lead time.
- **A rollback done in Render's page leaves no trace in GitHub**, so it is neither a failure nor a recovery here. The two stability metrics only see failed deploys and reverts. Recording incidents (a GitHub issue per bad deploy, opened and closed) would fix it; it is not built.
- **Few deployments**: with a handful the figures are a record that the process is measured, not a trend, and the performance bands DORA publishes do not apply to them.
- A deployment "contains" a change when its commit is not older than the merge commit; the dates come from the commits API.

The script has tests (`tests/test_dora.py`) and keeps its path lists equal to the deploy workflow's through one of them.

**The page's setup, once**: GitHub Pages must publish from GitHub Actions. In the repository, Settings, Pages, Build and deployment, Source: **GitHub Actions** (or `gh api -X POST repos/ghpereiras/prendete/pages -f build_type=workflow`). Without it the `Publish the page` job fails; the report and the artifact still work. The `publish` job is the only one with the Pages permissions (`pages: write`, `id-token: write`) and uses the official `deploy-pages` action, pinned by SHA like the others; the page is rebuilt from scratch on every run, so it never holds more than the latest report. It is public, like the repository, and shows what the repository already shows (pull request titles, authors, commits).

## Database backups

Backups are **not in this repo**: they live in a separate private repo, `ghpereiras/prendete-backups`, with its own GitHub Actions workflow. Every day at 04:00 (Argentina) it takes a dump of the Neon database, encrypts it with [age](https://github.com/FiloSottile/age) and stores it as an artifact that GitHub deletes after 14 days. The setup guide, the restore runbook and the limitations are in that repo's README.

Why it is separate: this repo is public, and the artifacts of a public repo can be downloaded by any GitHub user; GitHub also disables the cron jobs of public repos after 60 days without activity.

What to know from this repo:

- The app has nothing to do with the backup: no environment variables or code are involved. The only requirement is that `alembic current` on the restored database matches the head of this repo's migrations before pointing `DATABASE_URL` at it.
- Besides the dump there are secrets that are not in the database and are worth keeping in the password manager: `SECRET_KEY`, the VAPID pair (if the private key is lost, every push subscription stops working), `GOOGLE_CLIENT_ID`, `BREVO_API_KEY` and the credentials for Render, Neon, Cloudflare and Google Cloud.

## Rollbacks

Render keeps the deploy history with a "Rollback to this deploy" button — one click, without touching git. It applies to both the backend and the static site.

A rollback in Render does not fight the deploy workflow: it decides from the last deploy it made, not from what is running, so a later unrelated commit leaves the rolled-back service alone. The commit that fixes the problem changes the same files, so it is deployed as usual. Check `GET /health` (field `commit`) to see which commit the backend is really running.

**Careful**: a rollback reverts the code, not the DB schema. If the deploy being reverted included a migration, the old code has to keep working against the new schema, or you have to migrate backwards by hand with `alembic downgrade` against Neon. To minimize this risk, keep writing additive migrations when possible (add nullable columns instead of renaming/dropping in the same deploy).

### What to do, and what it was measured to take

When production is broken after a deploy:

1. **Roll back in Render** (the button above), on the service that broke. It reuses the build that was already made, so it takes about a minute and does not depend on GitHub or the CI.
2. **Check what is running**: `curl -s https://api.prendete.ar/health` (field `commit`) for the backend, `curl -s https://prendete.ar/version.json` for the frontend. Compare it with `git log --oneline origin/main`.
3. **Fix `main`**: a pull request that reverts the bad commit (the pull request page has a "Revert" button) or fixes it. It goes through the CI and the ruleset like any other and the deploy workflow publishes it. Until then production stays on the old version: the next commit that does not touch that service does not put the bad code back.
4. If a rolled-back service has to be brought up to the tip of `main` without a new commit (the cause was outside the code, say), run the `Deploy` workflow by hand (Actions, Deploy, Run workflow) and choose that service. It takes about two minutes.

Drill of 2026-12-01 (backend; a one-line comment in `app/main.py` as the change):

| Step | Result |
| --- | --- |
| Merge to `main` → the new commit answers on `/health` | about 4 min 54 s: CI 3 min 8 s (the backend tests are most of it), then the deploy workflow 1 min 42 s (hook, build, migrations, wait for the commit). The frontend was not deployed: nothing under `frontend/` changed |
| Roll back in Render to the previous deploy | about 1 min until `/health` reported the previous commit again |
| Nothing in GitHub reacts to a rollback | confirmed: no `Deploy` run was started by it, and `/health` kept the previous commit |
| A documentation-only merge after the rollback | the `Deploy` run took 10 s and reported "Nothing to deploy"; `/health` kept the rolled-back commit, so the reverted code was not put back |
| Bring the backend to the tip of `main` with a manual `Deploy` run (service: `backend`) | about 2 min 15 s from the click until `/health` reported the tip (the run itself took 1 min 49 s); the frontend was not touched |

Rolling back is about five times faster than deploying a fix, which is why it is the first move and the pull request is the second.

## Upgrades

On both Render and Neon, moving from free to a paid plan is a matter of changing the plan in the dashboard — no code or configuration changes needed.

## Keeping dependencies patched

GitHub's Dependabot reads `requirements.txt`, `frontend/package-lock.json` and the workflows: it opens alerts on the repository and, through `.github/dependabot.yml`, a weekly pull request per ecosystem (see "Other workflows" above). It only sees what the manifests list, so the `dependency-audit.yml` workflow also audits the installed packages every week, indirect ones included. The same two checks can be run by hand:

```bash
pip-audit --path .venv/lib/python3.14/site-packages   # every installed Python package, indirect ones included
cd frontend && npm audit                              # and `npm audit fix` for the non-breaking fixes
```

Node is a dependency too, and no bot in this repository's setup updates `.node-version`. What keeps it patched: the CI and Render resolve the major in that file to the newest patch on every run and build, so a security release reaches them by itself (Render resolves `26` as a semver range, as its docs describe; confirm in the build log that it picked a 26.x); on a developer's machine, `fnm install` (or `nvm install`) fetches it, and the OS package should not be used because it trails the official releases. Watch the [Node.js security announcements](https://nodejs.org/en/blog/vulnerability) and update a machine when one lands.

Python pins its direct dependencies; the indirect ones (pulled in by `pywebpush`, `email-validator`, `google-auth`, `httpx`) are resolved at install time, so the bottom of `requirements.txt` holds a floor for those an audit has flagged. Pillow deserves the most attention: it decodes files from an unauthenticated route (the avatar on sign-up), so `app/utils/avatar.py` accepts only JPEG, PNG and WebP and caps the pixels, besides keeping the library current.

## Domain (nic.ar)

**nic.ar has no DNS zone editor of its own** — you can't load A/CNAME/TXT/MX records directly there. It only lets you "delegate" the domain to the nameservers of an external DNS provider, which is where all the real records are loaded. The path taken:

1. Free account on [Cloudflare](https://www.cloudflare.com/) (free DNS, supports every record type needed: Zoho's TXT/MX/SPF/DKIM, Render's CNAMEs).
2. Add `prendete.ar` as a site in Cloudflare — it gives you 2 nameservers of its own.
3. In nic.ar: the **"Delegar"** button (not "Transferir", which is a change of registrar/holder) → "Agregar una nueva delegación" → enter those 2 nameservers → Save. Propagation: hours up to 24-48h.
4. From then on, **all** records (Zoho's verification TXT, MX, SPF, DKIM, DMARC, and Render's CNAME/A records for the static site and `api.prendete.ar`) are loaded in Cloudflare's panel, not in nic.ar.

For the bare root domain, consider redirecting to `www` to avoid DNS problems at the apex (Cloudflare supports CNAME flattening at the apex, so the redirect is probably not needed).

## Email

Two separate things share the domain:

- **Human mailboxes** — [Zoho Mail](https://www.zoho.com/mail/) free plan: up to 5 real mailboxes on your own domain (webmail + IMAP/SMTP), not just a forward. Used for the addresses people write to, plus a dedicated mailbox for the infrastructure accounts (Render, Neon, Brevo), which keeps their notifications (billing, security, outages) separate from the public-facing ones.
- **Transactional email** (account verification, password reset) — [Brevo](https://www.brevo.com/) (300 emails/day free, permanently), sent from `no-reply@prendete.ar` through its HTTP API (`app/email.py`), with the key in `BREVO_API_KEY`. Failures are logged and never break the request that triggered them.

### Email DNS (same zone as everything else)

- MX + domain verification TXT → the ones Zoho Mail asks for when adding `prendete.ar`.
- **SPF**: a single TXT (there can't be two SPF records in the same zone) containing both providers' `include:` — Zoho's and Brevo's.
- DKIM → one TXT per provider, each with its own selector, so they don't collide.
- DMARC (recommended) → TXT at `_dmarc` with policy `p=none` to only monitor at first.

### Suggested order for a from-scratch setup

1. Zoho Mail: sign up with a personal email, verify the domain (TXT in Cloudflare) and create the mailboxes.
2. Use that dedicated mailbox for the Render, Neon and Brevo sign-ups, not a personal email.
3. Neon: create the DB — **don't run `scripts/seed_data.py` against production** (it creates demo users with a known password, `password123`, and deletes every user and event; it refuses to run unless `DATABASE_URL` points at `localhost`, but do not rely on that alone).
4. Backend on Render: deploy, and confirm it answers at its `*.onrender.com` URL before touching DNS.
5. Frontend on Render: deploy, same check at its temporary URL.
6. Load all the DNS records together in Cloudflare (domain, `api`, and Zoho's and Brevo's) to minimize propagation round trips.
7. Verify the custom domains in Render (frontend and backend).
8. Verify Zoho Mail: send and receive a test email on each mailbox, and trigger a verification email from the app.
9. Confirm the referrers of the Maps API key in Google Cloud Console.
10. Create the cron job that keeps the backend awake (see above).
