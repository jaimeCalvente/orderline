// One call: per-reply timing, the conversation with every tool call, and the cart those tools built.
import { $, api, colour, elapsed, h, initials, languageList, live, money, phone, throttle } from "./dom.js";
import { icon } from "./icons.js";
import { shell } from "./shell.js";

const callId = decodeURIComponent(location.pathname.split("/").pop());
const SEGMENTS = [["transcribe_ms", "k-stt", "Transcribe"], ["model_ms", "k-llm", "Model"], ["tool_ms", "k-tool", "Cart tool"], ["audio_ms", "k-tts", "First audio"]];
const STEPS = [["taking", "Taking"], ["changes", "Changes"], ["read_back", "Read back"], ["confirmed", "Confirmed"], ["kitchen", "Kitchen"]];

function median(values) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

function header(data) {
  const call = data.call;
  const isLive = Boolean(data.live);
  const name = call.caller_name || (call.channel === "browser" ? "Browser test call" : phone(call.phone));
  const avatar = call.caller_name ? h("span", { class: `av lg ${colour(call.caller_name)}` }, initials(call.caller_name))
    : h("span", { class: "av lg cx" }, icon("phone", "s"));
  const status = isLive ? h("span", { class: "tag-live" }, h("span", { class: "pulse" }), h("span", { class: "num", "data-live": "" }, `Live ${elapsed(data.live.elapsed_ms)}`))
    : null;
  $("#head").replaceChildren(avatar,
    h("div", {}, h("h1", {}, name, status),
      h("p", {}, h("span", { class: "num" }, icon("phone", "s"), call.channel === "browser" ? "Browser test call" : phone(call.phone)),
        h("span", {}, icon("globe", "s"), languageList(call.languages)),
        h("span", {}, icon("rec", "s"), call.demo ? "Scripted demo call, no audio" : call.recording ? "Recorded, notice played at the start" : "Recording notice played at the start"))),
    h("div", { class: "acts" }, call.recording && !isLive
      ? h("audio", { controls: true, preload: "none", src: `/api/calls/${encodeURIComponent(call.id)}/recording`, "aria-label": "Call recording" })
      : null, h("a", { class: "btn", href: "/" }, icon("back", "s"), "Service board")));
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
  $("#strip").replaceChildren(
    h("div", { class: "head" }, h("small", {}, "Median reply time, this call"),
      h("div", { class: "big num" }, p50 === null ? "–" : Math.round(p50), h("em", {}, "ms")),
      h("p", {}, `From the caller going quiet to the agent's first sound. Target ${target} ms.`)),
    h("div", {}, h("div", { class: "bars", role: "img", "aria-label": `${replies.length} replies: ${replies.map((r) => Math.round(r.total_ms)).join(", ")} ms` }, targetLine, bars),
      h("div", { class: "bar-lbl num" }, replies.map((r) => h("span", {}, h("b", {}, Math.round(r.total_ms)), elapsed(r.at_ms))))),
    h("div", { class: "legend" }, SEGMENTS.map(([, cls, label]) => h("span", {}, h("i", { class: cls }), label))));
}

function toolLine(tool) {
  if (!tool.ok) return h("div", { class: "op refused" }, icon("alert"), `Refused: ${tool.result}`, h("code", {}, tool.name));
  const text = {
    read_back: "Read-back written from the cart",
    confirm_order: `Order sent to the kitchen for ${tool.arguments.customer_name}`,
    menu_info: `Looked up: ${tool.arguments.question}`,
    set_language: `Switched to ${tool.arguments.language === "es" ? "Spanish" : "English"}`,
    transfer_to_staff: `Asked for a member of the team: ${tool.arguments.reason}`,
  }[tool.name] || tool.result;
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
  const parts = SEGMENTS.filter(([key]) => reply[key] != null).map(([key, , label]) => `${label.toLowerCase()} ${Math.round(reply[key])}`).join(", ");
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
      out.push(h("div", { class: "switch" }, `${turn.text} at ${elapsed(turn.at_ms)}`));
      continue;
    }
    const isAgent = turn.role === "agent";
    const mine = isAgent ? tools.filter((t) => t.at_ms >= previous && t.at_ms <= turn.at_ms && !used.has(t.id)) : [];
    mine.forEach((t) => used.add(t.id));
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
        `Caller cut in${cut ? ` at ${elapsed(cut.at_ms)}. Agent went quiet in ${Math.round(cut.silence_ms)} ms.` : "."}`));
    }
    out.push(block);
    previous = turn.at_ms;
  }
  const trailing = tools.filter((t) => !used.has(t.id));
  if (trailing.length) out.push(h("div", { class: "turn agent" }, h("time"), h("span"), h("div", { class: "ops" }, trailing.map(toolLine))));
  $("#convo").replaceChildren(...(out.length ? out : [h("p", { class: "empty" }, "Nothing said yet.")]));
}

function cart(data) {
  const snapshot = data.live ? data.live.cart : data.call.cart;
  const lines = snapshot.lines || [];
  const stage = data.live ? data.live.stage : data.call.stage;
  const changes = data.timeline.tool_calls.some((t) => t.ok && ["remove_item", "set_quantity", "set_size", "set_modifier"].includes(t.name));
  const reached = { taking: lines.length > 0, changes, read_back: ["read_back", "confirmed"].includes(stage), confirmed: stage === "confirmed", kitchen: Boolean(data.order) };
  const steps = h("div", { class: "steps", "aria-label": "Order progress" }, STEPS.map(([key, label]) =>
    h("span", { class: reached[key] ? "done" : (key === "read_back" && stage === "read_back") ? "now" : "" }, label)));
  if (stage === "read_back") steps.children[2].className = "now";
  let note;
  if (data.order) {
    note = h("div", { class: "note ok" }, h("b", {}, icon("check", "s"), `Order ${data.order.number}, pickup at ${data.order.pickup_at.slice(11, 16)}`),
      h("span", {}, `Sent once, for exactly the cart that was read back.`), h("small", {}, data.order.read_back));
  } else if (stage === "read_back") {
    note = h("div", { class: "note" }, h("b", {}, icon("alert", "s"), "Read back, waiting for a yes"),
      h("small", {}, "Sent to the kitchen once, after the caller confirms."));
  } else if (stage === "staff") {
    note = h("div", { class: "note" }, h("b", {}, icon("hand", "s"), "Caller asked for a person"), h("small", {}, data.call.staff_reason || ""));
  } else if (data.call.outcome === "abandoned") {
    note = h("div", { class: "note" }, h("b", {}, icon("info", "s"), "Ended without an order"), h("small", {}, "Nothing was sent to the kitchen."));
  }
  $("#cart").replaceChildren(
    h("div", { class: "cart-head" }, h("h2", {}, icon("cart"), "Cart", h("span", { class: "num" }, `${snapshot.items || 0} items, ${money(snapshot.subtotal)}`)),
      h("p", {}, "Changed only by the order tools. The model can't edit it directly.")),
    steps,
    h("div", { class: "lines" }, lines.length ? lines.map((line) => h("div", { class: "line" },
      h("span", { class: "qty num" }, line.quantity),
      h("b", {}, line.size_name && !["regular", "normal"].includes(line.size_name) ? `${line.name}, ${line.size_name}` : line.name),
      h("span", { class: "price num" }, money(line.total)),
      h("small", {}, line.modifiers.map((m) => h("span", { class: "mod" }, m)), line.quantity > 1 ? h("span", {}, `${money(line.unit_price)} each`) : null)))
      : h("p", { class: "empty" }, "The cart is empty.")),
    h("div", { class: "totals" }, h("div", {}, h("span", {}, "Subtotal"), h("span", { class: "num" }, money(snapshot.subtotal))),
      h("div", {}, h("span", {}, "VAT"), h("span", {}, "included")),
      h("div", { class: "sum" }, h("span", {}, "Caller hears"), h("b", { class: "num" }, money(snapshot.subtotal)))),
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
  $("#head").replaceChildren(h("h1", {}, "Call not found"));
}
const update = throttle(refresh, 800);
live((kind, message) => { if (message.call && message.call.id === callId) update(); });
