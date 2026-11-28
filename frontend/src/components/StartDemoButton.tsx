import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { ApiError, isServerUnavailable } from "../api/client";
import { useAuth } from "../context/AuthContext";

interface Props {
  className?: string;
  children?: ReactNode;
}

// Starts a demo account (sample data, deleted after a day) and goes to the home screen.
export default function StartDemoButton({ className, children }: Props) {
  const { t } = useTranslation();
  const { loginAsGuest } = useAuth();
  const navigate = useNavigate();
  const [starting, setStarting] = useState(false);
  const [slow, setSlow] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    setError(null);
    setStarting(true);
    setSlow(false);
    // The free-tier server may be asleep on the first visit; say so instead of looking frozen.
    const slowTimeout = setTimeout(() => setSlow(true), 4000);
    try {
      await loginAsGuest();
      navigate("/events");
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) setError("demo.errorBusy");
      else if (isServerUnavailable(err)) setError("common.serverUnavailable");
      else setError("demo.error");
    } finally {
      clearTimeout(slowTimeout);
      setSlow(false);
      setStarting(false);
    }
  }

  return (
    <>
      <button type="button" className={className} onClick={start} disabled={starting}>
        {starting ? t("demo.starting") : (children ?? t("demo.start"))}
      </button>
      {slow && <p className="hint">{t("login.slowServer")}</p>}
      {error && <p className="error">{t(error)}</p>}
    </>
  );
}
