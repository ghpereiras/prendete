import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getCurrentUser, login as apiLogin } from "../api/auth";
import i18n from "../i18n";
import { makeUser } from "../test/factories";
import { AuthProvider } from "./AuthContext";
import { useAuth } from "./useAuth";

vi.mock("../api/auth", () => ({
  getCurrentUser: vi.fn(),
  login: vi.fn(),
  loginWithGoogle: vi.fn(),
  startGuestSession: vi.fn(),
  updateProfile: vi.fn(),
}));

// Every value of `loading` the probe was rendered with, in order.
const loadingSeen: boolean[] = [];

// Shows what the provider exposes, and gives the tests buttons to drive login and logout.
function Probe() {
  const { user, loading, login, logout } = useAuth();
  loadingSeen.push(loading);
  return (
    <div>
      <span data-testid="state">{loading ? "loading" : user ? `user:${user.email}` : "anonymous"}</span>
      <button onClick={() => login("ana@example.com", "secret")}>log in</button>
      <button onClick={logout}>log out</button>
    </div>
  );
}

function renderProvider() {
  return render(
    <AuthProvider>
      <Probe />
    </AuthProvider>,
  );
}

const state = () => screen.getByTestId("state").textContent;

describe("AuthProvider", () => {
  beforeEach(() => {
    vi.mocked(getCurrentUser).mockReset();
    vi.mocked(apiLogin).mockReset();
    loadingSeen.length = 0;
  });

  it("never renders a loading state when there is no saved token, so nothing flashes", async () => {
    renderProvider();

    await waitFor(() => expect(state()).toBe("anonymous"));
    expect(loadingSeen).not.toContain(true);
  });

  it("is anonymous, without asking the server, when there is no saved token", async () => {
    renderProvider();

    await waitFor(() => expect(state()).toBe("anonymous"));
    expect(getCurrentUser).not.toHaveBeenCalled();
  });

  it("is loading while it checks a saved token", () => {
    localStorage.setItem("access_token", "saved");
    vi.mocked(getCurrentUser).mockReturnValue(new Promise(() => {}));

    renderProvider();

    expect(state()).toBe("loading");
  });

  it("loads the user behind a saved token", async () => {
    localStorage.setItem("access_token", "saved");
    vi.mocked(getCurrentUser).mockResolvedValue(makeUser({ email: "ana@example.com" }));

    renderProvider();

    await waitFor(() => expect(state()).toBe("user:ana@example.com"));
    expect(getCurrentUser).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem("access_token")).toBe("saved");
  });

  it("drops a saved token the server rejects and ends up anonymous", async () => {
    localStorage.setItem("access_token", "expired");
    vi.mocked(getCurrentUser).mockRejectedValue(new Error("401"));

    renderProvider();

    await waitFor(() => expect(state()).toBe("anonymous"));
    expect(localStorage.getItem("access_token")).toBeNull();
  });

  it("logs in: saves the token and loads the user", async () => {
    vi.mocked(apiLogin).mockResolvedValue("fresh-token");
    vi.mocked(getCurrentUser).mockResolvedValue(makeUser({ email: "ana@example.com" }));
    renderProvider();
    await waitFor(() => expect(state()).toBe("anonymous"));

    await act(async () => {
      fireEvent.click(screen.getByText("log in"));
    });

    expect(apiLogin).toHaveBeenCalledWith("ana@example.com", "secret");
    expect(localStorage.getItem("access_token")).toBe("fresh-token");
    expect(state()).toBe("user:ana@example.com");
  });

  it("logs out: forgets the token and the user", async () => {
    localStorage.setItem("access_token", "saved");
    vi.mocked(getCurrentUser).mockResolvedValue(makeUser({ email: "ana@example.com" }));
    renderProvider();
    await waitFor(() => expect(state()).toBe("user:ana@example.com"));

    fireEvent.click(screen.getByText("log out"));

    expect(state()).toBe("anonymous");
    expect(localStorage.getItem("access_token")).toBeNull();
  });

  it("switches the interface to the account's saved language once the user loads", async () => {
    localStorage.setItem("access_token", "saved");
    vi.mocked(getCurrentUser).mockResolvedValue(makeUser({ language: "es" }));
    expect(i18n.resolvedLanguage).toBe("en");

    renderProvider();

    await waitFor(() => expect(i18n.resolvedLanguage).toBe("es"));
  });
});
