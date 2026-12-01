import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { verifyEmail } from "../api/auth";
import AuthTopBar from "../components/AuthTopBar";
import { usePageTitle } from "../context/usePageTitle";

type Status = "verifying" | "success" | "error";

export default function VerifyEmail() {
  const { t } = useTranslation();
  const { token } = useParams<{ token: string }>();
  // What the server answered, and for which token. The status shown is derived from it while rendering:
  // no token is an error with nothing to ask, and an answer for another token does not count.
  const [outcome, setOutcome] = useState<{ token: string; status: "success" | "error" } | null>(null);
  const status: Status = !token ? "error" : outcome?.token === token ? outcome.status : "verifying";

  usePageTitle(t("verifyEmail.title"));

  useEffect(() => {
    if (!token) return;
    verifyEmail(token)
      .then(() => setOutcome({ token, status: "success" }))
      .catch(() => setOutcome({ token, status: "error" }));
  }, [token]);

  return (
    <div className="auth-page">
      <AuthTopBar />
      <div className="auth-form">
        <h1>{t("verifyEmail.title")}</h1>
        {status === "verifying" && <p>{t("verifyEmail.verifying")}</p>}
        {status === "success" && (
          <>
            <p>{t("verifyEmail.success")}</p>
            <Link to="/login" className="button-link">
              {t("login.title")}
            </Link>
          </>
        )}
        {status === "error" && <p className="error">{t("verifyEmail.error")}</p>}
      </div>
    </div>
  );
}
