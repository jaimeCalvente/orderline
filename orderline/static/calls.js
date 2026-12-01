// Call review: today's calls, newest first, with how each one ended.
import { $, api, clock, colour, h, initials, languageList, live, money, phone, throttle } from "./dom.js";
import { icon } from "./icons.js";
import { shell } from "./shell.js";

const FILTERS = [["all", "All"], ["ordered", "Ordered"], ["staff", "Asked for a person"], ["abandoned", "No order"]];
let filter = "all";
let calls = [];

function outcome(call) {
  if (call.live) return h("span", { class: "outcome live" }, h("span", { class: "dot" }), "On the line");
  if (call.outcome === "ordered") return h("span", { class: "outcome ordered" }, h("span", { class: "dot" }), `Order ${call.order}`);
  if (call.outcome === "staff") return h("span", { class: "outcome staff" }, h("span", { class: "dot" }), "Asked for a person");
  return h("span", { class: "outcome" }, h("span", { class: "dot" }), call.items ? "Hung up before confirming" : "No order");
}

function row(call) {
  const name = call.caller_name || (call.channel === "browser" ? "Browser test call" : phone(call.phone));
  return h("tr", {},
    h("td", {}, h("a", { class: "who", href: `/calls/${call.id}` },
      call.caller_name ? h("span", { class: `av ${colour(call.caller_name)}` }, initials(call.caller_name)) : h("span", { class: "av cx" }, icon("phone", "s")),
      h("span", {}, name, h("small", { class: "num" }, `${clock(call.started_at)}${call.caller_name ? `, ${phone(call.phone)}` : ""}`)))),
    h("td", {}, outcome(call), call.staff_reason ? h("small", {}, call.staff_reason) : null),
    h("td", { class: "hide-sm" }, languageList(call.languages)),
    h("td", { class: "hide-sm r num" }, call.engine === "scripted" ? "Scripted" : call.engine === "local" ? "Self-hosted" : "Realtime"),
    h("td", { class: "r num" }, call.subtotal ? money(call.subtotal) : "–"));
}

function render() {
  const shown = calls.filter((call) => filter === "all" || (call.outcome === filter && !call.live));
  const ordered = calls.filter((call) => call.outcome === "ordered").length;
  $("#counts").replaceChildren(h("span", {}, h("b", { class: "num" }, calls.length), " calls today"),
    h("span", {}, h("b", { class: "num" }, ordered), " ended in an order"));
  $("#filter").replaceChildren(...FILTERS.map(([key, label]) => h("button", { type: "button", "aria-pressed": String(key === filter),
    onclick: () => { filter = key; render(); } }, label)));
  $("#rows").replaceChildren(...(shown.length ? shown.map(row) : [h("tr", {}, h("td", { colspan: 5, class: "empty" }, "No calls here yet."))]));
}

async function refresh() {
  calls = await api("/api/calls");
  render();
}

await shell();
await refresh();
const update = throttle(refresh, 2000);
live((kind) => { if (kind === "call_started" || kind === "call_ended") update(); });
