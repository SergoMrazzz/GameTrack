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

// The form's hidden next value is checked again on the server.
const library = document.querySelector("[data-library-user]");
const bulkMove = document.querySelector("#bulk-move");
const entryProgress = document.querySelector("#entry-progress");

if (library) {
  const filtersKey = new URLSearchParams(location.search);
  filtersKey.sort();
  const key = `gametrack:library:${library.dataset.libraryUser}:${location.pathname}?${filtersKey}`;
  const remember = () => {
    const visible = Array.from(document.querySelectorAll("[data-library-entry]"))
      .find((card) => {
        const rect = card.getBoundingClientRect();
        return rect.bottom > 0 && rect.top < window.innerHeight;
      });
    const position = {
      y: window.scrollY,
      id: visible?.dataset.libraryEntry,
      top: visible?.getBoundingClientRect().top,
    };
    try { sessionStorage.setItem(key, JSON.stringify(position)); } catch {}
  };

  document.addEventListener("click", (event) => {
    if (!event.defaultPrevented && event.target.closest("[data-library-link]")
        && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) remember();
  });
  bulkMove?.addEventListener("submit", remember);
  window.addEventListener("pageshow", () => {
    let saved;
    try {
      saved = JSON.parse(sessionStorage.getItem(key));
      sessionStorage.removeItem(key);
    } catch { return; }
    if (!Number.isFinite(saved?.y)) return;
    window.requestAnimationFrame(() => window.requestAnimationFrame(() => {
      const anchor = Array.from(document.querySelectorAll("[data-library-entry]"))
        .find((card) => card.dataset.libraryEntry === saved.id);
      const top = anchor && Number.isFinite(saved.top)
        ? window.scrollY + anchor.getBoundingClientRect().top - saved.top
        : saved.y;
      window.scrollTo({top, behavior: "instant"});
    }));
  });
}

if (bulkMove) {
  const tools = document.querySelector("[data-bulk-tools]");
  const toggle = tools.querySelector("[data-bulk-toggle]");
  const all = tools.querySelector("[data-bulk-all]");
  const choices = Array.from(document.querySelectorAll(".bulk-choice"));
  const boxes = choices.map((label) => label.querySelector("input"));
  let selecting = false;

  function updateBulk() {
    const count = boxes.filter((box) => box.checked).length;
    all.setAttribute("aria-pressed", String(count === boxes.length));
    bulkMove.hidden = !selecting || count === 0;
    bulkMove.querySelector("[data-bulk-count]").textContent = `Wybrano: ${count}`;
    bulkMove.querySelector("[data-bulk-submit]").disabled =
      count === 0 || (!bulkMove.elements.status.value && !bulkMove.elements.folder.value);
  }

  function setSelecting(active) {
    selecting = active;
    toggle.setAttribute("aria-pressed", String(active));
    toggle.textContent = active ? "Zakończ wybieranie" : "Wybierz gry";
    all.hidden = !active;
    for (const label of choices) label.hidden = !active;
    if (!active) {
      for (const box of boxes) box.checked = false;
      bulkMove.reset();
    }
    updateBulk();
  }

  tools.hidden = false;
  setSelecting(false);
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) setSelecting(false);
  });
  toggle.addEventListener("click", () => setSelecting(!selecting));
  all.addEventListener("click", () => {
    const checked = boxes.some((box) => !box.checked);
    for (const box of boxes) box.checked = checked;
    updateBulk();
  });
  for (const box of boxes) box.addEventListener("change", updateBulk);
  bulkMove.addEventListener("change", updateBulk);
  bulkMove.querySelector("[data-bulk-cancel]").addEventListener("click", () => {
    setSelecting(false);
    toggle.focus({preventScroll: true});
  });
}

if (entryProgress) {
  const started = entryProgress.elements.started;
  const unknown = entryProgress.elements.started_date_unknown;
  const syncDate = () => {
    started.disabled = unknown.checked;
    if (unknown.checked) started.value = "";
  };
  unknown.addEventListener("change", syncDate);
  window.addEventListener("pageshow", syncDate);
  syncDate();
}

document.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-confirm]");
  if (button && !window.confirm(button.dataset.confirm)) event.preventDefault();
});

// Library controls share the GET form so sorting retains its filters.
if (library) {
  const filtersToggle = document.querySelector("[data-library-filters]");
  const filterPanel = document.querySelector("#library-filters");
  const sort = document.querySelector("[data-library-sort]");
  const layout = document.querySelector("[data-library-layout]");
  const grid = document.querySelector("#library-games");

  filterPanel.hidden = true;
  filtersToggle.hidden = false;
  filtersToggle.addEventListener("click", () => {
    filterPanel.hidden = !filterPanel.hidden;
    filtersToggle.setAttribute("aria-expanded", String(!filterPanel.hidden));
  });
  sort.addEventListener("change", () => sort.form.requestSubmit());

  const layoutKey = "gametrack:library-layout:" + library.dataset.libraryUser;
  function restoreLayout() {
    let mode;
    try { mode = localStorage.getItem(layoutKey); } catch {}
    if (["four", "six", "list"].includes(mode)) layout.value = mode;
    grid.dataset.layout = layout.value;
  }
  restoreLayout();
  layout.hidden = false;
  window.addEventListener("pageshow", restoreLayout);
  layout.addEventListener("change", () => {
    grid.dataset.layout = layout.value;
    try { localStorage.setItem(layoutKey, layout.value); } catch {}
  });
}
