// Delete everything stored for one phone number (a data-subject request). Admins only; it shows what would go first.
import { $, api, h } from "./dom.js";
import { t } from "./i18n.js";
import { shell } from "./shell.js";

await shell();
const me = await api("/api/me");
const result = $("#result");
const show = (text) => result.replaceChildren(text);

if (!me.admin) {
  $("#form").hidden = true;
  show(t("privacy.admin_only"));
} else {
  const summary = (report) => Object.entries(report)
    .filter(([name, count]) => Number.isInteger(count) && name !== "phone_digits")
    .map(([name, count]) => `${t(`privacy.count.${name}`)}: ${count}`).join(", ");

  async function run(confirm) {
    try {
      const report = await api("/api/privacy/delete-phone", { method: "POST", body: { phone: new FormData($("#form")).get("phone"), confirm } });
      const found = summary(report);
      show(report.deleted ? t("privacy.removed", { summary: found }) : t("privacy.would", { summary: found }));
      if (report.deleted) { $("#confirm").checked = false; $("#delete").disabled = true; }
    } catch {
      show(t("privacy.error"));
    }
  }

  $("#form").addEventListener("submit", (event) => { event.preventDefault(); run(false); });
  $("#confirm").addEventListener("change", (event) => { $("#delete").disabled = !event.target.checked; });
  $("#delete").addEventListener("click", () => run(true));
}
