import i18n from "i18next";
import LanguageDetector from "i18next-browser-languagedetector";
import { initReactI18next } from "react-i18next";
import en from "./locales/en.json";
import es from "./locales/es.json";

export const SUPPORTED_LANGUAGES = ["es", "en"] as const;
export type Language = (typeof SUPPORTED_LANGUAGES)[number];

// First language in the browser's preference list that the app has; English
// when none of them is supported (fr, pt, de...), since a visitor who doesn't
// read Spanish is better served by it. The fallbackLng below only fills in
// missing keys, it is not used to pick the starting language.
export function browserLanguage(preferences: readonly string[]): Language {
  for (const tag of preferences) {
    const base = tag.toLowerCase().split("-")[0];
    const match = SUPPORTED_LANGUAGES.find((language) => language === base);
    if (match) return match;
  }
  return "en";
}

const detector = new LanguageDetector();
detector.addDetector({
  name: "supportedBrowserLanguage",
  lookup: () =>
    typeof navigator === "undefined"
      ? undefined
      : browserLanguage(navigator.languages?.length ? navigator.languages : [navigator.language]),
});

i18n
  .use(detector)
  .use(initReactI18next)
  .init({
    resources: {
      es: { translation: es },
      en: { translation: en },
    },
    fallbackLng: "es",
    supportedLngs: SUPPORTED_LANGUAGES,
    detection: {
      // An explicit choice (the language switcher, or the account's language
      // after logging in) wins; otherwise the browser's language decides.
      order: ["localStorage", "supportedBrowserLanguage"],
      caches: ["localStorage"],
      lookupLocalStorage: "prendete_language",
    },
    interpolation: { escapeValue: false },
  });

export default i18n;
