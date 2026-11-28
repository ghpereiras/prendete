import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import AuthTopBar from "../components/AuthTopBar";
import StartDemoButton from "../components/StartDemoButton";

const REPO_URL = "https://github.com/ghpereiras/prendete";
const FEATURES = ["events", "polls", "ai"] as const;
const STACK = ["FastAPI", "React", "PostgreSQL", "AWS Bedrock", "Terraform"];

// What a visitor without a session sees at "/": what the app is, a way to try it without registering,
// and how it is built.
export default function Landing() {
  const { t, i18n } = useTranslation();
  const lang = i18n.resolvedLanguage === "en" ? "en" : "es";

  return (
    <div className="landing">
      <AuthTopBar />
      <section className="landing-hero">
        <h1>{t("landing.title")}</h1>
        <p className="landing-subtitle">{t("landing.subtitle")}</p>
        <div className="landing-actions">
          <StartDemoButton className="button-link landing-demo" />
          <div className="landing-links">
            <Link className="landing-secondary" to="/login">
              {t("login.title")}
            </Link>
            <Link className="landing-secondary" to="/register">
              {t("login.registerLink")}
            </Link>
          </div>
        </div>
        <p className="hint">{t("landing.demoHint")}</p>
      </section>

      <section className="landing-features">
        {FEATURES.map((feature) => (
          <article key={feature} className="landing-feature">
            <img
              src={`/landing/${feature}-${lang}.jpg`}
              alt={t(`landing.features.${feature}.alt`)}
              width={720}
              height={540}
              loading="lazy"
            />
            <h2>{t(`landing.features.${feature}.title`)}</h2>
            <p>{t(`landing.features.${feature}.body`)}</p>
          </article>
        ))}
      </section>

      <section className="landing-built">
        <h2>{t("landing.builtWith")}</h2>
        <ul className="landing-stack">
          {STACK.map((name) => (
            <li key={name}>{name}</li>
          ))}
        </ul>
        <p>
          <a href={REPO_URL} target="_blank" rel="noreferrer">
            {t("landing.sourceCode")}
          </a>
          {" · "}
          <a href={`${REPO_URL}/blob/main/docs/create-with-ai.md`} target="_blank" rel="noreferrer">
            {t("landing.aiNotes")}
          </a>
        </p>
      </section>

      <footer className="landing-footer">
        <Link to="/privacy">{t("privacy.title")}</Link>
        {" · "}
        <Link to="/terms">{t("terms.title")}</Link>
      </footer>
    </div>
  );
}
