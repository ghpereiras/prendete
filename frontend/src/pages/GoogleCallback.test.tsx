import { act, render, screen } from "@testing-library/react";
import { StrictMode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import GoogleCallback from "./GoogleCallback";

const loginWithGoogle = vi.fn();
vi.mock("../context/useAuth", () => ({ useAuth: () => ({ loginWithGoogle }) }));

// What startGoogleSignIn stores before sending the browser to Google (utils/googleAuth.ts).
const PENDING_KEY = "google_signin_pending";

function startedSignIn(returnTo = "/events") {
  sessionStorage.setItem(PENDING_KEY, JSON.stringify({ state: "state-1", nonce: "nonce-1", returnTo }));
}

function googleRedirectedBack(hash: string) {
  window.location.hash = hash;
}

function renderCallback(options: { strict?: boolean } = {}) {
  const page = (
    <MemoryRouter initialEntries={["/auth/google/callback"]}>
      <Routes>
        <Route path="/auth/google/callback" element={<GoogleCallback />} />
        <Route path="/events" element={<p>events page</p>} />
        <Route path="/invite/:token" element={<p>invite page</p>} />
      </Routes>
    </MemoryRouter>
  );
  return render(options.strict ? <StrictMode>{page}</StrictMode> : page);
}

describe("GoogleCallback", () => {
  beforeEach(() => {
    loginWithGoogle.mockReset();
  });

  it("logs in with the token and nonce and goes to where the user was heading", async () => {
    startedSignIn("/events");
    googleRedirectedBack("#id_token=tok-1&state=state-1");
    loginWithGoogle.mockResolvedValue(undefined);

    renderCallback();

    expect(screen.getByText(i18n.t("google.signingIn"))).toBeTruthy();
    expect(await screen.findByText("events page")).toBeTruthy();
    expect(loginWithGoogle).toHaveBeenCalledTimes(1);
    expect(loginWithGoogle).toHaveBeenCalledWith("tok-1", "nonce-1");
  });

  it("returns to the page stored in the pending sign-in, not always to the home page", async () => {
    startedSignIn("/invite/xyz");
    googleRedirectedBack("#id_token=tok-1&state=state-1");
    loginWithGoogle.mockResolvedValue(undefined);

    renderCallback();

    expect(await screen.findByText("invite page")).toBeTruthy();
  });

  it("consumes the pending sign-in so the same redirect cannot be replayed", async () => {
    startedSignIn();
    googleRedirectedBack("#id_token=tok-1&state=state-1");
    loginWithGoogle.mockResolvedValue(undefined);

    renderCallback();
    await screen.findByText("events page");

    expect(sessionStorage.getItem(PENDING_KEY)).toBeNull();
  });

  it("under StrictMode, which runs effects twice in development, signs in once and never flashes the error", async () => {
    startedSignIn();
    googleRedirectedBack("#id_token=tok-1&state=state-1");
    // Held open on purpose: the second effect run finds the pending sign-in already consumed, and without the
    // guard it would show the error while the login is still in flight, before the redirect hides it.
    let finishLogin: () => void = () => {};
    loginWithGoogle.mockReturnValue(new Promise<void>((resolve) => (finishLogin = resolve)));

    renderCallback({ strict: true });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    expect(screen.getByText(i18n.t("google.signingIn"))).toBeTruthy();
    expect(screen.queryByText(i18n.t("google.error"))).toBeNull();
    expect(loginWithGoogle).toHaveBeenCalledTimes(1);

    await act(async () => finishLogin());
    expect(await screen.findByText("events page")).toBeTruthy();
  });

  it("fails when this browser never started a sign-in", async () => {
    googleRedirectedBack("#id_token=tok-1&state=state-1");

    renderCallback();

    expect(await screen.findByText(i18n.t("google.error"))).toBeTruthy();
    expect(loginWithGoogle).not.toHaveBeenCalled();
    expect(screen.getByRole("link", { name: i18n.t("login.title") }).getAttribute("href")).toBe("/login");
  });

  it("fails when the state in the redirect is not the one this browser started with", async () => {
    startedSignIn();
    googleRedirectedBack("#id_token=tok-1&state=someone-elses-state");

    renderCallback();

    expect(await screen.findByText(i18n.t("google.error"))).toBeTruthy();
    expect(loginWithGoogle).not.toHaveBeenCalled();
  });

  it("fails cleanly, instead of crashing the page, when the stored sign-in cannot be read", async () => {
    sessionStorage.setItem(PENDING_KEY, "this is not json");
    googleRedirectedBack("#id_token=tok-1&state=state-1");

    renderCallback();

    expect(await screen.findByText(i18n.t("google.error"))).toBeTruthy();
    expect(loginWithGoogle).not.toHaveBeenCalled();
  });

  it("fails when Google sent no id_token", async () => {
    startedSignIn();
    googleRedirectedBack("#error=access_denied&state=state-1");

    renderCallback();

    expect(await screen.findByText(i18n.t("google.error"))).toBeTruthy();
    expect(loginWithGoogle).not.toHaveBeenCalled();
  });

  it("fails when the server rejects the login", async () => {
    startedSignIn();
    googleRedirectedBack("#id_token=tok-1&state=state-1");
    loginWithGoogle.mockRejectedValue(new Error("401"));

    renderCallback();

    expect(await screen.findByText(i18n.t("google.error"))).toBeTruthy();
    expect(screen.queryByText("events page")).toBeNull();
  });
});
