(() => {
  "use strict";
  const D = window.SITE_DATA;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ------------------------------------------------------------ formatting
  const nf0 = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
  const nf1 = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 });
  const inrFull = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
  const dateLong = new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long" });
  const dateShort = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short" });
  const dateAxis = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short" });
  const toDate = (s) => new Date(s + "T00:00:00");

  const inr = (x) => {
    if (x >= 1e7) return `₹${(x / 1e7).toFixed(2)} Cr`;
    if (x >= 1e5) return `₹${(x / 1e5).toFixed(2)} lakh`;
    return inrFull.format(x);
  };
  const bigUnit = (u) => ({ g: "kg", ml: "L", pcs: "pcs" }[u] || u);
  const toBig = (q, u) => (u === "g" || u === "ml" ? q / 1000 : q);
  const qty = (q, u) => {
    if (u === "g") return q >= 1000 ? `${nf1.format(q / 1000)} kg` : `${nf0.format(q)} g`;
    if (u === "ml") return q >= 1000 ? `${nf1.format(q / 1000)} L` : `${nf0.format(q)} ml`;
    return `${nf0.format(q)} pcs`;
  };
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const params = new URLSearchParams(location.search);
  const setParams = (obj) => {
    const q = new URLSearchParams(location.search);
    for (const [k, v] of Object.entries(obj)) (v === null || v === "" ? q.delete(k) : q.set(k, v));
    const qs = q.toString();
    history.replaceState(null, "", `${location.pathname}${qs ? "?" + qs : ""}${location.hash}`);
  };
  const validSite = (id, def) => (D.sites.some((s) => s.id === id) ? id : def);

  const siteName = Object.fromEntries(D.sites.map((s) => [s.id, s.name]));
  const fillSiteSelect = (sel, def = "S01") => {
    sel.innerHTML = D.sites.map((s) => `<option value="${s.id}"${s.id === def ? " selected" : ""}>${s.id} · ${esc(s.name)}</option>`).join("");
  };

  // ------------------------------------------------------------ hero
  (function hero() {
    const raw = D.whatsapp.split("\n");
    const html = [];
    let total = "", local = 0, items = 0;
    for (const line of raw) {
      const t = line.trim();
      if (!t) continue;
      if (t.startsWith("*Indent")) continue;
      if (t.startsWith("Delivery:")) { $("#chat-sub").textContent = t.replace("Delivery:", "Delivery").replace(" | ", " · "); continue; }
      if (t.startsWith("*Total")) {
        const m = t.match(/₹([\d,]+).*?(\d+) items/);
        if (m) { total = Number(m[1].replace(/,/g, "")); items = Number(m[2]); }
        continue;
      }
      if (t.startsWith("⚠")) { const m = t.match(/(\d+) item/); if (m) local = Number(m[1]); continue; }
      if (/^_.+_$/.test(t)) { html.push(`<i>${esc(t.slice(1, -1))}</i>`); continue; }
      if (t.startsWith("•")) {
        const m = t.slice(1).trim().match(/^(.*?)\s+(×\s*\d+)\s+\((.*)\)$/);
        if (m) html.push(`<div class="ln"><span>${esc(m[1])} <b>${esc(m[2])}</b></span><span>${esc(m[3].replace(" needed", ""))}</span></div>`);
      }
    }
    $("#bubble").innerHTML = html.join("");
    $("#chat-title").textContent = siteName.S01.replace(" - ", " · ");
    if (total) $("#chat-total").textContent = inrFull.format(total);
    if (items) $("#chat-items").textContent = items;
    $("#chat-local").textContent = `${local} to buy locally`;

    $("#st-lines").textContent = nf0.format(D.totals.lines);
    $("#st-pax").textContent = nf0.format(D.totals.pax);
    $("#st-mape").textContent = D.backtest.model;
    $("#st-naive").textContent = D.backtest.naive;
  })();

  // ------------------------------------------------------------ show the math
  (function calculator() {
    const site = $("#c-site"), sku = $("#c-sku"), pax = $("#c-pax"), paxOut = $("#c-pax-out"), stock = $("#c-stock");
    fillSiteSelect(site, validSite(params.get("kitchen"), "S01"));
    pax.value = Math.max(-30, Math.min(30, Number(params.get("headcount")) || 0));
    let line = null;

    const fillSkus = (prefer) => {
      const rows = D.lines[site.value] || [];
      const sorted = [...rows].sort((a, b) => a.sku.localeCompare(b.sku));
      sku.innerHTML = sorted.map((r) => `<option value="${esc(r.sku)}">${esc(r.sku)}</option>`).join("");
      const pick = sorted.find((r) => r.sku === prefer) || sorted.find((r) => r.sku.startsWith("Onion")) || sorted[0];
      if (pick) sku.value = pick.sku;
      loadLine();
    };
    const loadLine = () => {
      line = (D.lines[site.value] || []).find((r) => r.sku === sku.value);
      if (!line) return;
      $("#c-unit").textContent = bigUnit(line.unit);
      stock.value = +toBig(line.stock, line.unit).toFixed(2);
      stock.step = line.unit === "pcs" ? "1" : "0.5";
      render();
    };

    let first = true;
    const render = () => {
      if (!line) return;
      const h = Number(pax.value) / 100;
      paxOut.textContent = `${h > 0 ? "+" : ""}${Math.round(h * 100)}%`;
      const mult = line.unit === "g" || line.unit === "ml" ? 1000 : 1;
      const st = Math.max(0, Number(stock.value) || 0) * mult;
      const plates = Math.round(line.plates * (1 + h));
      const need = line.need * (1 + h);
      const gross = need * (1 + line.buffer);
      const net = Math.max(0, gross - st);
      const packs = Math.max(0, Math.ceil(net / line.pack - 1e-9));
      const value = packs * line.price;
      const days = line.days;
      const steps = [
        ["", nf0.format(plates), `plates over the next ${days} day${days > 1 ? "s" : ""} use ${esc(line.chef)}`],
        ["×", qty(need, line.unit), "needed, at the recipe’s quantity per plate"],
        ["+", `${Math.round(line.buffer * 100)}%`, `for trimming and spillage, ${qty(gross, line.unit)} in all`],
        ["−", qty(st, line.unit), "already in the store room"],
        ["÷", `${nf0.format(packs)} pack${packs === 1 ? "" : "s"}`, `of ${qty(line.pack, line.unit)}, always rounded up`],
        ["=", inrFull.format(value), packs ? `at ${inrFull.format(line.price)} a pack` : "the store room already covers it"],
      ];
      $("#chain").innerHTML = steps.map(([op, v, l], i) =>
        `<div class="step${i === steps.length - 1 ? " result" : ""}"><span class="op" aria-hidden="true">${op}</span><span class="val${first ? "" : " flash"}">${v}</span><span class="lbl">${l}</span></div>`).join("");
      first = false;
      $("#formula").textContent = `ceil((${nf1.format(toBig(need, line.unit))} × ${1 + line.buffer} − ${nf1.format(toBig(st, line.unit))}) ÷ ${nf1.format(toBig(line.pack, line.unit))}) × ₹${line.price}`;
      setParams({ kitchen: site.value, product: sku.value, headcount: Number(pax.value) || null });
      $("#cover").textContent = `${line.cat} · ${days === 2 ? "fresh order, covers 2 days" : `dry stores, covers ${days} days`}`;
    };

    site.addEventListener("change", () => fillSkus(sku.value));
    sku.addEventListener("change", loadLine);
    pax.addEventListener("input", render);
    stock.addEventListener("input", render);
    fillSkus(params.get("product"));
  })();

  // ------------------------------------------------------------ forecast chart
  (function forecast() {
    const sel = $("#f-site"), svg = $("#chart"), tip = $("#chart-tip"), wrap = $("#chart-wrap");
    fillSiteSelect(sel, validSite(params.get("forecast"), "S03"));
    const W = 720, H = 300, P = { l: 44, r: 12, t: 12, b: 30 };
    const NS = "http://www.w3.org/2000/svg";
    let pts = [];

    const draw = () => {
      const d = D.headcount[sel.value];
      const hist = d.hist.map(([dt, p]) => ({ dt, p }));
      const fc = d.fc.map(([dt, p, a]) => ({ dt, p, a }));
      const n = hist.length + fc.length;
      const max = Math.max(...hist.map((x) => x.p), ...fc.map((x) => Math.max(x.p, x.a)));
      const step = max > 1500 ? 500 : max > 600 ? 250 : 100;
      const top = Math.ceil((max * 1.08) / step) * step;
      const x = (i) => P.l + (i * (W - P.l - P.r)) / (n - 1);
      const y = (v) => P.t + (1 - v / top) * (H - P.t - P.b);
      const path = (arr) => arr.map(([i, v], k) => `${k ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");

      let g = "";
      for (let v = 0; v <= top; v += step) g += `<line class="grid" x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${P.l - 8}" y="${y(v) + 4}" text-anchor="end">${nf0.format(v)}</text>`;
      for (let i = 0; i < n; i += 7) {
        const dt = i < hist.length ? hist[i].dt : fc[i - hist.length].dt;
        g += `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${dateAxis.format(toDate(dt))}</text>`;
      }
      const h0 = hist.length - 1;
      g += `<line class="today" x1="${x(h0)}" x2="${x(h0)}" y1="${P.t}" y2="${H - P.b}"/><text x="${x(h0) + 6}" y="${P.t + 12}">today</text>`;
      g += `<path class="hist" d="${path(hist.map((v, i) => [i, v.p]))}" fill="none" stroke-width="2"/>`;
      g += `<path class="fc" d="${path([[h0, hist[h0].p], ...fc.map((v, i) => [h0 + 1 + i, v.p])])}" fill="none" stroke-width="2.5"/>`;
      g += `<path class="adj" d="${path([[h0, hist[h0].p], ...fc.map((v, i) => [h0 + 1 + i, v.a])])}" fill="none" stroke-width="2.5"/>`;
      fc.forEach((v, i) => { g += `<circle cx="${x(h0 + 1 + i)}" cy="${y(v.a)}" r="3.5" fill="var(--leaf)"/>`; });
      g += `<line id="cursor" x1="0" x2="0" y1="${P.t}" y2="${H - P.b}" stroke="var(--muted)" stroke-width="1" opacity="0"/>`;
      svg.innerHTML = `<desc id="chart-desc">Daily headcount for ${esc(siteName[sel.value])}: last four weeks and the forecast for the next seven days.</desc>` + g;

      pts = [...hist.map((v, i) => ({ i, dt: v.dt, txt: `${nf0.format(v.p)} people` })),
             ...fc.map((v, i) => ({ i: h0 + 1 + i, dt: v.dt, txt: v.a !== v.p ? `forecast ${nf0.format(v.p)} → ${nf0.format(v.a)} with notes` : `forecast ${nf0.format(v.p)}` }))];
      pts.forEach((p) => (p.x = x(p.i)));

      const changed = fc.filter((v) => v.a !== v.p);
      $("#chart-note").textContent = changed.length
        ? `Chef’s notes change ${changed.length} day${changed.length > 1 ? "s" : ""}: ${changed.map((v) => `${dateShort.format(toDate(v.dt))} ${nf0.format(v.p)} → ${nf0.format(v.a)}`).join(", ")}.`
        : `Tomorrow’s forecast: ${nf0.format(fc[0].a)} people. No chef’s notes for this kitchen this week.`;
    };

    const move = (e) => {
      const r = svg.getBoundingClientRect();
      const sx = ((e.clientX - r.left) / r.width) * W;
      let best = pts[0];
      for (const p of pts) if (Math.abs(p.x - sx) < Math.abs(best.x - sx)) best = p;
      const c = $("#cursor", svg);
      c.setAttribute("x1", best.x); c.setAttribute("x2", best.x); c.setAttribute("opacity", ".5");
      tip.textContent = `${dateShort.format(toDate(best.dt))}: ${best.txt}`;
      tip.style.left = `${(best.x / W) * r.width}px`;
      tip.style.top = `${Math.max(24, e.clientY - r.top)}px`;
      tip.style.opacity = 1;
    };
    svg.addEventListener("pointermove", move);
    svg.addEventListener("pointerleave", () => { tip.style.opacity = 0; const c = $("#cursor", svg); if (c) c.setAttribute("opacity", "0"); });
    sel.addEventListener("change", () => { setParams({ forecast: sel.value }); draw(); });
    draw();

    const m = D.backtest.model, nv = D.backtest.naive, mx = Math.max(m, nv) * 1.15;
    $("#b-model").textContent = `${m}%`; $("#b-naive").textContent = `${nv}%`;
    $("#b-model-fill").style.width = `${(m / mx) * 100}%`;
    $("#b-naive-fill").style.width = `${(nv / mx) * 100}%`;
  })();

  // ------------------------------------------------------------ matching
  (function matching() {
    const c = D.matching.counts;
    $$("#cascade .count").forEach((el) => (el.textContent = c[el.dataset.k] || 0));
    const how = { alias: ["Known alias", "tag-ok"], fuzzy: ["Fuzzy spelling", "tag-ok"], llm: ["AI", "tag-ok"], review: ["Needs review", "tag-warn"] };
    $("#match-rows").innerHTML = D.matching.examples.map((e) => `
      <tr><td><span class="chef" translate="no">${esc(e.ing)}</span></td>
      <td>${e.sku ? esc(e.sku) : '<span style="color:var(--muted)">No confident match</span>'}</td>
      <td><span class="tag ${how[e.method][1]}">${how[e.method][0]}</span></td>
      <td class="r num">${e.conf}%</td></tr>`).join("");
  })();

  // ------------------------------------------------------------ all kitchens
  (function kitchens() {
    $("#k-total").textContent = inr(D.totals.value);
    $("#k-date").textContent = dateLong.format(toDate(D.delivery));
    const rows = [...D.sites].sort((a, b) => b.value - a.value);
    const max = rows[0].value;
    $("#kitchen-list").innerHTML = rows.map((s) => `
      <li><span class="nm" title="${esc(s.name)}">${s.id} · ${esc(s.name)}<span class="meta">${esc(s.city)} · ${esc(s.segment)} · ${nf0.format(s.pax)} people</span></span>
      <span class="bar-cell"><span class="bar" style="display:block;width:${((s.value / max) * 100).toFixed(1)}%"></span></span>
      <span class="v">${inr(s.value)}</span></li>`).join("");
  })();

  // ------------------------------------------------------------ impact
  (function impact() {
    const f = { sites: $("#i-sites"), orders: $("#i-orders"), manual: $("#i-manual"), tool: $("#i-tool") };
    const chips = $$(".chip");
    const calc = () => {
      const v = Object.fromEntries(Object.entries(f).map(([k, el]) => [k, Math.max(0, Number(el.value) || 0)]));
      const saved = (v.sites * v.orders * (v.manual - v.tool)) / 60;
      $("#o-week").textContent = nf1.format(saved);
      $("#o-year").textContent = nf0.format(saved * 52);
      $("#o-fte").textContent = nf1.format(saved / 40);
      $("#o-pct").textContent = v.manual ? `${Math.round(((v.manual - v.tool) / v.manual) * 100)}%` : "–";
      chips.forEach((c) => c.setAttribute("aria-pressed", String(Number(c.dataset.sites) === v.sites)));
    };
    Object.values(f).forEach((el) => el.addEventListener("input", calc));
    chips.forEach((c) => c.addEventListener("click", () => { f.sites.value = c.dataset.sites; calc(); }));
    calc();
  })();

  // ------------------------------------------------------------ lightbox
  (function lightbox() {
    const dlg = $("#lightbox"), img = $("#lb-img"), cap = $("#lb-cap");
    if (!dlg.showModal) return;
    $$("#gallery button").forEach((b) => b.addEventListener("click", () => {
      const thumb = $("img", b);
      img.src = b.dataset.full; img.alt = thumb.alt;
      cap.textContent = $("figcaption", b.parentElement).firstChild.textContent;
      dlg.showModal();
    }));
    $("#lb-close").addEventListener("click", () => dlg.close());
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
  })();

  // ------------------------------------------------------------ copy commands
  $("#copy").addEventListener("click", async (e) => {
    const text = $("#cmds").innerText.split("\n").filter((l) => l.startsWith("$ ")).map((l) => l.slice(2)).join("\n");
    try { await navigator.clipboard.writeText(text); e.target.textContent = "Copied"; }
    catch { e.target.textContent = "Select and copy"; }
    setTimeout(() => (e.target.textContent = "Copy"), 2000);
  });

  // ------------------------------------------------------------ theme
  const syncThemeColor = () => {
    const t = document.documentElement.dataset.theme;
    const light = $("#tc-light"), dark = $("#tc-dark");
    if (!t) { light.media = "(prefers-color-scheme: light)"; dark.media = "(prefers-color-scheme: dark)"; return; }
    (t === "dark" ? dark : light).media = "all";
    (t === "dark" ? light : dark).media = "not all";
  };
  syncThemeColor();
  $("#theme").addEventListener("click", () => {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    syncThemeColor();
    try { localStorage.setItem("theme", root.dataset.theme); } catch (err) { /* storage unavailable */ }
  });

  // ------------------------------------------------------------ header, nav, reveal
  const head = $(".site-head");
  const onScroll = () => head.classList.toggle("scrolled", scrollY > 8);
  addEventListener("scroll", onScroll, { passive: true }); onScroll();

  const navLinks = $$(".nav a");
  if ("IntersectionObserver" in window) {
    const so = new IntersectionObserver((entries) => {
      entries.forEach((en) => {
        if (!en.isIntersecting) return;
        navLinks.forEach((a) => a.setAttribute("aria-current", String(a.getAttribute("href") === `#${en.target.id}`)));
      });
    }, { rootMargin: "-45% 0px -50% 0px" });
    $$("main section[id]").forEach((s) => so.observe(s));

    if (!reduceMotion) {
      const ro = new IntersectionObserver((entries) => entries.forEach((en) => {
        if (en.isIntersecting) { en.target.classList.add("in"); ro.unobserve(en.target); }
      }), { rootMargin: "0px 0px -8% 0px" });
      $$(".reveal").forEach((el, i) => { el.style.transitionDelay = `${(i % 4) * 60}ms`; ro.observe(el); });
    } else $$(".reveal").forEach((el) => el.classList.add("in"));
  } else $$(".reveal").forEach((el) => el.classList.add("in"));
})();
