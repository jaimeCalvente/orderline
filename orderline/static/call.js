// One call: per-reply timing, the conversation with every tool call, and the cart those tools built.
import { $, api, callerLabel, colour, elapsed, h, initials, languageList, languageName, lineName, live, money, throttle } from "./dom.js";
import { icon } from "./icons.js";
import { plural, t } from "./i18n.js";
import { shell } from "./shell.js";

const callId = decodeURIComponent(location.pathname.split("/").pop());
const SEGMENTS = [["transcribe_ms", "k-stt", "part.transcribe"], ["model_ms", "k-llm", "part.model"], ["tool_ms", "k-tool", "part.tool"], ["audio_ms", "k-tts", "part.audio"]];
const STEPS = ["taking", "changes", "read_back", "confirmed", "kitchen"];

function median(values) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

function header(data) {
  const call = data.call;
  const isLive = Boolean(data.live);
  const name = call.caller_name || callerLabel(call);
  const avatar = call.caller_name ? h("span", { class: `av lg ${colour(call.caller_name)}` }, initials(call.caller_name))
    : h("span", { class: "av lg cx" }, icon("phone", "s"));
  const status = isLive ? h("span", { class: "tag-live" }, h("span", { class: "pulse" }), h("span", { class: "num", "data-live": "" }, t("call.live", { time: elapsed(data.live.elapsed_ms) })))
    : null;
  const recording = call.demo ? t("call.demo") : call.recording ? t("call.recorded") : t("call.not_recorded");
  $("#head").replaceChildren(avatar,
    h("div", {}, h("h1", {}, name, status),
      h("p", {}, h("span", { class: "num" }, icon("phone", "s"), callerLabel(call)),
        h("span", {}, icon("globe", "s"), languageList(call.languages)),
        h("span", {}, icon("rec", "s"), recording))),
    h("div", { class: "acts" }, call.recording && !isLive
      ? h("audio", { controls: true, preload: "none", src: `/api/calls/${encodeURIComponent(call.id)}/recording`, "aria-label": t("call.recording_aria") })
      : null, h("a", { class: "btn", href: "/" }, icon("back", "s"), t("call.back"))));
  document.title = `${name} | Orderline`;
}

function strip(data) {
  const replies = data.timeline.replies;
  const target = data.target_ms;
  const p50 = median(replies.map((r) => r.total_ms));
  const scale = Math.max(1000, ...replies.map((r) => r.total_ms)) * 1.1;
  const height = (ms) => `${(ms / scale) * 84}px`;
  const bars = replies.map((reply) => {
    const bar = h("div", { class: "bar", title: `${Math.round(reply.total_ms)} ms` });
    bar.style.height = height(reply.total_ms);
    const known = SEGMENTS.filter(([key]) => reply[key] != null);
    if (!known.length) bar.append(h("i", { class: "k-llm" }));
    for (const [key, cls] of known) {
      const slow = key === "audio_ms" && reply.total_ms > target;
      const part = h("i", { class: slow ? "k-slow" : cls });
      part.style.flex = `0 0 ${(reply[key] / reply.total_ms) * 100}%`;
      bar.append(part);
    }
    return bar;
  });
  const targetLine = h("span", { class: "target" }, h("span", {}, `${target} ms`));
  targetLine.style.bottom = height(target);
  const list = replies.map((r) => Math.round(r.total_ms)).join(", ");
  $("#strip").replaceChildren(
    h("div", { class: "head" }, h("small", {}, t("strip.median")),
      h("div", { class: "big num" }, p50 === null ? "–" : Math.round(p50), h("em", {}, "ms")),
      h("p", {}, t("strip.explain", { target }))),
    h("div", {}, h("div", { class: "bars", role: "img", "aria-label": t("strip.aria", { n: replies.length, list }) }, targetLine, bars),
      h("div", { class: "bar-lbl num" }, replies.map((r) => h("span", {}, h("b", {}, Math.round(r.total_ms)), elapsed(r.at_ms))))),
    h("div", { class: "legend" }, SEGMENTS.map(([, cls, key]) => h("span", {}, h("i", { class: cls }), t(key)))));
}

function toolLine(tool) {
  if (!tool.ok) return h("div", { class: "op refused" }, icon("alert"), t("tool.refused", { result: tool.result }), h("code", {}, tool.name));
  const text = {
    read_back: () => t("tool.read_back"),
    confirm_order: () => t("tool.confirm_order", { name: tool.arguments.customer_name }),
    menu_info: () => t("tool.menu_info", { question: tool.arguments.question }),
    set_language: () => t("tool.set_language", { language: languageName(tool.arguments.language) }),
    transfer_to_staff: () => t("tool.transfer", { reason: tool.arguments.reason }),
  }[tool.name]?.() || tool.result;
  const glyph = tool.name === "add_item" ? "plus" : tool.name === "remove_item" ? "minus" : ["read_back", "confirm_order"].includes(tool.name) ? "check" : tool.name.startsWith("set_") ? "edit" : "info";
  return h("div", { class: "op" }, icon(glyph), text, h("code", {}, tool.name));
}

function timing(reply, target) {
  const bar = h("span", { class: "seg-bar" });
  for (const [key, cls] of SEGMENTS) {
    if (reply[key] == null) continue;
    const part = h("i", { class: key === "audio_ms" && reply.total_ms > target ? "k-slow" : cls });
    part.style.width = `${(reply[key] / 1400) * 100}%`;
    bar.append(part);
  }
  const parts = SEGMENTS.filter(([key]) => reply[key] != null).map(([key, , label]) => `${t(label).toLowerCase()} ${Math.round(reply[key])}`).join(", ");
  return h("div", { class: "timing" }, bar, h("b", { class: `num${reply.total_ms > target ? " slow" : ""}` }, `${Math.round(reply.total_ms)} ms`),
    h("span", { class: "parts num" }, parts));
}

function conversation(data) {
  const { turns, tool_calls: tools, replies, interruptions } = data.timeline;
  const out = [];
  let previous = -1;
  const used = new Set();
  const name = data.call.caller_name;
  for (const turn of turns) {
    if (turn.role === "system") {
      out.push(h("div", { class: "switch" }, t("turn.system", { text: turn.text, time: elapsed(turn.at_ms) })));
      continue;
    }
    const isAgent = turn.role === "agent";
    const mine = isAgent ? tools.filter((tool) => tool.at_ms >= previous && tool.at_ms <= turn.at_ms && !used.has(tool.id)) : [];
    mine.forEach((tool) => used.add(tool.id));
    const reply = isAgent ? replies.find((r) => r.at_ms > previous && r.at_ms <= turn.at_ms) : null;
    const who = isAgent ? h("span", { class: "av sm agent" }, icon("phone", "s"))
      : name ? h("span", { class: `av sm ${colour(name)}` }, initials(name)) : h("span", { class: "av sm cx" }, icon("user", "s"));
    const say = h("div", { class: "say" }, isAgent && turn.language ? h("span", { class: "lang" }, turn.language.toUpperCase()) : null, turn.text);
    const block = h("div", { class: `turn${isAgent ? " agent" : ""}` }, h("time", { class: "num" }, elapsed(turn.at_ms)), who, say);
    if (mine.length) block.append(h("div", { class: "ops" }, mine.map(toolLine)));
    if (reply) block.append(timing(reply, data.target_ms));
    if (turn.interrupted) {
      const cut = interruptions.find((i) => i.at_ms >= turn.at_ms);
      block.append(h("div", { class: "barge" }, icon("alert", "s"),
        cut ? t("call.barge", { time: elapsed(cut.at_ms), ms: Math.round(cut.silence_ms) }) : t("call.barge_plain")));
    }
    out.push(block);
    previous = turn.at_ms;
  }
  const trailing = tools.filter((tool) => !used.has(tool.id));
  if (trailing.length) out.push(h("div", { class: "turn agent" }, h("time"), h("span"), h("div", { class: "ops" }, trailing.map(toolLine))));
  $("#convo").replaceChildren(...(out.length ? out : [h("p", { class: "empty" }, t("convo.empty"))]));
}

function cart(data) {
  const snapshot = data.live ? data.live.cart : data.call.cart;
  const lines = snapshot.lines || [];
  const stage = data.live ? data.live.stage : data.call.stage;
  const changes = data.timeline.tool_calls.some((tool) => tool.ok && ["remove_item", "set_quantity", "set_size", "set_modifier"].includes(tool.name));
  const reached = { taking: lines.length > 0, changes, read_back: ["read_back", "confirmed"].includes(stage), confirmed: stage === "confirmed", kitchen: Boolean(data.order) };
  const steps = h("div", { class: "steps", "aria-label": t("cart.steps_aria") }, STEPS.map((key) =>
    h("span", { class: reached[key] ? "done" : (key === "read_back" && stage === "read_back") ? "now" : "" }, t(`step.${key}`))));
  if (stage === "read_back") steps.children[2].className = "now";
  let note;
  if (data.order && data.order.state === "callback") {
    note = h("div", { class: "note" }, h("b", {}, icon("hand", "s"), t("cart.held", { number: data.order.number })),
      h("small", {}, data.call.staff_reason || ""));
  } else if (data.order) {
    note = h("div", { class: "note ok" }, h("b", {}, icon("check", "s"), t("cart.note_order", { number: data.order.number, time: data.order.pickup_at.slice(11, 16) })),
      h("span", {}, t("cart.note_once")), h("small", {}, data.order.read_back));
  } else if (stage === "read_back") {
    note = h("div", { class: "note" }, h("b", {}, icon("alert", "s"), t("cart.read_back_wait")),
      h("small", {}, t("cart.read_back_note")));
  } else if (stage === "staff") {
    note = h("div", { class: "note" }, h("b", {}, icon("hand", "s"), t("cart.staff")), h("small", {}, data.call.staff_reason || ""));
  } else if (data.call.outcome === "abandoned") {
    note = h("div", { class: "note" }, h("b", {}, icon("info", "s"), t("cart.ended")), h("small", {}, t("cart.ended_note")));
  }
  $("#cart").replaceChildren(
    h("div", { class: "cart-head" }, h("h2", {}, icon("cart"), t("cart.title"), h("span", { class: "num" }, plural("cart.summary", snapshot.items || 0, { total: money(snapshot.subtotal) }))),
      h("p", {}, t("cart.explain"))),
    steps,
    h("div", { class: "lines" }, lines.length ? lines.map((line) => h("div", { class: "line" },
      h("span", { class: "qty num" }, line.quantity),
      h("b", {}, lineName(line)),
      h("span", { class: "price num" }, money(line.total)),
      h("small", {}, line.modifiers.map((m) => h("span", { class: "mod" }, m)), line.quantity > 1 ? h("span", {}, t("cart.each", { price: money(line.unit_price) })) : null)))
      : h("p", { class: "empty" }, t("cart.empty"))),
    h("div", { class: "totals" }, h("div", {}, h("span", {}, t("cart.subtotal")), h("span", { class: "num" }, money(snapshot.subtotal))),
      h("div", {}, h("span", {}, t("cart.vat")), h("span", {}, t("cart.included"))),
      h("div", { class: "sum" }, h("span", {}, t("cart.hears")), h("b", { class: "num" }, money(snapshot.subtotal)))),
    note);
}

async function refresh() {
  const data = await api(`/api/calls/${encodeURIComponent(callId)}`);
  header(data);
  strip(data);
  conversation(data);
  cart(data);
}

await shell();
try {
  await refresh();
} catch {
  $("#head").replaceChildren(h("h1", {}, t("call.notfound")));
}
const update = throttle(refresh, 800);
live((kind, message) => { if (message.call && message.call.id === callId) update(); });
