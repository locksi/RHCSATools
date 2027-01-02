(() => {
  "use strict";
  const ws = document.querySelector("#workspace");
  if (!ws) return;
  const $ = (selector, root = ws) => root.querySelector(selector);
  const $$ = (selector, root = ws) => [...root.querySelectorAll(selector)];
  const store = {
    get(key) { try { return localStorage.getItem(key); } catch { return null; } },
    set(key, value) { try { localStorage.setItem(key, value); } catch { /* private mode */ } },
  };
  const csrf = JSON.parse(document.body.getAttribute("hx-headers"))["X-CSRFToken"];
  const post = (url, body) => fetch(url, {
    method: "POST", headers: { "X-CSRFToken": csrf, "Content-Type": "application/json" },
    body: JSON.stringify(body || {}), credentials: "same-origin",
  });
  const attempt = Number(ws.dataset.attempt);
  const isOpen = ws.dataset.open === "1";

  /* ---------- study activity: that something happened and where, never what ---------- */
  let lastActivity = 0;
  let activityKind = "reading";
  let onBreak = false;
  const active = (kind) => { lastActivity = Date.now(); if (kind) activityKind = kind; };
  for (const type of ["keydown", "pointerdown", "wheel", "scroll", "input"]) {
    ws.addEventListener(type, (event) => {
      const pane = event.target.closest?.("[data-study]");
      active(pane ? pane.dataset.study : null);
    }, { capture: true, passive: true });
  }
  let seconds = Number(ws.dataset.seconds);
  function showTime() {
    const minutes = Math.floor(seconds / 60);
    $("#ws-timer").textContent = minutes >= 60 ? `${Math.floor(minutes / 60)} h ${minutes % 60} min` : `${minutes} min`;
  }
  async function report() {
    if (!isOpen || document.visibilityState !== "visible") return;
    const window_ = activityKind === "terminal" ? 90000 : 150000; // reading needs fewer keystrokes
    if (!onBreak && Date.now() - lastActivity > window_) return;
    const response = await post(ws.dataset.studyUrl, { attempt, kind: activityKind, break: onBreak }).catch(() => null);
    if (response?.ok) { seconds = (await response.json()).active_seconds; showTime(); }
  }
  setInterval(report, 30000);

  /* ---------- panels ---------- */
  const grid = $(".ws-grid");
  $$("[data-pane]").forEach((button) => button.addEventListener("click", () => {
    grid.dataset.show = button.dataset.pane;
    $$("[data-pane]").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
    if (button.dataset.pane === "center") fitSoon();
  }));
  function setCollapsed(side, collapsed) {
    ws.classList.toggle(`${side}-collapsed`, collapsed);
    $(`.ws-${side}`).classList.toggle("is-collapsed", collapsed);
    const button = $(`[data-collapse="${side}"]`);
    button.setAttribute("aria-expanded", String(!collapsed));
    button.setAttribute("aria-label", `${collapsed ? "Show" : "Hide"} the ${side === "left" ? "exercise" : "help"} panel`);
    store.set(`ws-${side}-collapsed`, collapsed ? "1" : "0");
    fitSoon();
  }
  for (const side of ["left", "right"]) {
    if (store.get(`ws-${side}-collapsed`) === "1") setCollapsed(side, true);
    $(`[data-collapse="${side}"]`).addEventListener("click", () => setCollapsed(side, !ws.classList.contains(`${side}-collapsed`)));
    const splitter = $(`[data-split="${side}"]`);
    const apply = (width) => {
      const value = Math.max(220, Math.min(520, width));
      ws.style.setProperty(`--${side}`, `${value}px`);
      splitter.setAttribute("aria-valuenow", String(Math.round(value)));
      store.set(`ws-${side}`, String(value));
      fitSoon();
    };
    if (store.get(`ws-${side}`)) apply(Number(store.get(`ws-${side}`)));
    splitter.addEventListener("pointerdown", (event) => {
      splitter.setPointerCapture(event.pointerId);
      const move = (e) => {
        const box = grid.getBoundingClientRect();
        apply(side === "left" ? e.clientX - box.left : box.right - e.clientX);
      };
      splitter.addEventListener("pointermove", move);
      splitter.addEventListener("pointerup", () => splitter.removeEventListener("pointermove", move), { once: true });
    });
    splitter.addEventListener("keydown", (event) => {
      const step = { ArrowLeft: -20, ArrowRight: 20 }[event.key];
      if (!step) return;
      event.preventDefault();
      apply($(`.ws-${side}`).getBoundingClientRect().width + (side === "left" ? step : -step));
    });
  }
  const focusButton = $("#ws-focus");
  focusButton.addEventListener("click", () => {
    const on = !document.documentElement.classList.contains("focus-mode");
    document.documentElement.classList.toggle("focus-mode", on);
    focusButton.setAttribute("aria-pressed", String(on));
    fitSoon();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && document.documentElement.classList.contains("focus-mode")
        && !event.target.closest?.(".term-screen")) focusButton.click();
  });

  /* ---------- results, picture and learning tabs ---------- */
  const rtabs = $$("[data-rtab]");
  function showTab(name) {
    rtabs.forEach((tab) => {
      const on = tab.dataset.rtab === name;
      tab.setAttribute("aria-selected", String(on));
      tab.tabIndex = on ? 0 : -1;
      $(`#rpanel-${tab.dataset.rtab}`).hidden = !on;
    });
    if (name === "visual") { const box = $("#visual"); if (box) window.htmx?.trigger(box, "rtab-visual"); }
  }
  rtabs.forEach((tab, index) => {
    tab.addEventListener("click", () => showTab(tab.dataset.rtab));
    tab.addEventListener("keydown", (event) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
      if (!step) return;
      const next = rtabs[(index + step + rtabs.length) % rtabs.length];
      showTab(next.dataset.rtab);
      next.focus();
    });
  });
  if (rtabs.length) showTab($(".ws-right > .ws-scroll").dataset.defaultTab);
  $("#ws-expand")?.addEventListener("click", (event) => {
    const on = !ws.classList.contains("expanded");
    ws.classList.toggle("expanded", on);
    event.currentTarget.setAttribute("aria-pressed", String(on));
    fitSoon();
  });

  /* A box in the storage map opens its description. */
  const openNode = (node) => {
    const info = $(`[data-info="${node.dataset.node}"]`);
    if (!info) return;
    $$(".vinfo").forEach((d) => { d.open = d === info; });
    info.scrollIntoView({ block: "nearest" });
  };
  ws.addEventListener("click", (event) => { const node = event.target.closest(".vnode"); if (node) openNode(node); });
  ws.addEventListener("keydown", (event) => {
    const node = event.target.closest?.(".vnode");
    if (node && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); openNode(node); }
  });

  if (location.hash === "#grading" && $("#grading")) {
    showTab("grading");
    // After a submission: bring the results into view without covering the terminal.
    if (ws.classList.contains("right-collapsed")) setCollapsed("right", false);
    $('[data-pane="right"]').click();
    $("#grading").scrollIntoView({ block: "start" });
  }

  /* ---------- the learner's own checklist ---------- */
  $$("[data-check]").forEach((box) => {
    const key = `check-${attempt}-${box.dataset.check}`;
    box.checked = store.get(key) === "1";
    box.addEventListener("change", () => store.set(key, box.checked ? "1" : "0"));
  });

  /* ---------- bottom actions ---------- */
  function reveal(pane, element) {
    if (ws.classList.contains(`${pane}-collapsed`)) setCollapsed(pane, false);
    $(`[data-pane="${pane}"]`).click();
    const panel = element.closest(".rpanel");
    if (panel) showTab(panel.id.replace("rpanel-", ""));
    element.closest("details")?.setAttribute("open", "");
    element.scrollIntoView({ block: "nearest" });
  }
  ws.addEventListener("click", (event) => {
    const action = event.target.closest("[data-do]")?.dataset.do;
    if (action === "hint") {
      reveal("left", $("#hints"));
      $("#hints button")?.focus();
    } else if (action === "concept") {
      reveal("right", $("#concept"));
      $("#concept-button")?.click();
    } else if (action === "extend") {
      onBreak = false;
      post(ws.dataset.extendUrl).then(() => { $("#ws-idle").hidden = true; active(); });
    } else if (action === "reconnect") {
      connect(currentPort, true);
    }
    const layer = event.target.closest(".layer");
    if (layer) {
      $$(".layer").forEach((b) => b.setAttribute("aria-pressed", String(b === layer)));
      $(".layer-explain").textContent = layer.dataset.explain;
    }
  });

  /* ---------- conceptual permission model ---------- */
  const model = $(".pmodel");
  if (model) {
    const text = (row, name) => $(`[data-f="${name}"]`, row).value.trim();
    const bits = (n) => ["r", "w", "x"].map((c, i) => (n & (4 >> i) ? c : "-")).join("");
    model.addEventListener("input", () => {
      const who = text(model, "who");
      const groups = text(model, "groups").split(/[\s,]+/).filter(Boolean);
      const lines = [];
      let blocked = "";
      let complete = true;
      const rows = $$(".pmodel-row", model);
      rows.forEach((row, index) => {
        const mode = text(row, "mode");
        const output = $('[data-f="symbolic"]', row);
        if (!/^[0-7]{3,4}$/.test(mode)) { output.textContent = ""; complete = false; return; }
        const value = parseInt(mode, 8);
        const special = [value & 0o4000 ? "setuid" : "", value & 0o2000 ? "setgid" : "", value & 0o1000 ? "sticky" : ""].filter(Boolean);
        output.textContent = `owner ${bits(value >> 6)}  group ${bits((value >> 3) & 7)}  other ${bits(value & 7)}${special.length ? `  + ${special.join(", ")}` : ""}`;
        const cls = text(row, "owner") === who ? "owner" : groups.includes(text(row, "group")) ? "group" : "other";
        const granted = cls === "owner" ? value >> 6 : cls === "group" ? value >> 3 : value;
        const last = index === rows.length - 1;
        lines.push(`${row.dataset.path}: ${who} is checked as ${cls} → ${bits(granted & 7)}`);
        if (!last && !(granted & 1) && !blocked) blocked = `No search (x) permission on ${row.dataset.path}: nothing below it is reachable.`;
        if (last) lines.push(blocked || (row.dataset.kind === "dir"
          ? `Result: list ${granted & 4 ? "yes" : "no"}, create/delete ${(granted & 3) === 3 ? "yes" : "no"}, enter ${granted & 1 ? "yes" : "no"}`
          : `Result: read ${granted & 4 ? "yes" : "no"}, write ${granted & 2 ? "yes" : "no"}, execute ${granted & 1 ? "yes" : "no"}`));
      });
      $('[data-f="result"]', model).textContent = complete ? lines.join("\n") : "Fill in the modes to see effective access.";
    });
  }

  /* ---------- terminal ---------- */
  const terminals = {};
  let currentPort = "serial";
  const available = ws.dataset.terminal === "1" && window.Terminal;
  const connectionBadge = $("#ws-connection");
  const overlay = $("#term-overlay");

  if (available) {
    // xterm builds <style> elements. They carry this page's nonce so the policy can stay strict.
    const create = document.createElement.bind(document);
    document.createElement = (name, options) => {
      const element = create(name, options);
      if (String(name).toLowerCase() === "style") element.nonce = ws.dataset.nonce;
      return element;
    };
  }

  const SCHEMES = {
    dark: { background: "#0a0e18", foreground: "#e6eaf3", cursor: "#e6eaf3", selectionBackground: "#3b4a6b" },
    light: { background: "#ffffff", foreground: "#1b2236", cursor: "#1b2236", selectionBackground: "#c7d6f5",
      black: "#1b2236", red: "#a81e2b", green: "#14683a", yellow: "#7a4f00", blue: "#1f55b5", magenta: "#7b2a8c",
      cyan: "#0c6470", white: "#5b657d", brightBlack: "#4c5873", brightRed: "#b3222f", brightGreen: "#17723f",
      brightYellow: "#835600", brightBlue: "#2563c9", brightMagenta: "#8c35a0", brightCyan: "#0e7280", brightWhite: "#1b2236" },
    contrast: { background: "#000000", foreground: "#ffffff", cursor: "#ffff00", selectionBackground: "#0050a0" },
  };
  function theme() {
    let scheme = $("#set-scheme").value;
    if (scheme === "match") {
      const root = document.documentElement.dataset.theme;
      scheme = root === "light" || (root === "system" && matchMedia("(prefers-color-scheme: light)").matches) ? "light" : "dark";
    }
    return SCHEMES[scheme];
  }
  function paintScreens() {
    $$(".term-screen").forEach((screen) => { screen.parentElement.style.background = theme().background; });
  }

  function status(state, text) {
    // The full reason is shown over the terminal; the toolbar only needs the state.
    const short = state !== "closed" ? text : text.includes("Reconnecting") ? "reconnecting" : "disconnected";
    connectionBadge.textContent = `Terminal: ${short}`;
    connectionBadge.title = text;
    connectionBadge.className = `badge badge-${{ connected: "ok", connecting: "info", closed: "warn" }[state]}`;
    connectionBadge.dataset.state = state;
    if (overlay) {
      overlay.hidden = state !== "closed";
      $("p", overlay).textContent = text;
    }
  }

  function make(port) {
    const screen = $(`#screen-${port}`);
    const term = new window.Terminal({
      fontFamily: '"JetBrains Mono", ui-monospace, monospace', fontSize: Number($("#set-font").value),
      scrollback: Number($("#set-scroll").value), cursorBlink: true, theme: theme(),
      // Output cannot open links; there is no clipboard add-on, so output cannot write the clipboard.
      linkHandler: { activate() {}, hover() {}, leave() {} },
    });
    const fit = new window.FitAddon.FitAddon();
    term.loadAddon(fit);
    term.open(screen);
    const state = { term, fit, socket: null, retries: 0, timer: 0, state: "closed", text: "not connected" };
    term.attachCustomKeyEventHandler((event) => {
      if (event.type !== "keydown") return true;
      if (event.ctrlKey && event.shiftKey && event.code === "KeyC") {
        event.preventDefault();
        if (term.hasSelection()) navigator.clipboard?.writeText(term.getSelection());
        return false;
      }
      if (event.ctrlKey && event.shiftKey && event.code === "KeyV") return false; // the browser pastes
      if (event.ctrlKey && event.altKey && event.code === "KeyE") {
        event.preventDefault();
        $(`#tab-${port}`).focus();
        return false;
      }
      return true;
    });
    term.onData((data) => {
      active("terminal");
      if (state.socket?.readyState !== 1 || state.state !== "connected") return;
      for (let i = 0; i < data.length; i += 4096) { // long pastes go in pieces
        state.socket.send(JSON.stringify({ type: "input", data: data.slice(i, i + 4096) }));
      }
    });
    term.onResize(() => sendSize(state));
    term.textarea.addEventListener("focus", () => sendSize(state));
    term.textarea.setAttribute("aria-label", `${$(`#tab-${port}`).textContent} of your lab machine. Control Alt E leaves the terminal.`);
    terminals[port] = state;
    return state;
  }

  function sendSize(state) {
    if (state.state === "connected" && state.socket?.readyState === 1) {
      state.socket.send(JSON.stringify({ type: "resize", rows: state.term.rows, cols: state.term.cols }));
    }
  }
  function show(port, state, text) {
    const item = terminals[port];
    item.state = state;
    item.text = text;
    if (port === currentPort) status(state, text);
  }

  async function connect(port, manual) {
    const state = terminals[port] || make(port);
    clearTimeout(state.timer);
    if (state.socket) { state.socket.onclose = null; state.socket.close(); state.socket = null; }
    if (manual) state.retries = 0;
    show(port, "connecting", state.retries ? "reconnecting" : "connecting");
    state.fit.fit();
    // A lab still being built has no machines yet; the page reloads when it is ready.
    const machine = $("#term-machine")?.value;
    if (!machine) { show(port, "closed", "waiting for the machine"); return; }
    let ticket;
    try {
      const response = await post(ws.dataset.ticketUrl, { lab: ws.dataset.lab, machine, port });
      const body = await response.json();
      if (!response.ok) { show(port, "closed", body.error || "not authorized"); return; }
      ticket = body.ticket;
    } catch {
      return retry(port, "The server is not reachable.");
    }
    const socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/terminal/`);
    socket.binaryType = "arraybuffer";
    state.socket = socket;
    let reason = "Connection lost.";
    socket.onopen = () => socket.send(JSON.stringify({ type: "auth", ticket, rows: state.term.rows, cols: state.term.cols }));
    socket.onmessage = (event) => {
      if (typeof event.data !== "string") { state.term.write(new Uint8Array(event.data)); return; }
      const message = JSON.parse(event.data);
      if (message.state === "connected") {
        state.retries = 0;
        state.term.reset(); // the server replays the recent screen
        show(port, "connected", "connected");
        setTimeout(() => sendSize(state), 4000); // again once a booting guest can act on it
      } else if (message.message) reason = message.message;
    };
    socket.onclose = (event) => {
      state.socket = null;
      if ([4001, 4003, 4008, 4009].includes(event.code)) show(port, "closed", reason); // never retried by itself
      else retry(port, reason);
    };
  }

  function retry(port, reason) {
    const state = terminals[port];
    if (state.retries >= 6) { show(port, "closed", `${reason} Use Reconnect when the machine is running.`); return; }
    state.retries += 1;
    show(port, "closed", `${reason} Reconnecting (attempt ${state.retries} of 6)…`);
    state.timer = setTimeout(() => connect(port), Math.min(1000 * 2 ** (state.retries - 1), 10000));
  }

  // Put an example command on the prompt. Never Enter: the learner reads it, edits it and runs it.
  ws.addEventListener("click", (event) => {
    const button = event.target.closest("[data-type]");
    if (!button) return;
    const state = terminals[currentPort];
    const text = button.dataset.type.replace(/[\u0000-\u001f\u007f]/g, " ").trim();
    if (!state || state.state !== "connected" || state.socket?.readyState !== 1) {
      $("#type-note").textContent = "Connect the terminal first.";
      return;
    }
    state.socket.send(JSON.stringify({ type: "input", data: text }));
    $("#type-note").textContent = "Typed, not run. Check it, then press Enter.";
    state.term.focus();
  });

  let fitTimer = 0;
  function fitSoon() {
    clearTimeout(fitTimer);
    fitTimer = setTimeout(() => {
      const state = terminals[currentPort];
      if (state && $(`#screen-${currentPort}`).offsetParent) state.fit.fit();
    }, 80);
  }

  if (available) {
    for (const [id, key] of [["#set-font", "term-font"], ["#set-scheme", "term-scheme"], ["#set-scroll", "term-scroll"]]) {
      const input = $(id);
      if (store.get(key)) input.value = store.get(key);
      input.addEventListener("change", () => {
        store.set(key, input.value);
        for (const state of Object.values(terminals)) {
          state.term.options.fontSize = Math.max(10, Math.min(28, Number($("#set-font").value) || 14));
          state.term.options.scrollback = Number($("#set-scroll").value);
          state.term.options.theme = theme();
        }
        paintScreens();
        fitSoon();
      });
    }
    document.addEventListener("themechange", () => {
      for (const state of Object.values(terminals)) state.term.options.theme = theme();
      paintScreens();
    });
    new ResizeObserver(fitSoon).observe($(".term-screens"));
    const tabs = $$(".term-tab[data-port]");
    const select = (tab) => {
      currentPort = tab.dataset.port;
      tabs.forEach((t) => t.setAttribute("aria-selected", String(t === tab)));
      $$(".term-screen").forEach((screen) => { screen.hidden = screen.id !== `screen-${currentPort}`; });
      if (!terminals[currentPort]) connect(currentPort, true);
      else status(terminals[currentPort].state, terminals[currentPort].text);
      fitSoon();
      setTimeout(() => terminals[currentPort]?.term.focus(), 100);
    };
    tabs.forEach((tab, index) => {
      tab.addEventListener("click", () => select(tab));
      tab.addEventListener("keydown", (event) => {
        const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
        if (step) { const next = tabs[(index + step + tabs.length) % tabs.length]; next.focus(); next.click(); }
      });
    });
    $("#term-machine")?.addEventListener("change", () => {
      for (const [port, state] of Object.entries(terminals)) { state.term.reset(); connect(port, true); }
    });
    $("#term-reconnect").addEventListener("click", () => connect(currentPort, true));
    paintScreens();
    (document.fonts?.load('14px "JetBrains Mono"') || Promise.resolve()).finally(() => connect("serial", true));
    window.addEventListener("beforeunload", (event) => {
      // Protect against Ctrl+W closing the tab while working in an editor.
      if (document.activeElement?.closest(".term-screen")) event.preventDefault();
    });
  } else {
    $("#term-reconnect").disabled = true;
  }
  $("#term-full").addEventListener("click", async () => {
    const pane = $(".ws-center");
    if (document.fullscreenElement) { await document.exitFullscreen(); return; }
    await pane.requestFullscreen?.();
    navigator.keyboard?.lock?.().catch(() => {});
    fitSoon();
  });
  document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement) navigator.keyboard?.unlock?.(); fitSoon(); });

  /* ---------- machine status, progress and idleness ---------- */
  let lastLab = null;
  let wasBusy = false;
  async function poll() {
    if (document.visibilityState !== "visible") return;
    const response = await fetch(ws.dataset.statusUrl, { credentials: "same-origin" }).catch(() => null);
    if (!response?.ok || !response.headers.get("content-type")?.includes("json")) return;
    const data = await response.json();
    $("#ws-machine").textContent = `Machine: ${data.busy ? "working" : data.lab_label.toLowerCase()}`;
    $("#ws-progress").textContent = data.progress;
    const step = $("#grading-step");
    if (step && data.progress) step.textContent = data.progress;
    // Grading may have finished between rendering this page and now.
    if (ws.dataset.grading === "1" && !data.busy) { location.reload(); return; }
    seconds = data.active_seconds;
    showTime();
    const idle = $("#ws-idle");
    const left = Math.min(data.idle_seconds_left ?? Infinity, data.lifetime_seconds_left ?? Infinity);
    idle.hidden = !(isOpen && data.lab === "running" && left < 300);
    if (!idle.hidden) {
      $("span", idle).textContent = data.lifetime_seconds_left <= data.idle_seconds_left
        ? `This lab is destroyed in about ${Math.ceil(left / 60)} min (lifetime limit).`
        : `No activity: the machine powers off in about ${Math.ceil(left / 60)} min.`;
    }
    const changed = lastLab !== null && (lastLab !== data.lab || (wasBusy && !data.busy));
    if (changed && !data.busy) {
      // Rebuilds, expiry and destruction change what the page can do: reload it once.
      if (wasBusy || data.lab === "destroyed" || data.lab === "stopped") location.reload(); // results appear
      else if (data.lab === "running" && available && terminals[currentPort]?.state === "closed") connect(currentPort, true);
    }
    lastLab = data.lab;
    wasBusy = data.busy;
  }
  setInterval(poll, 4000);
  poll();

  /* A declared break: no study time, and the machine is not powered off meanwhile (30 min at most). */
  const breakButton = document.createElement("button");
  breakButton.type = "button";
  breakButton.className = "btn";
  breakButton.textContent = "Take a break";
  breakButton.setAttribute("aria-pressed", "false");
  let breakTimer = 0;
  breakButton.addEventListener("click", () => {
    onBreak = !onBreak;
    breakButton.setAttribute("aria-pressed", String(onBreak));
    breakButton.textContent = onBreak ? "End break" : "Take a break";
    clearTimeout(breakTimer);
    if (onBreak) { breakTimer = setTimeout(() => breakButton.click(), 30 * 60000); report(); } else active();
  });
  // An exam's clock does not stop, so no break is offered during one.
  if (isOpen && ws.dataset.exam !== "1") focusButton.before(breakButton);
})();
