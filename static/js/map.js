(() => {
  "use strict";
  const container = document.querySelector("#map");
  if (!container) return;
  const data = JSON.parse(document.querySelector("#graph-data").textContent);
  const shell = document.querySelector("#map-shell");
  const panel = document.querySelector("#map-panel");
  const status = document.querySelector("#map-status");
  const skillSelect = document.querySelector("#map-skill");
  const categorySelect = document.querySelector("#map-category");

  const byId = new Map(data.nodes.map((n) => [n.id, n]));
  const before = new Map(data.nodes.map((n) => [n.id, []]));
  const after = new Map(data.nodes.map((n) => [n.id, []]));
  for (const e of data.edges) {
    before.get(e.target).push(e.source);
    after.get(e.source).push(e.target);
  }
  const ICONS = { not_assessed: "○", introduced: "◔", learning: "◑", practising: "◕", independent: "●",
    awaiting_retention: "◷", mastered: "★", review_due: "↻", needs_remediation: "!" };

  const start = data.recommended ?? data.nodes[0]?.id;
  const view = { mode: "focus", skill: start, category: byId.get(start)?.category, depth: 1 };
  const narrow = () => container.clientWidth < 600;
  const token = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

  function style() {
    const state = (name, colour) => ({ selector: `node[state="${name}"]`, style: { "border-color": token(colour) } });
    return [
      { selector: "node", style: {
        shape: "round-rectangle", width: 220, height: 78, label: "data(label)",
        "text-wrap": "wrap", "text-max-width": 200, "text-valign": "center", "text-halign": "center",
        "font-size": 15, "font-weight": 600, "line-height": 1.3, color: token("--text"),
        "font-family": "Inter, system-ui, sans-serif", "background-color": token("--surface-2"),
        "border-width": 2, "border-color": token("--border-strong") } },
      state("introduced", "--info"), state("learning", "--info"), state("practising", "--info"),
      state("awaiting_retention", "--info"), state("independent", "--ok"), state("mastered", "--ok"),
      state("review_due", "--warn"), state("needs_remediation", "--bad"),
      { selector: "node.outside", style: { "border-style": "dashed", "background-color": token("--surface") } },
      { selector: "node.category", style: { width: 250, height: 90 } },
      { selector: "node.next", style: { "border-color": token("--info"), "border-width": 4,
        "background-color": token("--info-bg") } },
      { selector: "node.selected", style: { "border-color": token("--accent"), "border-width": 5 } },
      { selector: "edge", style: {
        width: 2.5, "curve-style": "bezier", "line-color": token("--border-strong"),
        "target-arrow-color": token("--border-strong"), "target-arrow-shape": "triangle", "arrow-scale": 1.4 } },
      { selector: "edge.weighted", style: { width: "mapData(weight, 1, 8, 2, 7)", opacity: 0.7 } },
    ];
  }

  const cy = cytoscape({ container, style: style(), minZoom: 0.25, maxZoom: 2, autoungrabify: true });

  function nodeElement(node, classes) {
    const next = node.id === data.recommended;
    return {
      data: { id: `n${node.id}`, skill: node.id, state: node.state,
        label: `${next ? "▶ " : ""}${ICONS[node.state]} ${node.title}` },
      classes: [classes, next ? "next" : ""].join(" ").trim(),
    };
  }

  /* Columns follow the longest chain inside the visible set; on narrow screens they become rows. */
  function layered(ids) {
    const level = new Map();
    const measure = (id) => {
      if (!level.has(id)) {
        const inside = before.get(id).filter((p) => ids.has(p));
        level.set(id, inside.length ? 1 + Math.max(...inside.map(measure)) : 0);
      }
      return level.get(id);
    };
    ids.forEach(measure);
    const columns = new Map();
    [...ids].map((id) => byId.get(id))
      .sort((a, b) => a.categoryOrder - b.categoryOrder || a.order - b.order)
      .forEach((n) => {
        const key = level.get(n.id);
        if (!columns.has(key)) columns.set(key, []);
        columns.get(key).push(n.id);
      });
    const positions = {};
    let offset = 0;
    [...columns.keys()].sort((a, b) => a - b).forEach((key) => {
      const members = columns.get(key);
      if (narrow()) {
        members.forEach((id, i) => { positions[`n${id}`] = { x: (i % 2) * 236, y: offset + Math.floor(i / 2) * 96 }; });
        if (members.length === 1) positions[`n${members[0]}`].x = 118;
        offset += Math.ceil(members.length / 2) * 96 + 50;
      } else {
        members.forEach((id, i) => { positions[`n${id}`] = { x: key * 300, y: (i - (members.length - 1) / 2) * 96 }; });
      }
    });
    return positions;
  }

  function edgesWithin(ids, only) {
    return data.edges.filter((e) => ids.has(e.source) && ids.has(e.target) && (!only || only(e)))
      .map((e) => ({ data: { id: `e${e.source}-${e.target}`, source: `n${e.source}`, target: `n${e.target}` } }));
  }

  function focusSet() {
    const ids = new Set([view.skill]);
    let frontier = [view.skill];
    for (let step = 0; step < view.depth; step += 1) {
      frontier = frontier.flatMap((id) => before.get(id));
      frontier.forEach((id) => ids.add(id));
    }
    after.get(view.skill).forEach((id) => ids.add(id));
    return ids;
  }

  function chainLength(id) {
    const parents = before.get(id);
    return parents.length ? 1 + Math.max(...parents.map(chainLength)) : 0;
  }

  function build() {
    if (view.mode === "overview") {
      const columns = narrow() ? 1 : 3;
      const links = new Map();
      for (const e of data.edges) {
        const [a, b] = [byId.get(e.source).category, byId.get(e.target).category];
        if (a !== b) links.set(`${a}>${b}`, (links.get(`${a}>${b}`) || 0) + 1);
      }
      // Only the strongest links, so the picture stays readable; the category view shows the rest.
      const edges = [...links].filter(([, weight]) => weight >= 2).map(([key, weight]) => {
        const [a, b] = key.split(">");
        return { data: { id: `c${key}`, source: `c${a}`, target: `c${b}`, weight }, classes: "weighted" };
      });
      const nodes = data.categories.map((c, i) => ({
        data: { id: `c${c.code}`, category: c.code, state: "not_assessed",
          label: `${c.title}\n${data.nodes.filter((n) => n.category === c.code).length} skills` },
        classes: "category",
        position: { x: (i % columns) * 340, y: Math.floor(i / columns) * (narrow() ? 130 : 190) },
      }));
      return { elements: [...nodes, ...edges], layout: { name: "preset", fit: false } };
    }
    let ids;
    let own = () => true;
    if (view.mode === "focus") {
      ids = focusSet();
    } else {
      own = (id) => byId.get(id).category === view.category;
      ids = new Set(data.nodes.filter((n) => own(n.id)).map((n) => n.id));
      [...ids].forEach((id) => before.get(id).forEach((p) => ids.add(p)));
    }
    const positions = layered(ids);
    const nodes = [...ids].map((id) => ({ ...nodeElement(byId.get(id), own(id) ? "" : "outside"),
      position: positions[`n${id}`] }));
    // In focus view draw the chain towards the skill and what it leads to, not every side link.
    const edges = edgesWithin(ids, view.mode === "focus"
      ? (e) => e.target === view.skill || e.source === view.skill || !after.get(view.skill).includes(e.target) : null);
    return { elements: [...nodes, ...edges], layout: { name: "preset", fit: false } };
  }

  /* Fit everything if it stays legible; otherwise keep text readable and centre on what matters. */
  function frame() {
    cy.resize();
    cy.fit(undefined, 24);
    const floor = narrow() ? 0.62 : 0.72;
    if (cy.zoom() > 1.05) { cy.zoom(1.05); cy.center(); }
    if (cy.zoom() < floor) {
      cy.zoom(floor);
      const anchor = view.mode === "focus" ? cy.$(`#n${view.skill}`) : cy.nodes().first();
      cy.center(anchor.length ? anchor : undefined);
      // Do not leave empty space on one side while nodes are cut off on the other.
      const box = cy.elements().renderedBoundingBox();
      const shift = (start, end, size) => {
        if (start < 24 && end < size - 24) return Math.min(24 - start, size - 24 - end);
        if (start > 24 && end > size - 24) return -Math.min(start - 24, end - (size - 24));
        return 0;
      };
      cy.panBy({ x: shift(box.x1, box.x2, cy.width()), y: shift(box.y1, box.y2, cy.height()) });
    }
  }

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function links(title, ids) {
    const wrap = element("div");
    wrap.append(element("h3", `${title} (${ids.length})`));
    const items = element("div", "", "chips");
    ids.forEach((id) => {
      const button = element("button", byId.get(id).title, "btn small");
      button.type = "button";
      button.addEventListener("click", () => focusOn(id));
      items.append(button);
    });
    if (!ids.length) items.append(element("span", "Nothing", "muted small"));
    wrap.append(items);
    return wrap;
  }

  function describe(id) {
    const node = byId.get(id);
    const link = element("a", "Open skill page", "btn btn-primary");
    link.href = panel.dataset.skillUrl.replace("__slug__", node.slug);
    const focus = element("button", "Focus on this skill", "btn");
    focus.type = "button";
    focus.addEventListener("click", () => focusOn(id));
    panel.replaceChildren(
      element("h2", node.title),
      element("p", node.slug, "mono muted small"),
      element("span", `${ICONS[node.state]} ${node.stateLabel}`, "badge"),
      ...(id === data.recommended ? [element("span", "▶ Suggested next", "badge badge-info")] : []),
      links("Recommended before", before.get(id)),
      links("Leads to", after.get(id)),
      link,
      ...(view.mode === "focus" && id === view.skill ? [] : [focus]),
    );
    cy.nodes().removeClass("selected");
    cy.$(`#n${id}`).addClass("selected");
  }

  function render() {
    const { elements, layout } = build();
    cy.elements().remove();
    cy.add(elements);
    cy.layout(layout).run();
    frame();
    document.querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === view.mode)));
    document.querySelectorAll("[data-show]").forEach((el) => { el.hidden = el.dataset.show !== view.mode; });
    skillSelect.value = String(view.skill);
    categorySelect.value = view.category;
    if (view.mode === "focus") {
      const deepest = chainLength(view.skill);
      status.textContent = deepest
        ? `Showing ${Math.min(view.depth, deepest)} of ${deepest} prerequisite level(s), and what this leads to.`
        : "No prerequisites. Showing what this skill leads to.";
      document.querySelector('[data-map="less"]').disabled = view.depth <= 1;
      document.querySelector('[data-map="more"]').disabled = view.depth >= deepest;
      describe(view.skill);
    } else {
      status.textContent = view.mode === "category"
        ? "Dashed boxes belong to other categories." : "Select a category to open it. Thicker arrows mean more dependencies.";
      const hint = element("div", "", "empty");
      hint.append(element("strong", view.mode === "category" ? "Select a skill" : "Select a category"));
      panel.replaceChildren(hint);
    }
  }

  function setMode(mode) {
    view.mode = mode;
    const listing = mode === "list";
    document.querySelector("#map-list").hidden = !listing;
    shell.hidden = listing;
    if (!listing) return render();
    document.querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === mode)));
    document.querySelectorAll("[data-show]").forEach((el) => { el.hidden = true; });
    return undefined;
  }

  function focusOn(id) {
    Object.assign(view, { skill: id, depth: 1, category: byId.get(id).category });
    setMode("focus");
  }

  function fullScreen(on) {
    shell.classList.toggle("map-full", on);
    const button = document.querySelector('[data-map="full"]');
    button.setAttribute("aria-pressed", String(on));
    button.textContent = on ? "Exit full screen" : "Full screen";
    frame();
  }

  cy.on("tap", "node", (event) => {
    const code = event.target.data("category");
    if (code) { view.category = code; setMode("category"); } else describe(event.target.data("skill"));
  });
  document.querySelectorAll("[data-mode]").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
  skillSelect.addEventListener("change", () => focusOn(Number(skillSelect.value)));
  categorySelect.addEventListener("change", () => { view.category = categorySelect.value; render(); });
  document.querySelectorAll("[data-map]").forEach((button) => button.addEventListener("click", () => {
    const what = button.dataset.map;
    if (what === "full") fullScreen(!shell.classList.contains("map-full"));
    else if (what === "fit") cy.fit(undefined, 20);
    else if (what === "more" || what === "less") { view.depth += what === "more" ? 1 : -1; render(); }
    else cy.zoom({ level: cy.zoom() * (what === "in" ? 1.25 : 0.8),
      renderedPosition: { x: container.clientWidth / 2, y: container.clientHeight / 2 } });
  }));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && shell.classList.contains("map-full")) fullScreen(false);
  });
  document.addEventListener("themechange", () => cy.style(style()));
  render();
  container.dataset.ready = "true";
})();
