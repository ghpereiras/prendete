import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getMyPushSubscription, isPushSupported, subscribeToPush } from "../api/push";
import i18n from "../i18n";
import { makeUser } from "../test/factories";
import { isIos, isStandalone } from "../utils/platform";
import NotificationPrompt from "./NotificationPrompt";

const auth = vi.hoisted(() => ({ user: null as unknown }));
vi.mock("../context/useAuth", () => ({ useAuth: () => ({ user: auth.user }) }));
vi.mock("../api/push", () => ({
  getMyPushSubscription: vi.fn(),
  isPushSupported: vi.fn(),
  subscribeToPush: vi.fn(),
}));
vi.mock("../utils/platform", () => ({ isIos: vi.fn(), isStandalone: vi.fn() }));

const DISMISSED = (userId: number) => `push_prompt_dismissed_${userId}`;

const askText = () => i18n.t("notificationPrompt.ask");
const iosText = () => i18n.t("notificationPrompt.iosInstall");

// Lets the effect and any promise it started finish, for the cases where nothing should appear.
const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });

describe("NotificationPrompt", () => {
  beforeEach(() => {
    auth.user = makeUser({ id: 7 });
    vi.mocked(isIos).mockReturnValue(false);
    vi.mocked(isStandalone).mockReturnValue(false);
    vi.mocked(isPushSupported).mockReturnValue(true);
    vi.mocked(getMyPushSubscription).mockResolvedValue(null);
    vi.mocked(subscribeToPush).mockReset();
    vi.stubGlobal("Notification", { permission: "default" });
  });

  describe("when it asks", () => {
    it("asks a logged-in user whose browser supports push and has no subscription", async () => {
      render(<NotificationPrompt />);

      expect(await screen.findByText(askText())).toBeTruthy();
      expect(getMyPushSubscription).toHaveBeenCalledTimes(1);
    });

    it("asks again for a user whose earlier dismissal was another account's on the same device", async () => {
      localStorage.setItem(DISMISSED(99), "1");

      render(<NotificationPrompt />);

      expect(await screen.findByText(askText())).toBeTruthy();
    });

    it("shows the install instructions on iOS outside the installed app, before checking push support", async () => {
      vi.mocked(isIos).mockReturnValue(true);
      vi.mocked(isStandalone).mockReturnValue(false);
      vi.mocked(isPushSupported).mockReturnValue(false);

      render(<NotificationPrompt />);

      expect(await screen.findByText(iosText())).toBeTruthy();
      expect(isPushSupported).not.toHaveBeenCalled();
    });

    it("asks normally on iOS once the app is installed to the home screen", async () => {
      vi.mocked(isIos).mockReturnValue(true);
      vi.mocked(isStandalone).mockReturnValue(true);

      render(<NotificationPrompt />);

      expect(await screen.findByText(askText())).toBeTruthy();
      expect(screen.queryByText(iosText())).toBeNull();
    });
  });

  describe("when the account on the page changes", () => {
    it("hides the question when a demo account takes over the page", async () => {
      const { rerender } = render(<NotificationPrompt />);
      await screen.findByText(askText());

      auth.user = makeUser({ id: 8, is_guest: true });
      rerender(<NotificationPrompt />);

      expect(screen.queryByText(askText())).toBeNull();
    });

    it("asks the next account again, even after the previous one said 'not now'", async () => {
      const { rerender } = render(<NotificationPrompt />);
      await screen.findByText(askText());
      fireEvent.click(screen.getByText(i18n.t("notificationPrompt.decline")));
      expect(screen.queryByText(askText())).toBeNull();

      auth.user = makeUser({ id: 8 });
      rerender(<NotificationPrompt />);

      expect(await screen.findByText(askText())).toBeTruthy();
      expect(localStorage.getItem(DISMISSED(8))).toBeNull();
    });
  });

  describe("when it stays hidden", () => {
    it("shows nothing without a user", async () => {
      auth.user = null;

      const { container } = render(<NotificationPrompt />);
      await settle();

      expect(container.innerHTML).toBe("");
      expect(getMyPushSubscription).not.toHaveBeenCalled();
    });

    it("shows nothing to a demo account, whose notifications would never be sent", async () => {
      auth.user = makeUser({ id: 7, is_guest: true });

      const { container } = render(<NotificationPrompt />);
      await settle();

      expect(container.innerHTML).toBe("");
      expect(getMyPushSubscription).not.toHaveBeenCalled();
    });

    it("shows nothing to a user who already dismissed it", async () => {
      localStorage.setItem(DISMISSED(7), "1");

      const { container } = render(<NotificationPrompt />);
      await settle();

      expect(container.innerHTML).toBe("");
      expect(getMyPushSubscription).not.toHaveBeenCalled();
    });

    it("shows nothing when the browser does not support push", async () => {
      vi.mocked(isPushSupported).mockReturnValue(false);

      const { container } = render(<NotificationPrompt />);
      await settle();

      expect(container.innerHTML).toBe("");
      expect(getMyPushSubscription).not.toHaveBeenCalled();
    });

    it("shows nothing when the user already blocked notifications in the browser", async () => {
      vi.stubGlobal("Notification", { permission: "denied" });

      const { container } = render(<NotificationPrompt />);
      await settle();

      expect(container.innerHTML).toBe("");
      expect(getMyPushSubscription).not.toHaveBeenCalled();
    });

    it("shows nothing when this account already has a subscription", async () => {
      vi.mocked(getMyPushSubscription).mockResolvedValue({ endpoint: "https://push.example/1" } as PushSubscription);

      const { container } = render(<NotificationPrompt />);
      await waitFor(() => expect(getMyPushSubscription).toHaveBeenCalled());
      await settle();

      expect(container.innerHTML).toBe("");
    });
  });

  describe("what the buttons do", () => {
    it("remembers 'not now' for this user and closes", async () => {
      render(<NotificationPrompt />);
      await screen.findByText(askText());

      fireEvent.click(screen.getByText(i18n.t("notificationPrompt.decline")));

      expect(screen.queryByText(askText())).toBeNull();
      expect(localStorage.getItem(DISMISSED(7))).toBe("1");
      expect(localStorage.getItem(DISMISSED(99))).toBeNull();
    });

    it("treats a click outside the box on the question as 'not now'", async () => {
      const { container } = render(<NotificationPrompt />);
      await screen.findByText(askText());

      fireEvent.click(container.querySelector(".confirm-modal-backdrop")!);

      expect(screen.queryByText(askText())).toBeNull();
      expect(localStorage.getItem(DISMISSED(7))).toBe("1");
    });

    it("does not treat a click on the box itself as dismissing it", async () => {
      const { container } = render(<NotificationPrompt />);
      await screen.findByText(askText());

      fireEvent.click(container.querySelector(".confirm-modal")!);

      expect(screen.getByText(askText())).toBeTruthy();
      expect(localStorage.getItem(DISMISSED(7))).toBeNull();
    });

    it("subscribes and closes when the user accepts, without remembering a dismissal", async () => {
      vi.mocked(subscribeToPush).mockResolvedValue(undefined as never);
      render(<NotificationPrompt />);
      await screen.findByText(askText());

      await act(async () => {
        fireEvent.click(screen.getByText(i18n.t("notificationPrompt.enable")));
      });

      expect(subscribeToPush).toHaveBeenCalledTimes(1);
      expect(screen.queryByText(askText())).toBeNull();
      expect(localStorage.getItem(DISMISSED(7))).toBeNull();
    });

    it("keeps the question open and shows an error when subscribing fails", async () => {
      vi.mocked(subscribeToPush).mockRejectedValue(new Error("denied"));
      render(<NotificationPrompt />);
      await screen.findByText(askText());

      await act(async () => {
        fireEvent.click(screen.getByText(i18n.t("notificationPrompt.enable")));
      });

      expect(screen.getByText(askText())).toBeTruthy();
      expect(screen.getByText(i18n.t("notificationPrompt.error"))).toBeTruthy();
      expect(screen.getByText(i18n.t("notificationPrompt.enable"))).toBeTruthy();
    });

    it("closes the iOS instructions with 'got it' without remembering a dismissal", async () => {
      vi.mocked(isIos).mockReturnValue(true);
      render(<NotificationPrompt />);
      await screen.findByText(iosText());

      fireEvent.click(screen.getByText(i18n.t("notificationPrompt.gotIt")));

      expect(screen.queryByText(iosText())).toBeNull();
      expect(localStorage.getItem(DISMISSED(7))).toBeNull();
    });

    it("also closes the iOS instructions, without remembering, on a click outside the box", async () => {
      vi.mocked(isIos).mockReturnValue(true);
      const { container } = render(<NotificationPrompt />);
      await screen.findByText(iosText());

      fireEvent.click(container.querySelector(".confirm-modal-backdrop")!);

      expect(screen.queryByText(iosText())).toBeNull();
      expect(localStorage.getItem(DISMISSED(7))).toBeNull();
    });
  });
});
