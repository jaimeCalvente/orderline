// Call review: today's calls, newest first, with how each one ended.
import { $, api, callerLabel, clock, colour, h, initials, languageList, live, money, phone, throttle } from "./dom.js";
import { icon } from "./icons.js";
import { plural, t } from "./i18n.js";
import { shell } from "./shell.js";

const FILTERS = ["all", "ordered", "staff", "abandoned"];
let filter = "all";
let calls = [];

function outcome(call) {
  if (call.live) return h("span", { class: "outcome live" }, h("span", { class: "dot" }), t("calls.on_line"));
  if (call.outcome === "ordered") return h("span", { class: "outcome ordered" }, h("span", { class: "dot" }), t("calls.order", { number: call.order }));
  if (call.outcome === "staff") return h("span", { class: "outcome staff" }, h("span", { class: "dot" }), t("filter.staff"));
  return h("span", { class: "outcome" }, h("span", { class: "dot" }), t(call.items ? "calls.hung_up" : "filter.abandoned"));
}

function engineName(call) {
  return t(call.engine === "scripted" ? "engine.scripted" : call.engine === "local" ? "engine.self_hosted" : "engine.realtime_short");
}

function row(call) {
  const name = call.caller_name || callerLabel(call);
  return h("tr", {},
    h("td", {}, h("a", { class: "who", href: `/calls/${call.id}` },
      call.caller_name ? h("span", { class: `av ${colour(call.caller_name)}` }, initials(call.caller_name)) : h("span", { class: "av cx" }, icon("phone", "s")),
      h("span", {}, name, h("small", { class: "num" }, `${clock(call.started_at)}${call.caller_name ? `, ${phone(call.phone)}` : ""}`)))),
    h("td", {}, outcome(call), call.staff_reason ? h("small", {}, call.staff_reason) : null),
    h("td", { class: "hide-sm" }, languageList(call.languages)),
    h("td", { class: "hide-sm r num" }, engineName(call)),
    h("td", { class: "r num" }, call.subtotal ? money(call.subtotal) : "–"));
}

function render() {
  const shown = calls.filter((call) => filter === "all" || (call.outcome === filter && !call.live));
  const ordered = calls.filter((call) => call.outcome === "ordered").length;
  $("#counts").replaceChildren(h("span", {}, plural("calls.today", calls.length)),
    h("span", {}, plural("calls.ordered", ordered)));
  $("#filter").replaceChildren(...FILTERS.map((key) => h("button", { type: "button", "aria-pressed": String(key === filter),
    onclick: () => { filter = key; render(); } }, t(`filter.${key}`))));
  $("#rows").replaceChildren(...(shown.length ? shown.map(row) : [h("tr", {}, h("td", { colspan: 5, class: "empty" }, t("calls.none")))]));
}

async function refresh() {
  calls = await api("/api/calls");
  render();
}

await shell();
await refresh();
const update = throttle(refresh, 2000);
live((kind) => { if (kind === "call_started" || kind === "call_ended") update(); });
