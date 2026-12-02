// The menu the agent sells from, read from the same YAML file the cart validates against.
import { $, api, h, languageName, money, setCurrency } from "./dom.js";
import { currentLanguage, plural, t } from "./i18n.js";
import { shell } from "./shell.js";

await shell();
const menu = await api("/api/menu");
setCurrency(menu.restaurant.currency);
const language = currentLanguage();
const groups = Object.groupBy(menu.items, (item) => item.category);
const name = (item) => item.names[language] || item.names.en;
const categoryLabel = (category) => (t(`category.${category}`) === `category.${category}` ? category : t(`category.${category}`));
const others = (item) => menu.restaurant.languages.filter((code) => code !== language).map((code) => item.names[code]).filter((n) => n && n !== name(item));

$("#items").replaceChildren(...Object.entries(groups).map(([category, items]) => h("div", { class: "menu-cat" },
  h("h2", {}, categoryLabel(category)),
  items.map((item) => h("div", { class: "m-row" },
    h("span", {}, item.number !== null ? h("span", { class: "no num" }, item.number) : null, h("b", {}, name(item)),
      item.sold_out ? h("span", { class: "state wait" }, t("menu.sold_out")) : null, h("span", { class: "es" }, others(item).join(" / "))),
    h("span", { class: "price num" }, item.price ? money(item.price)
      : Object.entries(item.sizes).map(([size, price]) => `${t(`size.${size}`)} ${money(price)}`).join(", ")),
    item.modifiers.length ? h("small", {}, item.modifiers.map((m) => (Number(m.price) ? `${m.name} +${money(m.price)}` : m.name)).join(", ")) : null)))));
$("#facts").replaceChildren(...menu.restaurant.facts.map((fact) => h("li", {}, fact)),
  h("li", {}, plural("menu.pickup", menu.restaurant.pickup_minutes)),
  h("li", {}, t("menu.languages", { languages: menu.restaurant.languages.map(languageName).join(", ") })));
