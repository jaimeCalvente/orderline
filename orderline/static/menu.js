// The menu the agent sells from, read from the same YAML file the cart validates against.
import { $, api, h, LANGUAGES, money, setCurrency } from "./dom.js";
import { shell } from "./shell.js";

const CATEGORY = { tacos: "Tacos", burritos: "Burritos", quesadillas: "Quesadillas", sides: "Sides", drinks: "Drinks" };

await shell();
const menu = await api("/api/menu");
setCurrency(menu.restaurant.currency);
const groups = Object.groupBy(menu.items, (item) => item.category);
$("#items").replaceChildren(...Object.entries(groups).map(([category, items]) => h("div", { class: "menu-cat" },
  h("h2", {}, CATEGORY[category] || category),
  items.map((item) => h("div", { class: "m-row" },
    h("span", {}, h("b", {}, item.names.en), h("span", { class: "es" }, [item.names.de, item.names.es].filter((n) => n !== item.names.en).join(" / "))),
    h("span", { class: "price num" }, item.price ? money(item.price)
      : Object.entries(item.sizes).map(([size, price]) => `${size} ${money(price)}`).join(", ")),
    item.modifiers.length ? h("small", {}, item.modifiers.map((m) => (Number(m.price) ? `${m.name} +${money(m.price)}` : m.name)).join(", ")) : null)))));
$("#facts").replaceChildren(...menu.restaurant.facts.map((fact) => h("li", {}, fact)),
  h("li", {}, `Pickup orders are ready in about ${menu.restaurant.pickup_minutes} minutes.`),
  h("li", {}, `The phone line takes ${menu.restaurant.languages.map((c) => LANGUAGES[c] || c).join(", ")}.`));
