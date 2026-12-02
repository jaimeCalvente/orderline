// Orders: the kitchen's view, one column per state; staff move each order along.
import { $, api, clock, h, LANGUAGES, live, money, throttle } from "./dom.js";
import { icon } from "./icons.js";
import { shell } from "./shell.js";

const COLUMNS = [
  ["callback", "Needs a callback", "preparing", "Confirmed by phone"],
  ["preparing", "Preparing", "ready", "Mark ready"],
  ["ready", "Ready for pickup", "picked_up", "Picked up"],
  ["picked_up", "Picked up", null, null],
  ["rejected", "Rejected", null, null],
];

function slip(order, next, action) {
  const lines = order.lines.map((line) => h("div", { class: "t-line" },
    h("span", { class: "q num" }, line.quantity),
    h("b", {}, line.size_name && !["regular", "normal"].includes(line.size_name) ? `${line.name}, ${line.size_name}` : line.name),
    h("span", { class: "p num" }, money(line.total)),
    line.modifiers.length ? h("small", {}, line.modifiers.join(", ")) : null));
  // An order the agent held because it is too big to confirm alone: staff phone the caller, then accept or reject it.
  const decide = (decision) => async (event) => {
    event.currentTarget.disabled = true;
    await api(`/api/orders/${order.number}/decision`, { method: "POST", body: { decision } });
    refresh();
  };
  const button = order.state === "callback"
    ? h("span", { class: "acts" },
      h("button", { class: "btn sm", type: "button", onclick: decide("reject") }, "Reject"),
      h("button", { class: "btn sm primary", type: "button", onclick: decide("accept") }, icon("check", "s"), "Accept"))
    : next
    ? h("button", { class: `btn sm${next === "ready" ? " primary" : ""}`, type: "button",
      onclick: async (event) => {
        event.currentTarget.disabled = true;
        await api(`/api/orders/${order.number}/state`, { method: "POST", body: { state: next } });
        refresh();
      } }, next === "ready" ? icon("check", "s") : null, action)
    : null;
  return h("article", { class: "slip" },
    h("header", {}, h("span", { class: "no num" }, order.number), h("b", {}, order.customer_name),
      h("time", { class: "num" }, clock(order.pickup_at))),
    h("div", { class: "meta" }, h("span", {}, `Called ${clock(order.created_at)}`),
      h("span", {}, `Ordered in ${LANGUAGES[order.language] || order.language}`),
      h("a", { href: `/calls/${order.call_id}` }, "Call")),
    h("div", { class: "lines" }, lines),
    h("footer", {}, h("span", { class: "total num" }, money(order.subtotal)), h("small", {}, "incl. VAT"), button));
}

async function refresh() {
  const orders = await api("/api/orders");
  const byState = Object.groupBy(orders, (order) => order.state);
  $("#counts").replaceChildren(
    h("span", {}, h("b", { class: "num" }, (byState.preparing || []).length), " preparing"),
    h("span", {}, h("b", { class: "num" }, (byState.ready || []).length), " ready"),
    h("span", {}, h("b", { class: "num" }, (byState.picked_up || []).length), " picked up today"));
  // The callback and rejected columns only appear when they have orders.
  $("#columns").replaceChildren(...COLUMNS.filter(([state]) => !["callback", "rejected"].includes(state) || byState[state]).map(([state, label, next, action]) => {
    const list = byState[state] || [];
    const shown = state === "picked_up" ? list.slice(0, 8) : list;
    return h("section", { class: "col", "aria-label": label },
      h("h2", {}, label, h("span", { class: "num" }, list.length)),
      h("div", { class: "stack" }, shown.length ? shown.map((order) => slip(order, next, action))
        : h("p", { class: "empty panel" }, "Nothing here.")));
  }));
}

await shell();
await refresh();
const update = throttle(refresh, 1500);
live((kind) => { if (kind === "order") update(); });
