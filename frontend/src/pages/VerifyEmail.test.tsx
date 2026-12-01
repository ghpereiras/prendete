import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { verifyEmail } from "../api/auth";
import i18n from "../i18n";
import VerifyEmail from "./VerifyEmail";

vi.mock("../api/auth", () => ({ verifyEmail: vi.fn() }));
// The page's own logic is under test, not the top bar or the header title it feeds.
vi.mock("../components/AuthTopBar", () => ({ default: () => null }));
vi.mock("../context/usePageTitle", () => ({ usePageTitle: () => {} }));

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/verify-email/:token" element={<VerifyEmail />} />
        <Route path="/verify-email" element={<VerifyEmail />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("VerifyEmail", () => {
  beforeEach(() => {
    vi.mocked(verifyEmail).mockReset();
  });

  it("shows that it is verifying while the request is pending", () => {
    vi.mocked(verifyEmail).mockReturnValue(new Promise(() => {}));
    renderAt("/verify-email/abc123");

    expect(screen.getByText(i18n.t("verifyEmail.verifying"))).toBeTruthy();
    expect(verifyEmail).toHaveBeenCalledWith("abc123");
  });

  it("shows success and a link to log in when the token is accepted", async () => {
    vi.mocked(verifyEmail).mockResolvedValue(undefined);
    renderAt("/verify-email/abc123");

    expect(await screen.findByText(i18n.t("verifyEmail.success"))).toBeTruthy();
    expect(screen.queryByText(i18n.t("verifyEmail.verifying"))).toBeNull();
    const link = screen.getByRole("link", { name: i18n.t("login.title") });
    expect(link.getAttribute("href")).toBe("/login");
  });

  it("shows an error when the token is rejected", async () => {
    vi.mocked(verifyEmail).mockRejectedValue(new Error("invalid"));
    renderAt("/verify-email/abc123");

    expect(await screen.findByText(i18n.t("verifyEmail.error"))).toBeTruthy();
    expect(screen.queryByText(i18n.t("verifyEmail.success"))).toBeNull();
  });

  it("does not show the answer for one link as the answer for another link", async () => {
    vi.mocked(verifyEmail).mockResolvedValueOnce(undefined).mockReturnValueOnce(new Promise(() => {}));
    function GoToOtherLink() {
      const navigate = useNavigate();
      return <button onClick={() => navigate("/verify-email/second")}>other link</button>;
    }
    render(
      <MemoryRouter initialEntries={["/verify-email/first"]}>
        <Routes>
          <Route
            path="/verify-email/:token"
            element={
              <>
                <VerifyEmail />
                <GoToOtherLink />
              </>
            }
          />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByText(i18n.t("verifyEmail.success"))).toBeTruthy();

    fireEvent.click(screen.getByText("other link"));

    expect(screen.getByText(i18n.t("verifyEmail.verifying"))).toBeTruthy();
    expect(screen.queryByText(i18n.t("verifyEmail.success"))).toBeNull();
    expect(verifyEmail).toHaveBeenLastCalledWith("second");
  });

  it("shows an error without calling the API when there is no token in the URL", async () => {
    renderAt("/verify-email");

    expect(await screen.findByText(i18n.t("verifyEmail.error"))).toBeTruthy();
    expect(verifyEmail).not.toHaveBeenCalled();
  });
});
