import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import StartDemoButton from "./StartDemoButton";

// What a visitor sees instead of a join/vote form when an invite link can't be used:
// "event" and "poll" are demo items (not real), "real" is a real invitation opened from a demo account.
export default function DemoNotice({ kind, returnTo }: { kind: "event" | "poll" | "real"; returnTo?: string }) {
  const { t } = useTranslation();
  const { user, loading, logout } = useAuth();
  const navigate = useNavigate();

  function signUp() {
    logout();
    navigate("/register", { state: returnTo ? { from: returnTo } : undefined });
  }

  // Which button to offer depends on who is looking, which isn't known until the session has loaded.
  if (loading) return <p className="page">{t("common.loading")}</p>;

  return (
    <div className="page demo-notice">
      <h2>{t(`demo.notice.${kind}.title`)}</h2>
      <p>{t(`demo.notice.${kind}.body`)}</p>
      {kind === "real" ? (
        <button type="button" className="button-link" onClick={signUp}>
          {t("demo.banner.signUp")}
        </button>
      ) : user?.is_guest ? (
        <Link to="/">{t("demo.notice.backHome")}</Link>
      ) : (
        <StartDemoButton className="button-link" />
      )}
    </div>
  );
}
