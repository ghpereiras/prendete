import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { getSampleInvite } from "../api/auth";
import { useAuth } from "../context/AuthContext";

// Shown on every screen of a demo account. The sample event owned by someone else can only be reached
// through its invite link, like any event, so the link lives here.
export default function GuestBanner() {
  const { t } = useTranslation();
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [inviteToken, setInviteToken] = useState<string | null>(null);
  const isGuest = user?.is_guest ?? false;

  useEffect(() => {
    if (!isGuest) return;
    getSampleInvite()
      .then(({ event_invite_token }) => setInviteToken(event_invite_token))
      .catch(() => setInviteToken(null));
  }, [isGuest]);

  if (!isGuest) return null;

  function signUp() {
    logout();
    navigate("/register");
  }

  return (
    <div className="guest-banner">
      <span>{t("demo.banner.text")}</span>
      {inviteToken && <Link to={`/invite/${inviteToken}`}>{t("demo.banner.sampleInvite")}</Link>}
      <button type="button" onClick={signUp}>
        {t("demo.banner.signUp")}
      </button>
    </div>
  );
}
