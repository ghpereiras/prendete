# Prendete — frontend

React 19 + TypeScript + Vite single-page app for [Prendete](../README.md) (events, date polls and "Create with AI"). It talks to the FastAPI backend in the repository root; the app's behaviour and design decisions are described in the [main README](../README.md).

Needs the Node version in [`.node-version`](../.node-version) (`fnm install`, or nvm).

```bash
cp .env.example .env     # then fill in the values below
npm install
npm run dev              # http://localhost:5173
npm run build            # type check (tsc -b) and production build
npm run lint             # oxlint
```

## Environment

All of these are read at **build time** (Vite inlines them), so none of them is a secret: anything here ends up in the JavaScript that the browser downloads.

| Variable | What it is |
| --- | --- |
| `VITE_API_URL` | The backend's URL. |
| `VITE_GOOGLE_MAPS_API_KEY` | Google Maps key for the location search and the embedded map. Restrict it by HTTP referrer and by API in Google Cloud. |
| `VITE_VAPID_PUBLIC_KEY` | Must be exactly the backend's `VAPID_PUBLIC_KEY`, or push subscriptions fail. |
| `VITE_GOOGLE_CLIENT_ID` | The same Google OAuth client id as the backend's `GOOGLE_CLIENT_ID`. Empty hides the Google button. |

## Structure

```
src/
  pages/        One component per route (Landing, Events, EventDetail, CreateWithAi, InvitePreview...)
  components/   Shared UI (Header, LocationSearch, GuestBanner, DemoNotice...)
  api/          Typed calls to the backend, one file per area
  context/      Auth session, page title, header menus
  hooks/        useCountdown
  utils/        Dates, Google Maps/Sign-In loaders, image cropping, platform checks
  i18n/         react-i18next setup and the es / en strings
public/         Service worker, manifest, icons and the landing page images
```

## Things worth knowing

- **Language.** The app starts in the browser's language (Spanish for a Spanish browser, English otherwise). A choice made with the flag, or the language saved on the account after signing in, wins. Every user-facing string lives in `src/i18n/locales/{es,en}.json`.
- **Landing and demo.** A visitor without a session sees `pages/Landing.tsx` at `/`. "Try it without signing up" calls `POST /guest` and logs in a throwaway demo account (`context/AuthContext.tsx: loginAsGuest`); `components/GuestBanner.tsx` is shown on every screen of a demo account.
- **Forms** use no native HTML5 validation: each one has `noValidate` and its own field errors, so messages are translated and styled.
- **Push notifications** need a real browser: a service worker cannot be registered in some embedded browsers, so check that part in Chrome or Firefox.
