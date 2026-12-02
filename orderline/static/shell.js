// The parts every page shares: icons, the engine status in the top bar, and the one demo strip.
import { $, api, h, setCurrency } from "./dom.js";
import { hydrateIcons, icon } from "./icons.js";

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
  if (info.demo) {
    document.body.prepend(h("p", { class: "demo" },
      `Demo: ${info.restaurant.name} and its callers are fictional; calls are replayed from scripts with generated reply times.`));
  }
  return info;
}
