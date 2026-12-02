// Small helpers for building the page without innerHTML, so words from calls are never parsed as markup.
import { currentLanguage, numberTag, SUPPORTED, t } from "./i18n.js";

export function h(tag, attributes = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes || {})) {
    if (value === false || value === null || value === undefined) continue;
    if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else if (name === "class") element.className = value;
    else if (value === true) element.setAttribute(name, "");
    else element.setAttribute(name, value);
  }
  return append(element, ...children);
}

export function append(element, ...children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    element.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return element;
}

export const $ = (selector, root = document) => root.querySelector(selector);

// GET requests for the board carry the user's language, so item names on tickets come back in it.
function inLanguage(path) {
  return `${path}${path.includes("?") ? "&" : "?"}lang=${currentLanguage()}`;
}

export async function api(path, options = {}) {
  const getting = (options.method || "GET").toUpperCase() === "GET" && path.startsWith("/api/");
  const response = await fetch(getting ? inLanguage(path) : path, {
    headers: options.body ? { "Content-Type": "application/json" } : {},
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  if (response.status === 401) location.assign(`/login?next=${encodeURIComponent(location.pathname)}`);
  if (!response.ok) throw new Error(`${response.status} ${await response.text()}`);
  return response.json();
}

// Server-sent events with automatic reconnects; `onEvent(kind, data)` for every message.
export function live(onEvent) {
  const source = new EventSource("/api/events");
  for (const kind of ["call_started", "turn", "tool", "reply", "interruption", "language", "staff", "call_ended", "order"]) {
    source.addEventListener(kind, (event) => onEvent(kind, JSON.parse(event.data)));
  }
  return source;
}

// Refresh at most every `ms`, however many events arrive.
export function throttle(fn, ms) {
  let timer = null;
  let pending = false;
  return () => {
    if (timer) { pending = true; return; }
    fn();
    timer = setTimeout(() => { timer = null; if (pending) { pending = false; fn(); } }, ms);
  };
}

// Money in the restaurant's currency, written the way the staff member's language writes it: "€31.25", "31,25 €".
let currency = "EUR";
export function setCurrency(code) { if (code) currency = code; }
export const money = (value) =>
  new Intl.NumberFormat(numberTag(), { style: "currency", currency }).format(Number(value || 0));
export const thousands = (n) => Number(n).toLocaleString(numberTag());

// Times arrive in the restaurant's own time zone ("2026-12-01T12:31:05-06:00"); show them as they are.
export function clock(iso) {
  const match = /T(\d{2}):(\d{2})/.exec(iso || "");
  return match ? `${match[1]}:${match[2]}` : "";
}

export function elapsed(ms) {
  const seconds = Math.max(0, Math.round(ms / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

// No caller number at all, or the stand-ins phone networks send when a caller hides theirs: staff can't call back.
const WITHHELD = new Set(["266696687", "86282452253", "7378742833", "2562533", "774283"]);
export const isWithheld = (number) => !!number && (!/\d/.test(number) || WITHHELD.has(number.replace(/\D/g, "")));

export function phone(number) {
  if (isWithheld(number)) return t("phone.withheld");
  const berlin = /^\+49(30)(\d{5})(\d+)$/.exec(number || "");
  if (berlin) return `+49 ${berlin[1]} ${berlin[2]} ${berlin[3]}`;
  const german = /^\+49(\d{3,4})(\d+)$/.exec(number || "");
  if (german) return `+49 ${german[1]} ${german[2]}`;
  const us = /^\+1(\d{3})(\d{3})(\d{4})$/.exec(number || "");
  if (us) return `(${us[1]}) ${us[2]}-${us[3]}`;
  return number || t("phone.unknown");
}

export function initials(name) {
  return (name || "").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
}

export function colour(seed) {
  let n = 0;
  for (const ch of seed || "") n = (n * 31 + ch.charCodeAt(0)) % 997;
  return `c${n % 5}`;
}

export const languageName = (code) => (SUPPORTED.includes(code) ? t(`lang.name.${code}`) : code);
export const languageList = (codes) => (codes || "en").split(",").map(languageName).join(t("lang.then"));

// A cart line as a ticket shows it: the name, with the size unless it is the ordinary one.
export const lineName = (line) => (line.size_name && line.size !== "regular" ? `${line.name}, ${line.size_name}` : line.name);

// "Browser test call", or the caller's number.
export const callerLabel = (call) => (call.channel === "browser" ? t("call.browser") : phone(call.phone));

export function setText(selector, text) {
  const element = $(selector);
  if (element) element.textContent = text;
}
