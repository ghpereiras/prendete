import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/useAuth";
import { readGoogleCallback } from "../utils/googleAuth";

export default function GoogleCallback() {
  const { t } = useTranslation();
  const { loginWithGoogle } = useAuth();
  const navigate = useNavigate();
  const [failed, setFailed] = useState(false);
  // StrictMode runs effects twice in dev, but the pending state is read once.
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;

    // One path that either finishes the sign-in or throws, so the failure state is set from a single place
    // (the catch) and never synchronously inside the effect. A pending sign-in that cannot be read now counts
    // as a failure too, instead of crashing the page.
    async function finishSignIn() {
      const result = readGoogleCallback(window.location.hash);
      if (!result) throw new Error("This browser has no matching Google sign-in in progress");
      await loginWithGoogle(result.idToken, result.nonce);
      navigate(result.returnTo, { replace: true });
    }
    finishSignIn().catch(() => setFailed(true));
  }, [loginWithGoogle, navigate]);

  if (failed) {
    return (
      <div className="auth-page">
        <p className="error">{t("google.error")}</p>
        <Link to="/login">{t("login.title")}</Link>
      </div>
    );
  }
  return (
    <div className="auth-page">
      <p>{t("google.signingIn")}</p>
    </div>
  );
}
