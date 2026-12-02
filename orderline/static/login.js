// The sign-in form: posts the credentials, then goes on to the page the visitor asked for.
import { $ } from "./dom.js";
import { hydrateIcons } from "./icons.js";
import { initI18n, t } from "./i18n.js";

await initI18n();
hydrateIcons();

// Only a path on this site: "/orders", never "//elsewhere" or a full URL.
function destination() {
  const next = new URLSearchParams(location.search).get("next") || "/";
  return next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\") ? next : "/";
}

$("#login").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  const error = $("#error");
  error.hidden = true;
  const response = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: form.get("username"), password: form.get("password") }),
  });
  if (response.ok) {
    location.replace(destination());
    return;
  }
  error.textContent = t(response.status === 401 ? "login.wrong" : response.status === 429 ? "login.throttled" : "login.failed");
  error.hidden = false;
});
