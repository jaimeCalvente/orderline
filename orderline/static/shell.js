// The parts every page shares: icons, the engine status in the top bar, and the one demo strip.
import { $, api, h, live, setCurrency } from "./dom.js";
import { hydrateIcons, icon } from "./icons.js";

// Audible alert for staff: a two-tone beep when a caller needs a person or an order waits for Accept / Reject, and
// again every 10 s while one still waits. Browsers only allow sound after a click, so it starts with the button.
const ALERT_EVERY_MS = 10000;
let audio = null;
let soundOn = false;
try { soundOn = localStorage.getItem("orderline-alerts") === "on"; } catch { /* private window */ }

function beep() {
  if (!soundOn || !audio) return;
  const start = audio.currentTime;
  [[880, 0], [660, 0.22]].forEach(([frequency, offset]) => {
    const tone = audio.createOscillator();
    const gain = audio.createGain();
    tone.frequency.value = frequency;
    gain.gain.setValueAtTime(0.0001, start + offset);
    gain.gain.exponentialRampToValueAtTime(0.25, start + offset + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + offset + 0.2);
    tone.connect(gain).connect(audio.destination);
    tone.start(start + offset);
    tone.stop(start + offset + 0.22);
  });
}

async function waitingForStaff() {
  try {
    const orders = await api("/api/orders");
    return orders.filter((order) => order.state === "callback").length;
  } catch {
    return 0;
  }
}

function alerts(right) {
  const toggle = h("button", { class: "link", type: "button", "aria-pressed": String(soundOn),
    onclick: () => {
      soundOn = !soundOn;
      if (soundOn) { audio = audio || new AudioContext(); audio.resume(); beep(); }
      try { localStorage.setItem("orderline-alerts", soundOn ? "on" : "off"); } catch { /* ignore */ }
      toggle.textContent = soundOn ? "Alerts on" : "Alerts off";
      toggle.setAttribute("aria-pressed", String(soundOn));
    } }, soundOn ? "Alerts on" : "Alerts off");
  right.append(toggle);
  live((kind, data) => {
    if (kind === "staff" || (kind === "order" && data.order && data.order.state === "callback" && !data.decided_by)) beep();
  });
  setInterval(async () => { if (soundOn && await waitingForStaff()) beep(); }, ALERT_EVERY_MS);
}

export async function shell() {
  hydrateIcons();
  let info = null;
  try {
    info = await api("/api/board");
  } catch {
    return null;
  }
  setCurrency(info.restaurant.currency);
  const right = $(".top .right");
  if (right) {
    const engine = info.engine;
    right.replaceChildren(
      h("span", {}, icon(engine.kind === "local" ? "cpu" : "cloud"), `${engine.label}`),
      engine.local_audio
        ? h("span", { class: "ok" }, icon("lock"), h("span", {}, "Audio stays on this machine"))
        : h("span", { class: "paid" }, icon("alert"), h("span", {}, "Audio goes to OpenAI")),
    );
  }
  if (right) {
    try {
      const me = await api("/api/me");
      if (!me.open) {
        right.append(h("span", {}, me.user),
          h("button", { class: "link", type: "button", onclick: async () => { await api("/api/logout", { method: "POST" }); location.assign("/login"); } }, "Sign out"));
      }
    } catch { /* the page still works without the account name */ }
  }
  if (right) alerts(right);
  if (info.demo) {
    document.body.prepend(h("p", { class: "demo" },
      `Demo: ${info.restaurant.name} and its callers are fictional; calls are replayed from scripts with generated reply times.`));
  }
  return info;
}
