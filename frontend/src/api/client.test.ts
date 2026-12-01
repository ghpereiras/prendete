import { beforeEach, describe, expect, it, vi } from "vitest";
import { loginWithGoogle } from "./auth";
import { ApiError, apiGet } from "./client";

// The boundary here is `fetch`, since this is the module that wraps it.
function serverAnswers(status: number, detail: string) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail }), { status })));
}

// jsdom cannot navigate: replace `location` with a plain object so a redirect can be observed.
function watchRedirects(pathname = "/events") {
  const location = { pathname, href: pathname };
  vi.stubGlobal("location", location);
  return location;
}

describe("a 401 from the API", () => {
  beforeEach(() => {
    localStorage.setItem("access_token", "saved-token");
  });

  it("ends the session of an authenticated call: the token is dropped and the user goes to /login", async () => {
    serverAnswers(401, "Could not validate credentials");
    const location = watchRedirects();

    await expect(apiGet("/users/me")).rejects.toMatchObject({ status: 401 });

    expect(localStorage.getItem("access_token")).toBeNull();
    expect(location.href).toBe("/login");
  });

  it("does not redirect when it is already on /login", async () => {
    serverAnswers(401, "Could not validate credentials");
    const location = watchRedirects("/login");

    await expect(apiGet("/users/me")).rejects.toBeInstanceOf(ApiError);

    expect(location.href).toBe("/login");
  });

  it("is the answer of a rejected Google sign-in, not a dead session: it reaches the caller", async () => {
    serverAnswers(401, "Invalid Google credential");
    const location = watchRedirects("/auth/google/callback");

    await expect(loginWithGoogle("credential", "nonce", "en")).rejects.toMatchObject({
      status: 401,
      message: "Invalid Google credential",
    });

    expect(location.href).toBe("/auth/google/callback");
    // The token that was already there is not this call's business.
    expect(localStorage.getItem("access_token")).toBe("saved-token");
  });
});
