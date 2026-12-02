// Orders: the kitchen's view, one column per state; staff move each order along.
import { $, api, clock, h, languageName, lineName, live, money, throttle } from "./dom.js";
import { icon } from "./icons.js";
import { plural, t } from "./i18n.js";
import { shell } from "./shell.js";

// [state, the state the button moves it to, the button's text key]
const COLUMNS = [
  ["callback", "preparing", "orders.confirmed_by_phone"],
  ["preparing", "ready", "orders.mark_ready"],
  ["ready", "picked_up", "state.picked_up"],
  ["picked_up", null, null],
  ["rejected", null, null],
];

function slip(order, next, action) {
  const lines = order.lines.map((line) => h("div", { class: "t-line" },
    h("span", { class: "q num" }, line.quantity),
    h("b", {}, lineName(line)),
    h("span", { class: "p num" }, money(line.total)),
    line.modifiers.length ? h("small", {}, line.modifiers.join(", ")) : null,
    (line.includes || []).length ? h("small", {}, line.includes.map((part) => `${part.quantity} ${part.name}`).join(", ")) : null));
  // An order the agent held because it is too big to confirm alone: staff phone the caller, then accept or reject it.
  const decide = (decision) => async (event) => {
    event.currentTarget.disabled = true;
    await api(`/api/orders/${order.number}/decision`, { method: "POST", body: { decision } });
    refresh();
  };
  const button = order.state === "callback"
    ? h("span", { class: "acts" },
      h("button", { class: "btn sm", type: "button", onclick: decide("reject") }, t("orders.reject")),
      h("button", { class: "btn sm primary", type: "button", onclick: decide("accept") }, icon("check", "s"), t("orders.accept")))
    : next
    ? h("button", { class: `btn sm${next === "ready" ? " primary" : ""}`, type: "button",
      onclick: async (event) => {
        event.currentTarget.disabled = true;
        await api(`/api/orders/${order.number}/state`, { method: "POST", body: { state: next } });
        refresh();
      } }, next === "ready" ? icon("check", "s") : null, t(action))
    : null;
  return h("article", { class: "slip" },
    h("header", {}, h("span", { class: "no num" }, order.number), h("b", {}, order.customer_name),
      h("time", { class: "num" }, clock(order.pickup_at))),
    h("div", { class: "meta" }, h("span", {}, t("orders.called", { time: clock(order.created_at) })),
      h("span", {}, t("orders.language", { language: languageName(order.language) })),
      h("a", { href: `/calls/${order.call_id}` }, t("orders.call"))),
    h("div", { class: "lines" }, lines),
    h("footer", {}, h("span", { class: "total num" }, money(order.subtotal)), h("small", {}, t("orders.vat")), button));
}

async function refresh() {
  const orders = await api("/api/orders");
  const byState = Object.groupBy(orders, (order) => order.state);
  const count = (state) => (byState[state] || []).length;
  $("#counts").replaceChildren(
    h("span", {}, plural("orders.preparing", count("preparing"))),
    h("span", {}, plural("orders.ready", count("ready"))),
    h("span", {}, plural("orders.picked_up", count("picked_up"))));
  // The callback and rejected columns only appear when they have orders.
  $("#columns").replaceChildren(...COLUMNS.filter(([state]) => !["callback", "rejected"].includes(state) || byState[state]).map(([state, next, action]) => {
    const list = byState[state] || [];
    const shown = state === "picked_up" ? list.slice(0, 8) : list;
    return h("section", { class: "col", "aria-label": t(`column.${state}`) },
      h("h2", {}, t(`column.${state}`), h("span", { class: "num" }, list.length)),
      h("div", { class: "stack" }, shown.length ? shown.map((order) => slip(order, next, action))
        : h("p", { class: "empty panel" }, t("orders.nothing"))));
  }));
}

await shell();
await refresh();
const update = throttle(refresh, 1500);
live((kind) => { if (kind === "order") update(); });
