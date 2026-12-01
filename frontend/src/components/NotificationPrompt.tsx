import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { getMyPushSubscription, isPushSupported, subscribeToPush } from "../api/push";
import { useAuth } from "../context/useAuth";
import { isIos, isStandalone } from "../utils/platform";

const DISMISSED_KEY_PREFIX = "push_prompt_dismissed_";

type PromptState = "hidden" | "ios-install" | "ask";

export default function NotificationPrompt() {
  const { t } = useTranslation();
  const { user } = useAuth();
  // Which account the push question is for (set once the browser says it has no subscription for it) and which
  // account's prompt was closed during this session. They hold user ids, not booleans, so a different account
  // logging in on the same page starts clean.
  const [askedFor, setAskedFor] = useState<number | null>(null);
  const [closedFor, setClosedFor] = useState<number | null>(null);
  const [enabling, setEnabling] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Demo accounts get no notifications: nothing real would ever be sent to them.
  const userId = user && !user.is_guest ? user.id : null;
  // Scoped per user id: a device's browser is often shared between app
  // accounts, and one user's dismissal (or subscription) shouldn't hide
  // the prompt for another user who never actually enabled push.
  const dismissed = userId !== null && !!localStorage.getItem(DISMISSED_KEY_PREFIX + userId);

  // iOS Safari only exposes PushManager to an installed (standalone) home
  // screen app — isPushSupported() is correctly false in a regular tab, but
  // that's exactly the case where we need to show the install instructions,
  // so this has to be decided before (not after) the support check below.
  // It needs no request, so it is worked out while rendering and not in the effect.
  const needsIosInstall = userId !== null && !dismissed && isIos() && !isStandalone();

  useEffect(() => {
    if (!user || user.is_guest) return;
    if (localStorage.getItem(DISMISSED_KEY_PREFIX + user.id)) return;
    // The iOS instructions are derived above, so there is nothing to ask here.
    if (isIos() && !isStandalone()) return;

    if (!isPushSupported()) return;
    if (Notification.permission === "denied") return;

    let cancelled = false;
    getMyPushSubscription().then((subscription) => {
      if (cancelled || subscription) return;
      setAskedFor(user.id);
    });
    return () => {
      cancelled = true;
    };
  }, [user]);

  const state: PromptState =
    userId === null || closedFor === userId
      ? "hidden"
      : needsIosInstall
        ? "ios-install"
        : askedFor === userId
          ? "ask"
          : "hidden";

  function dismiss(persist: boolean) {
    if (persist && user) localStorage.setItem(DISMISSED_KEY_PREFIX + user.id, "1");
    setClosedFor(userId);
  }

  async function handleEnable() {
    setError(null);
    setEnabling(true);
    try {
      await subscribeToPush();
      setClosedFor(userId);
    } catch {
      setError("notificationPrompt.error");
    } finally {
      setEnabling(false);
    }
  }

  if (state === "hidden") return null;

  return (
    <div
      className="confirm-modal-backdrop"
      onClick={() => {
        if (!enabling) dismiss(state === "ask");
      }}
    >
      <div className="confirm-modal" onClick={(e) => e.stopPropagation()}>
        {state === "ios-install" ? (
          <>
            <p>{t("notificationPrompt.iosInstall")}</p>
            <div className="confirm-modal-actions">
              <button type="button" onClick={() => dismiss(false)}>
                {t("notificationPrompt.gotIt")}
              </button>
            </div>
          </>
        ) : (
          <>
            <p>{t("notificationPrompt.ask")}</p>
            {error && <p className="error">{t(error)}</p>}
            <div className="confirm-modal-actions">
              <button type="button" onClick={() => dismiss(true)} disabled={enabling}>
                {t("notificationPrompt.decline")}
              </button>
              <button type="button" onClick={handleEnable} disabled={enabling}>
                {enabling ? t("notificationPrompt.enabling") : t("notificationPrompt.enable")}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
