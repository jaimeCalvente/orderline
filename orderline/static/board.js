// The service board: every reply today against the target, the calls on the line as tickets, the kitchen queue.
import { $, api, colour, elapsed, clock, h, initials, LANGUAGES, languageList, live, money, phone, throttle, thousands } from "./dom.js";
import { icon, svg } from "./icons.js";
import { shell } from "./shell.js";

const STAGES = ["greeting", "taking", "read_back", "confirmed"];
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
let fetchedAt = 0;
let target = 2000;

function title(nowIso) {
  const [date, time] = nowIso.split("T");
  const [y, m, d] = date.split("-").map(Number);
  const weekday = DAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()];
  const hour = Number(time.slice(0, 2));
  const service = hour < 16 ? "Lunch service" : "Dinner service";
  return `${service}, ${weekday} ${d} ${MONTHS[m - 1]}`;
}

function counts(data) {
  const parts = [
    h("span", {}, `${data.restaurant.name}, ${data.restaurant.city}`),
    h("span", {}, h("b", { class: "num" }, thousands(data.calls)), data.calls === 1 ? " call today" : " calls today"),
    h("span", {}, h("b", { class: "num" }, thousands(data.orders)), ` orders, ${money(data.revenue)}`),
  ];
  if (data.needs_staff) {
    parts.push(h("span", {}, h("b", { class: "num" }, data.needs_staff), data.needs_staff === 1 ? " caller asked for a person" : " callers asked for a person"));
  }
  $("#counts").replaceChildren(...parts);
}

function facts(data) {
  const r = data.replies;
  $("#p50").replaceChildren(r.p50 === null ? "–" : thousands(r.p50), h("em", {}, "ms"));
  let sentence = r.count
    ? `${thousands(r.within_target)} of ${thousands(r.count)} replies started within the ${r.target_ms} ms target.`
    : "No replies yet today. Place a test call to see the first one.";
  if (data.slow_window) sentence += ` Most of the slow ones came around ${data.slow_window}.`;
  $("#sentence").textContent = sentence;
  const parts = [["Transcribe", "k-stt", r.parts.transcribe_ms], ["Model", "k-llm", r.parts.model_ms],
    ["Cart tool", "k-tool", r.parts.tool_ms], ["First audio", "k-tts", r.parts.audio_ms]];
  const sum = parts.reduce((total, [, , value]) => total + (value || 0), 0) || 1;
  $("#split-bar").replaceChildren(...parts.map(([label, cls, value]) => {
    const segment = h("i", { class: cls, title: `${label} ${value ?? "–"} ms` });
    segment.style.width = `${((value || 0) / sum) * 100}%`;
    return segment;
  }));
  $("#split-list").replaceChildren(...parts.map(([label, cls, value]) => h("li", {}, h("i", { class: cls }), label, h("b", {}, value ?? "–"))));
  $("#barge-count").textContent = thousands(data.interruptions.count);
  $("#barge-ms").textContent = data.interruptions.count ? `agent quiet in ${data.interruptions.median_ms} ms, median` : "none yet";
  $("#readbacks").textContent = `${data.read_backs.matched} of ${data.read_backs.orders}`;
}

function minutes(iso) {
  const [, time] = iso.split("T");
  const [hh, mm, ss] = time.slice(0, 8).split(":").map(Number);
  return hh * 60 + mm + (ss || 0) / 60;
}

function chart(data) {
  const W = 880, H = 215, LEFT = 44, RIGHT = 70, TOP = 12, BOTTOM = 26;
  const r = data.replies;
  const end = minutes(data.now);
  const first = data.points.length ? minutes(data.points[0].at) : end - 60;
  const start = Math.max(0, Math.min(first - 3, end - 30));
  const maxMs = Math.max(1400, Math.ceil(((r.p95 || 0) * 1.35) / 200) * 200);
  const x = (m) => LEFT + ((m - start) / Math.max(1, end + 1 - start)) * (W - LEFT - RIGHT);
  const y = (ms) => TOP + (1 - Math.min(ms, maxMs) / maxMs) * (H - TOP - BOTTOM);
  const nodes = [];
  const gridStep = [400, 1000, 2000, 5000].find((step) => maxMs / step <= 5) || 10000;
  for (let ms = gridStep; ms < maxMs; ms += gridStep) {
    nodes.push(svg("line", { class: ms === r.target_ms ? "target" : "grid", x1: LEFT, x2: W - RIGHT, y1: y(ms), y2: y(ms) }));
    nodes.push(svg("text", { class: "ya", x: LEFT - 8, y: y(ms) + 4, "text-anchor": "end" }, thousands(ms)));
  }
  if (r.target_ms % gridStep) nodes.push(svg("line", { class: "target", x1: LEFT, x2: W - RIGHT, y1: y(r.target_ms), y2: y(r.target_ms) }));
  const crowded = [r.p50, r.p95].some((ms) => ms !== null && Math.abs(y(ms) - y(r.target_ms)) < 13);
  if (!crowded) nodes.push(svg("text", { class: "ya", x: W - RIGHT + 8, y: y(r.target_ms) + 4 }, "target"));
  const span = end - start;
  const step = span > 240 ? 60 : span > 90 ? 30 : 15;
  for (let m = Math.ceil(start / step) * step; m <= end; m += step) {
    const label = `${Math.floor(m / 60)}:${String(Math.round(m % 60)).padStart(2, "0")}`;
    nodes.push(svg("text", { x: x(m), y: H - 6, "text-anchor": "middle" }, label));
  }
  for (const point of data.points) {
    const cls = point.ms > r.target_ms ? "slow" : "";
    nodes.push(svg("circle", { cx: x(minutes(point.at)).toFixed(1), cy: y(point.ms).toFixed(1), r: 2.6, class: cls },
      svg("title", {}, `${clock(point.at)}: ${point.ms} ms`)));
  }
  if (r.p50 !== null) {
    nodes.push(svg("line", { class: "p50", x1: LEFT, x2: W - RIGHT, y1: y(r.p50), y2: y(r.p50) }));
    nodes.push(svg("line", { class: "p95", x1: LEFT, x2: W - RIGHT, y1: y(r.p95), y2: y(r.p95) }));
    const gap = Math.abs(y(r.p50) - y(r.p95)) < 14;
    nodes.push(svg("text", { class: "lbl", x: W - RIGHT + 8, y: y(r.p50) + (gap ? 10 : 4) }, `${thousands(r.p50)} ms`));
    nodes.push(svg("text", { class: "lbl", x: W - RIGHT + 8, y: y(r.p95) - (gap ? 2 : -4) }, `${thousands(r.p95)} ms`));
  }
  nodes.push(svg("line", { class: "nowline", x1: x(end), x2: x(end), y1: TOP, y2: H - BOTTOM }));
  nodes.push(svg("text", { class: "now", x: x(end) - 6, y: TOP + 10, "text-anchor": "end" }, `now ${clock(data.now)}`));
  const plot = svg("svg", { class: "plot", viewBox: `0 0 ${W} ${H}`, role: "img",
    "aria-label": `${r.count} replies today; median ${r.p50 ?? "none"} ms, 95th percentile ${r.p95 ?? "none"} ms` }, nodes);
  $("#plot").replaceChildren(plot);
  $("#chart-note").textContent = r.demo ? "generated timings, demo" : `${r.count} measured`;
  $("#key").replaceChildren(
    h("span", {}, h("span", { class: "d k-llm" }), `One reply, under ${r.target_ms} ms`),
    h("span", {}, h("span", { class: "d k-slow" }), `Over the ${r.target_ms} ms target`),
    h("span", {}, h("span", { class: "ln" }), `Median ${r.p50 === null ? "–" : `${thousands(r.p50)} ms`}`),
    h("span", {}, h("span", { class: "ln dot" }), `95th percentile ${r.p95 === null ? "–" : `${thousands(r.p95)} ms`}`),
  );
}

function stageLine(call) {
  const cart = call.cart;
  switch (call.stage) {
    case "greeting": return h("div", { class: "stage-name" }, h("b", {}, "Greeting"), "recording notice played");
    case "taking": return h("div", { class: "stage-name" }, h("b", {}, "Taking the order"), `${cart.items} ${cart.items === 1 ? "item" : "items"} so far`);
    case "read_back": return h("div", { class: "stage-name" }, h("b", {}, "Read back"), "waiting for a yes");
    case "confirmed": return h("div", { class: "stage-name" }, h("b", {}, "Confirmed"), `order ${call.order}, sent to the kitchen`);
    case "staff": return h("div", { class: "stage-name warn" }, h("b", {}, "Asked for a person"), (call.staff_reason || "").toLowerCase());
    default: return h("div", { class: "stage-name" }, h("b", {}, "Ending"));
  }
}

function stages(call) {
  const index = call.stage === "staff" ? 1 : STAGES.indexOf(call.stage);
  return h("div", { class: "stages", "aria-hidden": "true" }, [0, 1, 2, 3, 4].map((i) => {
    if (i < index) return h("i", { class: "done" });
    if (i === index) return h("i", { class: call.stage === "read_back" || call.stage === "staff" ? "now" : "now ink" });
    return h("i");
  }));
}

function avatar(call) {
  return call.caller_name
    ? h("span", { class: `av ${colour(call.caller_name)}` }, initials(call.caller_name))
    : h("span", { class: "av cx" }, icon("phone", "s"));
}

function ticket(call) {
  const lines = call.cart.lines.length
    ? call.cart.lines.map((line) => h("div", { class: "t-line" },
      h("span", { class: "q num" }, line.quantity),
      h("b", {}, line.size_name && line.size_name !== "regular" && line.size_name !== "normal" ? `${line.name}, ${line.size_name}` : line.name),
      h("span", { class: "p num" }, money(line.total)),
      line.modifiers.length ? h("small", {}, line.modifiers.join(", ")) : null))
    : [h("div", { class: "t-line none" }, call.stage === "staff" ? "Cart empty: this needs a member of the team." : "Nothing in the cart yet.")];
  const last = call.last;
  const ticks = (call.replies || []).slice(-14).map((ms) => {
    const tick = h("i", { class: ms > target ? "w" : "" });
    tick.style.height = `${Math.max(3, Math.min(16, ms / 70))}px`;
    return tick;
  });
  const timer = h("time", { class: "num", "data-elapsed": call.elapsed_ms }, elapsed(call.elapsed_ms));
  return h("article", { class: `ticket${call.stage === "staff" ? " attn" : ""}` },
    h("div", { class: "t-head" }, avatar(call),
      h("div", {}, h("b", { class: "num" }, call.caller_name || (call.channel === "browser" ? "Browser test call" : phone(call.phone))),
        h("small", { class: "num" }, `${call.caller_name ? `${phone(call.phone)}, ` : ""}${call.languages.length ? languageList(call.languages.join(",")) : "just answered"}`)),
      timer),
    stages(call), stageLine(call),
    h("div", { class: "t-lines" }, lines),
    h("div", { class: "said" }, last
      ? [h("small", {}, `${last.role === "caller" ? "Caller" : "Agent"}, ${elapsed(last.at_ms)}`), last.text]
      : [h("small", {}, "Ringing"), "Connecting the call"]),
    h("div", { class: "t-foot" }, h("span", { class: "total num" }, money(call.cart.subtotal)),
      h("span", { class: "ticks", role: "img", "aria-label": `${(call.replies || []).length} replies` }, ticks),
      h("a", { class: `btn sm${call.stage === "staff" ? " primary" : ""}`, href: `/calls/${call.id}` },
        call.stage === "staff" ? icon("hand", "s") : null, "Open call")));
}

function tickets(data) {
  const calls = [...data.live].sort((a, b) => b.elapsed_ms - a.elapsed_ms);
  $("#live-count").replaceChildren(...(calls.length ? [h("span", { class: "pulse" }), `${calls.length} live`] : []));
  $("#tickets").replaceChildren(...(calls.length ? calls.map(ticket) : [h("p", { class: "empty" }, "No calls on the line right now.")]));
}

const STATE_LABEL = { callback: "Needs callback", preparing: "Preparing", ready: "Ready", picked_up: "Picked up" };

function queue(data) {
  const pending = data.live.filter((call) => call.stage === "read_back").map((call) =>
    h("div", { class: "q-row" }, h("span", { class: "no" }, "Next"), h("b", {}, call.caller_name || phone(call.phone)),
      h("small", {}, `${call.cart.items} items, after their yes`),
      h("span", { class: "st" }, h("b", { class: "num" }, money(call.cart.subtotal)),
        h("span", { class: "state wait" }, h("span", { class: "dot" }), "Waiting for yes"))));
  const orders = data.queue.slice(0, 6 - Math.min(pending.length, 2)).map((order) =>
    h("div", { class: "q-row" }, h("span", { class: "no num" }, order.number), h("b", {}, order.customer_name),
      h("small", {}, `${order.items} items, ${money(order.subtotal)}${order.language !== "de" ? `, in ${LANGUAGES[order.language] || order.language}` : ""}`),
      h("span", { class: "st" }, h("b", { class: "num" }, clock(order.pickup_at)),
        h("span", { class: `state ${order.state}` }, h("span", { class: "dot" }), STATE_LABEL[order.state]))));
  const rows = [...pending, ...orders];
  $("#queue").replaceChildren(...(rows.length ? rows : [h("p", { class: "empty" }, "No orders yet today.")]));
}

function render(data) {
  fetchedAt = performance.now();
  target = data.replies.target_ms;
  $("#title").textContent = title(data.now);
  counts(data);
  facts(data);
  chart(data);
  tickets(data);
  queue(data);
  $("#board").setAttribute("aria-busy", "false");
}

async function refresh() {
  try {
    render(await api("/api/board"));
  } catch (error) {
    console.warn("board refresh failed", error);
  }
}

function tick() {
  const delta = performance.now() - fetchedAt;
  for (const timer of document.querySelectorAll("time[data-elapsed]")) {
    timer.textContent = elapsed(Number(timer.dataset.elapsed) + delta);
  }
}

const data = await shell();
if (data) render(data);
const update = throttle(refresh, 1000);
live(() => update());
setInterval(tick, 1000);
setInterval(refresh, 20000);
