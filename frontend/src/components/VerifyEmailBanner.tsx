import { useState } from "react";
import { useTranslation } from "react-i18next";
import { resendVerification } from "../api/auth";
import { useAuth } from "../context/useAuth";
import { useNow } from "../hooks/useNow";
import type { Language } from "../i18n";

const GRACE_DAYS = 7;
const MS_PER_DAY = 24 * 60 * 60 * 1000;

export default function VerifyEmailBanner() {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const now = useNow();
  const [resending, setResending] = useState(false);
  const [resent, setResent] = useState(false);

  if (!user || user.email_verified_at) return null;

  // Never negative: `now` can be a few seconds older than a sign-up that just happened (the banner is mounted
  // before the user logs in) or the device clock can be behind the server's, and either would read as "8 days left".
  const daysSinceSignup = Math.max(Math.floor((now - new Date(user.created_at).getTime()) / MS_PER_DAY), 0);
  const daysLeft = Math.max(GRACE_DAYS - daysSinceSignup, 0);

  async function handleResend() {
    setResending(true);
    try {
      await resendVerification(user!.email, i18n.resolvedLanguage as Language);
      setResent(true);
    } finally {
      setResending(false);
    }
  }

  return (
    <div className="verify-email-banner">
      <span>
        {resent ? t("verifyEmailBanner.resent") : t("verifyEmailBanner.reminder", { count: daysLeft })}
      </span>
      {!resent && (
        <button type="button" onClick={handleResend} disabled={resending}>
          {resending ? t("login.resending") : t("login.resendVerification")}
        </button>
      )}
    </div>
  );
}
