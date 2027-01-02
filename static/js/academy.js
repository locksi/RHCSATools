// Lessons and the command library: linked explanations, the place reached, and small learning models.
// The models interpret a few commands themselves, in this page. Nothing is sent to or run on a machine.
(() => {
  "use strict";

  function el(tag, options = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(options)) {
      if (key === "class") node.className = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (value !== false && value != null) node.setAttribute(key, value === true ? "" : value);
    }
    node.append(...children.filter((c) => c != null));
    return node;
  }
  let fields = 0;
  function field(label, input) {
    input.id = `model-${++fields}`;
    return el("label", { for: input.id }, label, input);
  }

  // --- a command and its explanation light up together ------------------------
  document.querySelectorAll("[data-breakdown]").forEach((box) => {
    const show = (number) => box.querySelectorAll("[data-part]").forEach((n) =>
      n.classList.toggle("is-on", n.dataset.part === number));
    for (const type of ["mouseover", "focusin"]) {
      box.addEventListener(type, (event) => {
        const part = event.target.closest("[data-part]");
        if (part) show(part.dataset.part);
      });
    }
    box.querySelectorAll("a.token").forEach((a) => a.addEventListener("click", (event) => {
      event.preventDefault();
      show(a.dataset.part);
      box.querySelector(`.parts [data-part="${a.dataset.part}"]`).scrollIntoView({ block: "nearest" });
    }));
  });

  // --- the part of the lesson being read, so that "Resume" can return to it ----
  const lesson = document.querySelector("[data-lesson]");
  if (lesson) {
    const token = document.querySelector("[name=csrfmiddlewaretoken]")?.value;
    let current = "", saved = "";
    const save = () => {
      if (!current || current === saved) return;
      saved = current;
      const body = new FormData();
      body.set("csrfmiddlewaretoken", token);
      body.set("action", "place");
      body.set("part", current);
      navigator.sendBeacon(lesson.dataset.placeUrl, body);
    };
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) if (entry.isIntersecting) current = entry.target.dataset.partName;
      document.querySelectorAll(".lesson-parts a").forEach((a) => {
        if (a.hash === `#${current}`) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current");
      });
    }, { rootMargin: "-20% 0px -70% 0px" });
    lesson.querySelectorAll("[data-part-name]").forEach((part) => observer.observe(part));
    document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") save(); });
    window.addEventListener("pagehide", save);
  }

  // --- a few commands, interpreted here for the pipeline model ------------------
  const CLASSES = { digit: "0-9", alpha: "A-Za-z", upper: "A-Z", lower: "a-z", alnum: "A-Za-z0-9", space: " \\t", punct: "!-\\/:-@\\[-`{-~" };
  function pattern(text, extended, flags) {
    let source = text.replace(/\[:(\w+):\]/g, (all, name) => CLASSES[name] ?? all);
    if (!extended) source = source.replace(/\\?[+?|(){}]/g, (m) => (m.length === 2 ? m[1] : `\\${m}`));
    source = source.replace(/\\</g, "\\b").replace(/\\>/g, "\\b");
    return new RegExp(source, flags);
  }
  const lines = (text) => (text === "" ? [] : text.replace(/\n$/, "").split("\n"));
  const joined = (list) => (list.length ? `${list.join("\n")}\n` : "");

  function options(args, valued) {
    const found = {}, rest = [];
    for (let i = 0; i < args.length; i++) {
      const arg = args[i];
      if (!/^-[^-]/.test(arg)) { rest.push(arg); continue; }
      if (/^-\d+$/.test(arg)) { found.n = arg.slice(1); continue; }
      for (let j = 1; j < arg.length; j++) {
        if (valued.includes(arg[j])) { found[arg[j]] = arg.slice(j + 1) || args[++i]; break; }
        found[arg[j]] = true;
      }
    }
    return [found, rest];
  }

  function picks(list, count) {
    const wanted = new Set();
    for (const part of String(list).split(",")) {
      const [from, to] = part.includes("-") ? part.split("-") : [part, part];
      for (let n = Number(from || 1); n <= Number(to || count); n++) wanted.add(n);
    }
    return wanted;
  }

  function sources(names, stdin, files, command) {
    if (!names.length) return { text: stdin, err: "" };
    let text = "", err = "";
    for (const name of names) {
      if (name === "-") text += stdin;
      else if (name in files) text += files[name];
      else err += `${command}: ${name}: No such file or directory\n`;
    }
    return { text, err };
  }

  const COMMANDS = {
    echo: (args) => ({ out: `${args.filter((a, i) => !(i === 0 && a === "-n")).join(" ")}${args[0] === "-n" ? "" : "\n"}` }),
    ls(args, stdin, files) {
      const names = args.filter((a) => !a.startsWith("-"));
      if (!names.length) return { out: joined(Object.keys(files).sort()) };
      const missing = names.filter((n) => !(n in files));
      return { out: joined(names.filter((n) => n in files).sort()), rc: missing.length ? 2 : 0,
        err: joined(missing.map((n) => `ls: cannot access '${n}': No such file or directory`)) };
    },
    cat(args, stdin, files) {
      const { text, err } = sources(args, stdin, files, "cat");
      return { out: text, err, rc: err ? 1 : 0 };
    },
    grep(args, stdin, files) {
      const [o, rest] = options(args, ["e"]);
      const wanted = o.e ?? rest.shift();
      if (wanted === undefined) return { err: "Usage: grep [OPTION]... PATTERNS [FILE]...\n", rc: 2 };
      const { text, err } = sources(rest, stdin, files, "grep");
      const source = o.w ? `\\b(?:${wanted})\\b` : wanted;
      const re = o.F ? null : pattern(source, o.E || o.w, o.i ? "gi" : "g");
      const hit = (line) => (re ? (re.lastIndex = 0, re.test(line)) : line.includes(wanted));
      const found = lines(text).map((line, i) => [line, i + 1]).filter(([line]) => hit(line) !== Boolean(o.v));
      let out = found.map(([line, n]) => (o.n ? `${n}:${line}` : line));
      if (o.o && re) out = found.flatMap(([line]) => line.match(re) ?? []);
      if (o.c) out = [String(found.length)];
      return { out: joined(out), err, rc: err ? 2 : found.length ? 0 : 1 };
    },
    sort(args, stdin, files) {
      const [o, rest] = options(args, ["k", "t"]);
      const { text, err } = sources(rest, stdin, files, "sort");
      const key = (line) => {
        if (!o.k) return line;
        const parts = o.t ? line.split(o.t) : line.trim().split(/\s+/);
        return parts.slice(parseInt(o.k, 10) - 1, /,/.test(o.k) ? parseInt(o.k.split(",")[1], 10) : undefined).join(" ");
      };
      const number = (line) => parseFloat(key(line)) || 0;
      const numeric = o.n || o.h || /n/.test(o.k ?? "");
      let list = lines(text).sort((a, b) => (numeric ? number(a) - number(b) : 0) || (key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0));
      if (o.r || /r/.test(o.k ?? "")) list.reverse();
      if (o.u) list = list.filter((line, i) => i === 0 || line !== list[i - 1]);
      return { out: joined(list), err, rc: err ? 2 : 0 };
    },
    uniq(args, stdin, files) {
      const [o, rest] = options(args, []);
      const { text, err } = sources(rest, stdin, files, "uniq");
      const groups = [];
      for (const line of lines(text)) {
        if (groups.length && groups.at(-1)[0] === line) groups.at(-1)[1]++; else groups.push([line, 1]);
      }
      const kept = groups.filter(([, n]) => (o.d ? n > 1 : o.u ? n === 1 : true));
      return { out: joined(kept.map(([line, n]) => (o.c ? `${String(n).padStart(7)} ${line}` : line))), err, rc: err ? 1 : 0 };
    },
    cut(args, stdin, files) {
      const [o, rest] = options(args, ["d", "f", "c"]);
      const { text, err } = sources(rest, stdin, files, "cut");
      if (!o.f && !o.c) return { err: "cut: you must specify a list of bytes, characters, or fields\n", rc: 1 };
      const mark = o.d ?? "\t";
      const cut = (line) => {
        const parts = o.c ? [...line] : line.split(mark);
        if (!o.c && parts.length === 1) return line;
        const wanted = picks(o.c ?? o.f, parts.length);
        return parts.filter((_, i) => wanted.has(i + 1)).join(o.c ? "" : mark);
      };
      return { out: joined(lines(text).map(cut)), err, rc: err ? 1 : 0 };
    },
    wc(args, stdin, files) {
      const [o, rest] = options(args, []);
      const { text, err } = sources(rest, stdin, files, "wc");
      const counts = [(text.match(/\n/g) ?? []).length, text.split(/\s+/).filter(Boolean).length, text.length];
      const chosen = o.l || o.w || o.c ? [o.l && counts[0], o.w && counts[1], o.c && counts[2]].filter((n) => n !== undefined && n !== false) : counts;
      return { out: `${chosen.join(" ")}${rest.length ? ` ${rest[0]}` : ""}\n`, err, rc: err ? 1 : 0 };
    },
    head(args, stdin, files) {
      const [o, rest] = options(args, ["n"]);
      const { text, err } = sources(rest, stdin, files, "head");
      return { out: joined(lines(text).slice(0, Number(o.n ?? 10))), err, rc: err ? 1 : 0 };
    },
    tail(args, stdin, files) {
      const [o, rest] = options(args, ["n"]);
      const { text, err } = sources(rest, stdin, files, "tail");
      const n = String(o.n ?? 10), list = lines(text);
      return { out: joined(n.startsWith("+") ? list.slice(Number(n) - 1) : list.slice(-Number(n) || list.length)), err, rc: err ? 1 : 0 };
    },
    tr(args, stdin) {
      const [o, rest] = options(args, []);
      const expand = (set) => (set ?? "").replace(/\\n/g, "\n").replace(/\[:(\w+):\]/g, (all, name) => CLASSES[name] ?? all)
        .replace(/(.)-(.)/g, (all, a, b) => { let out = ""; for (let c = a.charCodeAt(0); c <= b.charCodeAt(0); c++) out += String.fromCharCode(c); return out; });
      const from = expand(rest[0]), to = expand(rest[1]);
      let out = [...stdin];
      if (o.d) out = out.filter((c) => !from.includes(c));
      else if (to) out = out.map((c) => (from.includes(c) ? to[Math.min(from.indexOf(c), to.length - 1)] : c));
      if (o.s) { const set = to || from; out = out.filter((c, i) => !(c === out[i - 1] && set.includes(c))); }
      return { out: out.join("") };
    },
    sed(args, stdin, files) {
      const [o, rest] = options(args, []);
      const script = rest.shift() ?? "";
      const { text, err } = sources(rest, stdin, files, "sed");
      const swap = script.match(/^s(.)(.*?)\1(.*?)\1([gi]*)$/), show = script.match(/^\/(.*)\/([pd])$/);
      if (!swap && !show) return { err: "sed: this model knows s/old/new/, s/old/new/g, /text/p and /text/d\n", rc: 1 };
      const re = pattern(swap ? swap[2] : show[1], o.E, swap?.[4].includes("g") ? "g" : "");
      const out = lines(text).flatMap((line) => {
        if (swap) return [line.replace(re, swap[3].replace(/&/g, "$$&"))];
        const hit = re.test(line);
        return show[2] === "d" ? (hit ? [] : [line]) : o.n ? (hit ? [line] : []) : hit ? [line, line] : [line];
      });
      return { out: joined(out), err, rc: err ? 2 : 0 };
    },
    awk(args, stdin, files) {
      const [o, rest] = options(args, ["F"]);
      const program = (rest.shift() ?? "").match(/^\s*(?:\/(.*)\/)?\s*\{\s*print\s*(.*?)\s*\}\s*$/);
      if (!program) return { err: "awk: this model knows '{print $1, $2}' and '/text/ {print $1}'\n", rc: 2 };
      const { text, err } = sources(rest, stdin, files, "awk");
      const out = lines(text).filter((line) => !program[1] || pattern(program[1], true).test(line)).map((line) => {
        const parts = o.F ? line.split(o.F) : line.trim().split(/\s+/);
        return program[2] ? program[2].split(/\s*,\s*/).map((item) => item.replace(/\$(NF|\d+)|"([^"]*)"/g, (all, n, quoted) =>
          (quoted !== undefined ? quoted : n === "NF" ? parts.at(-1) : n === "0" ? line : parts[n - 1] ?? ""))).join(" ") : line;
      });
      return { out: joined(out), err, rc: err ? 2 : 0 };
    },
    tee(args, stdin, files) {
      const [o, rest] = options(args, []);
      for (const name of rest) files[name] = (o.a ? files[name] ?? "" : "") + stdin;
      return { out: stdin };
    },
    true: () => ({}),
    false: () => ({ rc: 1 }),
  };

  function tokens(line) {
    const found = [];
    const re = /\s*(?:(2>&1|&>|2>>|2>|>>|>|<|\|)|((?:"(?:[^"\\]|\\.)*"|'[^']*'|\\.|[^\s|<>"'\\])+))/y;
    while (re.lastIndex < line.trimEnd().length) {
      const m = re.exec(line);
      if (!m) throw new Error("a quote is not closed");
      if (m[1]) found.push({ op: m[1] });
      else found.push({ word: m[2].replace(/"((?:[^"\\]|\\.)*)"|'([^']*)'|\\(.)/g, (all, double, single, escaped) =>
        (double !== undefined ? double.replace(/\\(["\\$`])/g, "$1") : single ?? escaped)) });
    }
    return found;
  }

  function runPipeline(line, original) {
    const files = { ...original }, stages = [[]];
    for (const token of tokens(line)) { if (token.op === "|") stages.push([]); else stages.at(-1).push(token); }
    let stdin = "", screen = "";
    const shown = stages.map((stage, position) => {
      const words = [], notes = [];
      let out = null, err = null, merged = false, text = stdin;
      for (let i = 0; i < stage.length; i++) {
        const { op, word } = stage[i];
        if (!op) { words.push(word); continue; }
        if (op === "2>&1") { merged = true; err = out; continue; }
        const target = stage[++i]?.word;
        if (!target) throw new Error(`${op} needs a file name after it`);
        if (op === "<") {
          if (!(target in files)) throw new Error(`${target}: No such file or directory`);
          text = files[target]; notes.push(`stdin is read from ${target}`);
        } else {
          const to = { target, append: op.endsWith(">>") };
          if (!to.append) files[target] = "";
          if (op === "&>") { out = to; err = to; merged = true; } else if (op.startsWith("2")) { err = to; merged = false; } else out = to;
        }
      }
      if (!words.length) throw new Error("a command is missing beside |");
      const run = COMMANDS[words[0]];
      const result = { out: "", err: "", rc: 0, ...(run ? run(words.slice(1), text, files)
        : { err: `bash: ${words[0]}: command not found\n`, rc: 127 }) };
      const last = position === stages.length - 1;
      const write = (to, data) => { files[to.target] = (files[to.target] ?? "") + data; };
      let passed = "";
      if (out) { write(out, result.out); notes.push(`stdout ${out.append ? "is added to" : "replaces"} ${out.target}`); }
      else if (last) screen += result.out; else passed = result.out;
      if (merged && !err) { if (last) screen += result.err; else passed += result.err; notes.push("stderr follows stdout"); }
      else if (err) { write(err, result.err); notes.push(`stderr goes to ${err.target}`); }
      else screen += result.err;
      stdin = passed;
      return { words, text, result, notes, last, passed };
    });
    return { shown, files, screen };
  }

  const MODELS = {
    pipeline(config, stage) {
      const input = el("input", { class: "mono", value: config.command, autocomplete: "off", spellcheck: "false" });
      const output = el("div", { class: "stages" });
      const block = (label, text, type = "") => el("div", {}, el("span", { class: "muted small" }, label),
        el("pre", { class: `stream ${type}` }, text === "" ? "(nothing)" : text));
      const draw = () => {
        let done;
        try { done = runPipeline(input.value, config.files); } catch (error) {
          output.replaceChildren(el("p", { class: "grading-note" }, `The shell would stop here: ${error.message}.`));
          return;
        }
        const parts = done.shown.flatMap((s, i) => [
          i ? el("div", { class: "pipe-arrow" }, `| ${lines(s.text).length} line(s) flow from stdout into stdin`) : null,
          el("div", { class: "stage" }, el("header", {}, el("code", {}, s.words.join(" ")),
            el("span", { class: `badge ${s.result.rc ? "badge-warn" : "badge-ok"}` }, `exit status ${s.result.rc}`),
            ...s.notes.map((n) => el("span", { class: "badge badge-info" }, n))),
          block("stdout", s.result.out), s.result.err ? block("stderr", s.result.err, "err") : null)]);
        const made = Object.entries(done.files).filter(([name, text]) => config.files[name] !== text);
        output.replaceChildren(...parts.filter(Boolean),
          ...made.map(([name, text]) => el("div", { class: "stage file" }, el("header", {}, `File ${name} afterwards`), block("contents", text))),
          el("div", { class: "stage" }, el("header", {}, "What you see on the terminal"), block("screen", done.screen)));
      };
      const examples = (config.tries ?? []).map((text) => el("button", { type: "button", class: "btn", onclick: () => { input.value = text; draw(); } }, el("code", {}, text)));
      const names = Object.entries(config.files).map(([name, text]) => el("details", {}, el("summary", {}, el("code", {}, name)), el("pre", { class: "screen" }, text)));
      input.addEventListener("input", draw);
      stage.replaceChildren(field("Change the command line and watch each stream", input),
        el("div", { class: "actions" }, ...examples), ...names, output);
      draw();
    },

    mode(config, stage) {
      let bits = parseInt(config.mode, 8);
      const who = ["Owner", "Group", "Other"], what = ["r", "w", "x"];
      const meaning = config.directory ? { r: "list the names in it", w: "create, rename and delete names in it", x: "pass through it to reach what is inside" }
        : { r: "read the contents", w: "change the contents", x: "run it as a program" };
      const draw = () => {
        const symbol = who.map((_, c) => what.map((l, b) => ((bits >> (8 - c * 3 - b)) & 1 ? l : "-")).join("")).join("");
        const rows = who.map((name, c) => el("tr", {}, el("th", { scope: "row" }, name), ...what.map((letter, b) => {
          const bit = 1 << (8 - c * 3 - b);
          return el("td", {}, el("button", { type: "button", "aria-pressed": String(Boolean(bits & bit)), "aria-label": `${name}: ${letter}`,
            onclick: () => { bits ^= bit; draw(); stage.querySelector(`[aria-label="${name}: ${letter}"]`).focus(); } }, letter));
        }), el("td", {}, el("span", { class: "readout" }, String((bits >> (6 - c * 3)) & 7)))));
        stage.replaceChildren(el("table", { class: "bits" }, el("thead", {}, el("tr", {}, el("th", {}, ""), ...["read", "write", "execute", "digit"].map((t) => el("th", { scope: "col" }, t)))), el("tbody", {}, ...rows)),
          el("p", { class: "readout" }, `${config.directory ? "d" : "-"}${symbol}   chmod ${bits.toString(8).padStart(3, "0")} ${config.name}`),
          el("ul", {}, ...who.map((name, c) => {
            const can = what.filter((_, b) => (bits >> (8 - c * 3 - b)) & 1).map((l) => meaning[l]);
            return el("li", {}, `${["The owner", "A member of the group, unless they are the owner", "Everyone else"][c]}: ${can.join("; ") || "nothing"}.`);
          })));
      };
      draw();
    },

    umask(config, stage) {
      const input = el("input", { class: "mono short", value: config.value, maxlength: "4" });
      const output = el("div", {});
      const symbol = (n) => [6, 3, 0].map((s) => ["r", "w", "x"].map((l, b) => ((n >> s) & (4 >> b) ? l : "-")).join("")).join("");
      const draw = () => {
        if (!/^0?[0-7]{1,3}$/.test(input.value)) { output.replaceChildren(el("p", {}, "A umask is up to three octal digits, such as 027.")); return; }
        const mask = parseInt(input.value, 8);
        const row = (kind, start) => el("tr", {}, el("th", { scope: "row" }, kind), el("td", {}, start.toString(8)), el("td", {}, `without ${symbol(mask)}`),
          el("td", {}, el("span", { class: "readout" }, `${(start & ~mask).toString(8).padStart(3, "0")}  ${symbol(start & ~mask)}`)));
        output.replaceChildren(el("div", { class: "table-wrap" }, el("table", {}, el("thead", {}, el("tr", {}, ...["New", "Programs ask for", "The umask takes away", "Result"].map((t) => el("th", { scope: "col" }, t)))),
          el("tbody", {}, row("file", 0o666), row("directory", 0o777)))));
      };
      input.addEventListener("input", draw);
      stage.replaceChildren(field("umask", input), output);
      draw();
    },

    cron(config, stage) {
      const input = el("input", { class: "mono", value: config.value, autocomplete: "off" });
      const output = el("div", {});
      const limits = [["minute", 0, 59], ["hour", 0, 23], ["day of the month", 1, 31], ["month", 1, 12], ["day of the week", 0, 7]];
      const names = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12, sun: 0, mon: 1, tue: 2, wed: 3, thu: 4, fri: 5, sat: 6 };
      const expand = (text, [label, low, high]) => {
        const found = new Set();
        for (const part of text.toLowerCase().split(",")) {
          const m = part.match(/^(\*|(\w+)(?:-(\w+))?)(?:\/(\d+))?$/);
          if (!m) throw new Error(`“${text}” is not a valid ${label}`);
          const value = (t) => (t in names ? names[t] : Number(t));
          const from = m[1] === "*" ? low : value(m[2]), to = m[1] === "*" ? high : m[3] ? value(m[3]) : m[4] ? high : from;
          if (!(from >= low && to <= high && from <= to)) throw new Error(`the ${label} goes from ${low} to ${high}`);
          for (let n = from; n <= to; n += Number(m[4] ?? 1)) found.add(n);
        }
        return found;
      };
      const draw = () => {
        try {
          const parts = input.value.trim().split(/\s+/);
          if (parts.length < 5) throw new Error(`there are ${parts.length} fields and five are needed before the command`);
          const sets = limits.map((limit, i) => expand(parts[i], limit));
          if (sets[4].has(7)) sets[4].add(0);
          const either = parts[2] !== "*" && parts[4] !== "*", runs = [], at = new Date();
          at.setSeconds(0, 0);
          for (let day = 0; day < 1500 && runs.length < 5; day++) {
            const date = new Date(at.getFullYear(), at.getMonth(), at.getDate() + day);
            const dom = sets[2].has(date.getDate()), dow = sets[4].has(date.getDay());
            if (!sets[3].has(date.getMonth() + 1) || !(either ? dom || dow : dom && dow)) continue;
            for (let m = 0; m < 1440 && runs.length < 5; m++) {
              const time = new Date(date.getFullYear(), date.getMonth(), date.getDate(), Math.floor(m / 60), m % 60);
              if (time > at && sets[1].has(Math.floor(m / 60)) && sets[0].has(m % 60)) runs.push(time);
            }
          }
          output.replaceChildren(el("dl", { class: "pairs" }, ...limits.flatMap(([label], i) => [el("dt", {}, el("code", {}, parts[i])), el("dd", {}, `${label}: ${parts[i] === "*" ? "every" : [...sets[i]].sort((a, b) => a - b).slice(0, 14).join(", ") + (sets[i].size > 14 ? ", …" : "")}`)])),
            el("p", {}, runs.length ? "The next times it would run:" : "It never runs."), el("ul", {}, ...runs.map((r) => el("li", {}, r.toLocaleString([], { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })))),
            ...(either ? [el("p", { class: "grading-note" }, "Both day fields are set, so it runs when either of them matches.")] : []));
        } catch (error) { output.replaceChildren(el("p", { class: "grading-note" }, `cron would reject this: ${error.message}.`)); }
      };
      input.addEventListener("input", draw);
      stage.replaceChildren(field("Minute, hour, day, month, weekday", input), output);
      draw();
    },

    prefix(config, stage) {
      const first = el("input", { class: "mono", value: config.value, autocomplete: "off" });
      const second = el("input", { class: "mono", value: config.other, autocomplete: "off" });
      const output = el("div", {});
      const number = (text) => { const p = text.split("."); return p.length === 4 && p.every((x) => /^\d{1,3}$/.test(x) && x < 256) ? p.reduce((n, x) => n * 256 + Number(x), 0) : null; };
      const dotted = (n) => [24, 16, 8, 0].map((s) => Math.floor(n / 2 ** s) % 256).join(".");
      const draw = () => {
        const [address, length] = first.value.trim().split("/"), ip = number(address), bits = Number(length), peer = number(second.value.trim());
        if (ip === null || !/^\d+$/.test(length ?? "") || bits > 30 || bits < 1) { output.replaceChildren(el("p", {}, "Write an address and a prefix length from 1 to 30, such as 192.168.10.37/26.")); return; }
        const size = 2 ** (32 - bits), network = Math.floor(ip / size) * size;
        const binary = [...ip.toString(2).padStart(32, "0")].map((b, i) => `${i && i % 8 === 0 ? "." : ""}${i === bits ? "|" : ""}${b}`).join("");
        const near = peer !== null && Math.floor(peer / size) * size === network;
        const rows = [["In binary", binary], ["Network part", `${bits} bits, netmask ${dotted(2 ** 32 - size)}`], ["Network address", dotted(network)], ["Usable addresses", `${dotted(network + 1)} to ${dotted(network + size - 2)} (${size - 2})`], ["Broadcast address", dotted(network + size - 1)]];
        output.replaceChildren(el("dl", { class: "pairs" }, ...rows.flatMap(([a, b]) => [el("dt", {}, a), el("dd", {}, el("code", {}, b))])),
          el("p", { class: "grading-note" }, peer === null ? "The second address is not valid." : near ? `${dotted(peer)} is in the same network: packets go to it directly.` : `${dotted(peer)} is in another network: packets go to the gateway, and without a route nothing is sent.`));
      };
      for (const input of [first, second]) input.addEventListener("input", draw);
      stage.replaceChildren(el("div", { class: "visual-row" }, field("This machine", first), field("Another machine", second)), output);
      draw();
    },

    storage(config, stage) {
      const start = () => ({ disks: [5], volume: 3, system: 3, said: "One 5 GiB disk, one 3 GiB volume, and a file system that fills it." });
      let now = start();
      const svg = (name, attributes, text) => {
        const node = document.createElementNS("http://www.w3.org/2000/svg", name);
        for (const [k, v] of Object.entries(attributes)) node.setAttribute(k, v);
        if (text) node.textContent = text;
        return node;
      };
      const bar = (y, label, parts, scale) => parts.flatMap(([text, size, kind], i) => {
        const x = 130 + parts.slice(0, i).reduce((n, p) => n + p[1], 0) * scale;
        return [...(i ? [] : [svg("text", { x: 0, y: y + 20 }, label)]), svg("rect", { x, y, width: Math.max(size * scale - 2, 0), height: 30, rx: 5, class: kind }),
          ...(size * scale > 46 ? [svg("text", { x: x + 6, y: y + 19, class: "chart-on" }, text)] : [])];
      });
      const act = (label, change) => el("button", { type: "button", class: "btn", onclick: () => { change(); draw(); } }, el("code", {}, label));
      const draw = () => {
        const total = now.disks.reduce((a, b) => a + b, 0), free = total - now.volume, scale = 540 / Math.max(total, 10);
        const picture = svg("svg", { viewBox: "0 0 680 150", class: "chart wide", role: "img", "aria-label": `Volume group ${total} GiB, volume ${now.volume} GiB, file system ${now.system} GiB` });
        picture.append(...bar(5, "Disks (PV)", now.disks.map((s, i) => [`disk ${i + 1}: ${s} GiB`, s, "chart-bar"]), scale),
          ...bar(55, "Group (VG)", [[`volume ${now.volume} GiB`, now.volume, "chart-bar"], [`free ${free} GiB`, free, "chart-track"]], scale),
          ...bar(105, "File system", [[`df shows ${now.system} GiB`, now.system, "chart-bar"], [`unused ${now.volume - now.system} GiB`, now.volume - now.system, "chart-track"]], scale));
        stage.replaceChildren(el("div", { class: "actions" },
          act("vgextend vg /dev/vdc", () => { now.disks.push(5); now.said = "The group grew by one disk. The volume and the file system did not change."; }),
          act("lvextend -L +2G /dev/vg/data", () => {
            if (now.volume + 2 > now.disks.reduce((a, b) => a + b, 0)) now.said = "Refused: the group has too few free extents. Extend the group first.";
            else { now.volume += 2; now.said = "The volume grew. df still reports the old size, because the file system was not told."; }
          }),
          act("xfs_growfs /data", () => { now.said = now.system === now.volume ? "Nothing to do: the file system already fills its volume." : "The file system now fills the volume, and df agrees."; now.system = now.volume; }),
          act("lvextend -r -L +2G /dev/vg/data", () => {
            if (now.volume + 2 > now.disks.reduce((a, b) => a + b, 0)) now.said = "Refused: the group has too few free extents. Extend the group first.";
            else { now.volume += 2; now.system = now.volume; now.said = "-r grew the volume and then its file system in one step."; }
          }),
          el("button", { type: "button", class: "btn", onclick: () => { now = start(); draw(); } }, "Start over")), picture, el("p", { class: "grading-note" }, now.said));
      };
      draw();
    },

    selinux(config, stage) {
      const types = { httpd_sys_content_t: true, httpd_user_content_t: "httpd_enable_homedirs", user_home_t: false, default_t: false, var_log_t: false };
      const select = (items) => el("select", {}, ...items.map(([v, t]) => el("option", { value: v }, t)));
      const mode = select([["yes", "rwxr-xr-x: everyone may read"], ["no", "rwx------: only the owner"]]);
      const type = select(Object.keys(types).map((t) => [t, t]));
      const bool = select([["off", "httpd_enable_homedirs off"], ["on", "httpd_enable_homedirs on"]]);
      const policy = select([["enforcing", "enforcing"], ["permissive", "permissive"]]);
      const output = el("ol", { class: "flow" });
      const step = (title, text, ok) => el("li", {}, el("div", { class: "flow-step" }, el("strong", {}, title), " ", el("span", { class: `badge ${ok === null ? "" : ok ? "badge-ok" : "badge-bad"}` }, ok === null ? "not reached" : ok ? "allowed" : "denied")), el("div", { class: "flow-text" }, text));
      const draw = () => {
        const dac = mode.value === "yes", rule = types[type.value];
        const mac = rule === true || (typeof rule === "string" && bool.value === "on");
        const result = dac && (mac || policy.value === "permissive");
        output.replaceChildren(step("1. Permissions", dac ? "The web server runs as user apache, and the mode lets other users read." : "The mode stops apache. SELinux is never asked, so there is no SELinux message to find.", dac),
          step("2. SELinux policy", !dac ? "Checked only after the permissions allow it." : rule === true ? "A rule lets httpd_t read this type." : typeof rule === "string" ? `A rule exists, but it only counts while ${rule} is on.` : `No rule lets httpd_t read ${type.value}.${mac ? "" : " The denial is written to the audit log."}`, dac ? mac : null),
          step("3. Result", result ? (mac ? "The page is served." : "Permissive mode logs the denial and lets it through.") : "The browser gets 403 Forbidden.", result));
      };
      for (const input of [mode, type, bool, policy]) input.addEventListener("change", draw);
      stage.replaceChildren(el("p", {}, "The web server, in the domain httpd_t, wants to read a file."), el("div", { class: "visual-row" }, field("Mode of the file", mode), field("Type of the file", type), field("Boolean", bool), field("SELinux mode", policy)), output);
      draw();
    },
  };

  document.querySelectorAll("[data-visual]").forEach((box) => {
    const build = MODELS[box.dataset.visual];
    if (build) build(JSON.parse(box.querySelector("script").textContent), box.querySelector(".visual-stage"));
    box.querySelectorAll(".flow-step[aria-pressed]").forEach((step, _, all) => step.addEventListener("click", () => {
      all.forEach((s) => s.setAttribute("aria-pressed", String(s === step)));
    }));
  });
  window.academyModel = { runPipeline };  // for the tests
})();
