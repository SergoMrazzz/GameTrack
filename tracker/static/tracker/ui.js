function useCoverFallback(image) {
  image.hidden = true;
}

document.addEventListener("error", (event) => {
  if (event.target.matches?.("img[data-cover]")) useCoverFallback(event.target);
}, true);

for (const image of document.querySelectorAll("img[data-cover]")) {
  if (image.complete && image.naturalWidth === 0) useCoverFallback(image);
}

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!form.matches("#goals [data-goal-form]")) return;
  event.preventDefault();

  const panel = form.closest("#goals");
  if (panel.getAttribute("aria-busy") === "true") return;

  const error = panel.querySelector("[data-goal-error]");
  const submitter = event.submitter;
  const data = new FormData(form);
  if (submitter?.name) data.append(submitter.name, submitter.value);

  error.hidden = true;
  panel.setAttribute("aria-busy", "true");
  if (submitter) submitter.disabled = true;
  try {
    const response = await fetch(form.action, {
      method: "POST",
      headers: {"HX-Request": "true"},
      body: data,
      credentials: "same-origin",
    });
    if (response.redirected) {
      window.location.assign(response.url);
      return;
    }
    if (!response.ok) throw new Error("Request failed");
    const documentPart = new DOMParser().parseFromString(await response.text(), "text/html");
    const next = documentPart.querySelector("#goals");
    if (!next) throw new Error("Checklist is missing");
    panel.replaceWith(next);
    const matchingForm = Array.from(next.querySelectorAll("[data-goal-form]"))
      .find((candidate) => candidate.action === form.action);
    const focus = matchingForm?.querySelector("button[type=submit],button") ?? next.querySelector("h2");
    focus?.focus({preventScroll: true});
  } catch {
    error.textContent = "Nie udało się odświeżyć checklisty. Odśwież stronę przed ponowną próbą.";
    error.hidden = false;
  } finally {
    panel.removeAttribute("aria-busy");
    if (submitter) submitter.disabled = false;
  }
});

const steamSync = document.querySelector("[data-steam-sync]");

if (steamSync) {
  const notice = steamSync.querySelector("[data-sync-message]");
  let failures = 0;

  async function continueSync() {
    try {
      const response = await fetch(steamSync.action, {
        method: "POST",
        headers: {"Accept": "application/json"},
        body: new FormData(steamSync),
        credentials: "same-origin",
      });
      if (response.redirected) {
        notice.textContent = "Zaloguj się ponownie, aby wznowić synchronizację.";
        return;
      }
      if (!response.ok) throw new Error("Sync request failed");
      const status = await response.json();
      failures = 0;
      notice.textContent = status.message;
      if (status.active) {
        window.setTimeout(continueSync, Math.min(30000, status.wait * 1000));
      } else if (["done", "paused", "failed"].includes(status.phase) && document.querySelector("#profile-overview, #library-overview, #steam-overview")) {
        window.setTimeout(() => window.location.reload(), 800);
      }
    } catch {
      failures += 1;
      if (failures <= 3) {
        window.setTimeout(continueSync, 5000 * failures);
      } else {
        notice.textContent = "Odśwież stronę, aby wznowić synchronizację Steam.";
      }
    }
  }
  continueSync();
}
