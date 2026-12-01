import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import admin, ai, attendees, auth, event_polls, events, guests, users

app = FastAPI(title="Prendete API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(guests.router)
app.include_router(admin.router)
app.include_router(users.router)
app.include_router(events.router)
app.include_router(attendees.router)
app.include_router(event_polls.router)
app.include_router(ai.router)


# HEAD too: uptime/keep-alive pingers and Render's wake-up page probe with HEAD, and a 405 there
# reads as a failed check.
@app.api_route("/health", methods=["GET", "HEAD"])
def health():
    # The commit this service was built from (Render sets RENDER_GIT_COMMIT; it is null locally). The deploy
    # workflow reads it to know that the commit it just deployed is the one answering. Public, like the repo.
    # The static site reports the same field in /version.json (frontend/vite.config.ts).
    return {"status": "ok", "commit": os.environ.get("RENDER_GIT_COMMIT")}
