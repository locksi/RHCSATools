(() => {
  "use strict";
  const root = document.documentElement;
  const store = {
    get(key) { try { return localStorage.getItem(key); } catch { return null; } },
    set(key, value) { try { localStorage.setItem(key, value); } catch { /* private mode */ } },
  };
  if (store.get("nav") === "collapsed") root.dataset.nav = "collapsed";

  function setDrawer(open) {
    if (open) root.dataset.drawer = "open"; else delete root.dataset.drawer;
    document.querySelector(".menu-button")?.setAttribute("aria-expanded", String(open));
    if (open) document.querySelector(".nav a")?.focus();
  }

  function toggleTheme() {
    const light = root.dataset.theme === "light"
      || (root.dataset.theme === "system" && matchMedia("(prefers-color-scheme: light)").matches);
    const next = light ? "dark" : "light";
    root.dataset.theme = next;
    document.cookie = `theme=${next}; Max-Age=31536000; Path=/; SameSite=Lax`;
    const form = document.querySelector("#theme-form");
    if (form) {
      const body = new FormData(form);
      body.set("theme", next);
      fetch(form.action, { method: "POST", body, headers: { "X-Requested-With": "fetch" } });
    }
    document.dispatchEvent(new CustomEvent("themechange"));
  }

  document.addEventListener("click", (event) => {
    const target = event.target.closest("[data-action]");
    if (!target) return;
    const action = target.dataset.action;
    if (action === "drawer") setDrawer(root.dataset.drawer !== "open");
    if (action === "close-drawer") setDrawer(false);
    if (action === "collapse") {
      const collapsed = root.dataset.nav !== "collapsed";
      if (collapsed) root.dataset.nav = "collapsed"; else delete root.dataset.nav;
      target.setAttribute("aria-pressed", String(collapsed));
      store.set("nav", collapsed ? "collapsed" : "open");
    }
    if (action === "theme") { event.preventDefault(); toggleTheme(); }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && root.dataset.drawer === "open") setDrawer(false);
  });

  // Loading state, double-submit protection and confirmation for destructive actions.
  document.addEventListener("submit", (event) => {
    const form = event.target;
    const question = event.submitter?.dataset.confirm || form.dataset.confirm;
    if (question && !window.confirm(question)) { event.preventDefault(); return; }
    if (form.dataset.busy) { event.preventDefault(); return; }
    form.dataset.busy = "true";
    const button = event.submitter;
    if (button) button.setAttribute("aria-busy", "true");
  });
  window.addEventListener("pageshow", () => {
    document.querySelectorAll("form[data-busy]").forEach((form) => delete form.dataset.busy);
    document.querySelectorAll("[aria-busy]").forEach((el) => el.removeAttribute("aria-busy"));
  });

  for (const type of ["htmx:responseError", "htmx:sendError"]) {
    document.addEventListener(type, () => {
      const stack = document.querySelector("#toasts");
      if (!stack) return;
      const toast = document.createElement("div");
      toast.className = "toast toast-error";
      toast.setAttribute("role", "alert");
      toast.textContent = "That request failed. Check the server and reload the page.";
      stack.replaceChildren(toast);
    });
  }
})();
