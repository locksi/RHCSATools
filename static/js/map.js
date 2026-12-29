(() => {
  "use strict";
  const container = document.querySelector("#map");
  if (!container) return;
  const data = JSON.parse(document.querySelector("#graph-data").textContent);
  const panel = document.querySelector("#map-panel");
  const select = document.querySelector("#map-skill");
  const filter = document.querySelector("#map-category");

  const columns = new Map();
  for (const node of data.nodes) {
    if (!columns.has(node.depth)) columns.set(node.depth, []);
    columns.get(node.depth).push(node);
  }
  const positions = {};
  for (const [depth, nodes] of columns) {
    nodes.sort((a, b) => a.categoryOrder - b.categoryOrder || a.order - b.order);
    nodes.forEach((node, index) => {
      positions[node.id] = { x: (depth - 1) * 250, y: (index - (nodes.length - 1) / 2) * 58 };
    });
  }

  const token = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  function style() {
    return [
      { selector: "node", style: {
        shape: "round-rectangle", width: 180, height: 34, label: "data(slug)",
        "text-valign": "center", "text-halign": "center", "font-size": 13, color: token("--text"),
        "font-family": "JetBrains Mono, monospace", "background-color": token("--surface-2"),
        "border-width": 2, "border-color": token("--border-strong") } },
      { selector: 'node[state="prerequisite_required"]', style: { "border-style": "dashed" } },
      { selector: "edge", style: {
        width: 1.2, "curve-style": "bezier", "line-color": token("--border-strong"),
        "target-arrow-color": token("--border-strong"), "target-arrow-shape": "triangle",
        "arrow-scale": 0.8, opacity: 0.55 } },
      { selector: "node.selected", style: { "border-color": token("--accent"), "border-width": 4 } },
      { selector: "node.related", style: { "border-color": token("--info") } },
      { selector: "edge.related", style: {
        "line-color": token("--info"), "target-arrow-color": token("--info"), opacity: 1, width: 2 } },
      { selector: ".dim", style: { opacity: 0.12 } },
    ];
  }

  const cy = cytoscape({
    container,
    elements: [
      ...data.nodes.map((n) => ({ data: { ...n, id: `n${n.id}` }, position: positions[n.id] })),
      ...data.edges.map((e) => ({ data: { id: `e${e.source}-${e.target}`, source: `n${e.source}`, target: `n${e.target}` } })),
    ],
    layout: { name: "preset", fit: false },
    style: style(), minZoom: 0.2, maxZoom: 2, autoungrabify: true,
  });

  function home() {
    cy.zoom(container.clientWidth < 600 ? 0.55 : 0.8);
    cy.pan({ x: cy.zoom() * 110, y: container.clientHeight / 2 });
  }

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function list(title, nodes) {
    const wrap = element("div");
    wrap.append(element("h3", `${title} (${nodes.length})`));
    const items = element("div", "", "chips");
    nodes.forEach((node) => {
      const button = element("button", node.data("slug"), "btn small mono");
      button.type = "button";
      button.addEventListener("click", () => choose(node.data("slug"), true));
      items.append(button);
    });
    if (!nodes.length) items.append(element("span", "None", "muted small"));
    wrap.append(items);
    return wrap;
  }

  function choose(slug, centre) {
    const node = cy.nodes().filter((n) => n.data("slug") === slug);
    if (!node.length) return;
    cy.elements().removeClass("selected related dim");
    filter.value = "";
    const chain = node.predecessors().union(node.successors()).union(node);
    cy.elements().not(chain).addClass("dim");
    node.predecessors().union(node.outgoers()).addClass("related");
    node.addClass("selected");
    if (centre) {
      const near = node.closedNeighborhood();
      cy.fit(near, 30);
      if (cy.zoom() > 0.9) { cy.zoom(0.9); cy.center(near); }
    }
    select.value = slug;

    const link = element("a", "Open skill page", "btn btn-primary");
    link.href = panel.dataset.skillUrl.replace("__slug__", slug);
    panel.replaceChildren(
      element("h2", node.data("title")),
      element("p", slug, "mono muted small"),
      element("span", node.data("stateLabel"), "badge"),
      list("Requires", node.incomers("node")),
      list("Unlocks", node.outgoers("node")),
      link,
    );
  }

  cy.on("tap", "node", (event) => choose(event.target.data("slug"), false));
  cy.on("tap", (event) => { if (event.target === cy) cy.elements().removeClass("selected related dim"); });
  select.addEventListener("change", () => choose(select.value, true));
  filter.addEventListener("change", () => {
    cy.elements().removeClass("selected related dim");
    if (!filter.value) return home();
    const chosen = cy.nodes().filter((n) => n.data("category") === filter.value);
    cy.elements().not(chosen.union(chosen.edgesWith(chosen))).addClass("dim");
    cy.fit(chosen, 30);
  });
  document.querySelectorAll("[data-map]").forEach((button) => button.addEventListener("click", () => {
    const what = button.dataset.map;
    if (what === "fit") cy.fit(undefined, 20);
    else cy.zoom({ level: cy.zoom() * (what === "in" ? 1.25 : 0.8),
      renderedPosition: { x: container.clientWidth / 2, y: container.clientHeight / 2 } });
  }));
  document.addEventListener("themechange", () => cy.style(style()));
  home();
  container.dataset.ready = "true";
})();
