import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import i18n from "../i18n";

// Tests assert on the app's own English strings (through i18n.t), so pin the language: the app would
// otherwise pick it from the browser, and an account's saved language can change it mid-test.
beforeEach(async () => {
  await i18n.changeLanguage("en");
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  sessionStorage.clear();
  window.location.hash = "";
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});
