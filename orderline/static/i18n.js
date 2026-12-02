// The staff screens in German, English and Spanish. Every visible word lives in /static/locales/<code>.json and is
// looked up with t(); the code and the pages hold keys, never sentences (tests/test_ui_strings.py checks that).
export const SUPPORTED = ["de", "en", "es"];
const TAGS = { de: "de-DE", en: "en-IE", es: "es-ES" };   // number formats
let messages = {};
let fallback = {};
let language = "en";

async function load(code) {
  const response = await fetch(`/static/locales/${code}.json`);
  return response.ok ? response.json() : {};
}

function remembered() {
  try { return localStorage.getItem("orderline-language"); } catch { return null; }
}

// The language the signed-in user picked is kept on their account; the sign-in page and the open demo have none.
async function accountLanguage() {
  try {
    const response = await fetch("/api/me");
    return response.ok ? (await response.json()).language : null;
  } catch {
    return null;
  }
}

export async function initI18n() {
  const wanted = (await accountLanguage()) || remembered() || (navigator.language || "en").slice(0, 2);
  language = SUPPORTED.includes(wanted) ? wanted : "en";
  const [chosen, english] = await Promise.all([load(language), language === "en" ? null : load("en")]);
  messages = chosen;
  fallback = english || chosen;
  document.documentElement.lang = language;
  applyStatic();
}

export const currentLanguage = () => language;
export const numberTag = () => TAGS[language];

export function t(key, values = {}) {
  const text = messages[key] ?? fallback[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, name) => String(values[name] ?? ""));
}

// "calls_one" / "calls_other": the count picks the form, {n} is the count.
export const plural = (key, n, values = {}) => t(`${key}_${n === 1 ? "one" : "other"}`, { n, ...values });

// Text that is part of the page itself: data-i18n (text), data-i18n-aria, data-i18n-placeholder.
export function applyStatic(root = document) {
  for (const element of root.querySelectorAll("[data-i18n]")) element.textContent = t(element.dataset.i18n);
  for (const element of root.querySelectorAll("[data-i18n-aria]")) element.setAttribute("aria-label", t(element.dataset.i18nAria));
  for (const element of root.querySelectorAll("[data-i18n-placeholder]")) element.setAttribute("placeholder", t(element.dataset.i18nPlaceholder));
}

export async function chooseLanguage(code) {
  if (!SUPPORTED.includes(code)) return;
  try { localStorage.setItem("orderline-language", code); } catch { /* private window */ }
  try {
    await fetch("/api/me/language", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ language: code }) });
  } catch { /* the choice still applies in this browser */ }
  location.reload();
}
