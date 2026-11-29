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
    // items to buy locally are listed in the cart section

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
      const KEYS = ["plates", "needed", "buffer", "in_store", "packs", "cost"];
      $("#chain").innerHTML = steps.map(([op, v, l], i) =>
        `<div class="step${i === steps.length - 1 ? " result" : ""}"><span class="op" aria-hidden="true">${op}</span><span class="val${first ? "" : " flash"}">${v}</span><span class="lbl">${l}</span><button class="math-btn" type="button" data-explain="${KEYS[i]}"><svg aria-hidden="true"><use href="#i-info"/></svg>Source</button></div>`).join("");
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
      <li><button class="row" type="button" data-site="${s.id}" aria-label="Open ${s.id} ${esc(s.name)} in the calculator and the cart"><span class="nm" title="${esc(s.name)}">${s.id} · ${esc(s.name)}<span class="meta">${esc(s.city)} · ${esc(s.segment)} · ${nf0.format(s.pax)} people · ${s.lines} products</span></span>
      <span class="bar-cell"><span class="bar" style="display:block;width:${((s.value / max) * 100).toFixed(1)}%"></span></span>
      <span class="v">${inr(s.value)}</span><span class="go" aria-hidden="true">→</span></button></li>`).join("");
  })();

  // ------------------------------------------------------------ impact
  (function impact() {
    const f = { sites: $("#i-sites"), orders: $("#i-orders"), manual: $("#i-manual"), tool: $("#i-tool") };
    const chips = $$("#impact .chip");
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

  // ------------------------------------------------------------ cart
  const cartApi = (function cart() {
    const sel = $("#cart-site"), body = $("#cart-rows"), more = $("#cart-more"), reset = $("#cart-reset");
    fillSiteSelect(sel, validSite(params.get("cart"), "S01"));
    let draft = [], packs = {}, showAll = false;
    const SUP_SHORT = { "Hyperpure": "Hyperpure", "Blinkit": "Blinkit", "Zepto": "Zepto", "Swiggy Instamart": "Instamart" };
    const supLinks = (term) => Object.entries(D.suppliers).map(([name, tpl]) =>
      `<a href="${esc(tpl.replace("{q}", encodeURIComponent(term).replace(/%20/g, "+")))}" target="_blank" rel="noopener noreferrer" aria-label="Search ${esc(name)} for ${esc(term)} (opens in a new tab)">${SUP_SHORT[name] || esc(name)}<svg aria-hidden="true"><use href="#i-ext"/></svg></a>`).join("");

    const load = () => {
      draft = [...(D.lines[sel.value] || [])].sort((a, b) => a.cat.localeCompare(b.cat) || a.sku.localeCompare(b.sku));
      packs = Object.fromEntries(draft.map((l) => [l.id, l.packs]));
      render();
    };
    const totals = () => {
      const t = draft.reduce((acc, l) => { const n = packs[l.id] || 0; acc.n += n ? 1 : 0; acc.p += n; acc.v += n * l.price; return acc; }, { n: 0, p: 0, v: 0 });
      $("#cart-n").textContent = nf0.format(t.n);
      $("#cart-packs").textContent = nf0.format(t.p);
      $("#cart-total").textContent = inrFull.format(t.v);
      reset.hidden = !draft.some((l) => (packs[l.id] || 0) !== l.packs);
      return t;
    };
    const render = () => {
      const rows = showAll ? draft : draft.slice(0, 10);
      body.innerHTML = rows.map((l) => {
        const n = packs[l.id] || 0;
        return `<tr data-id="${esc(l.id)}">
          <td>${esc(l.sku)}<span class="cat">${esc(l.cat)} · for ${esc(l.chef)}</span></td>
          <td class="num">${esc(l.packLabel)}</td>
          <td><span class="stepper${n !== l.packs ? " edited" : ""}"><button type="button" data-d="-1" aria-label="One pack fewer of ${esc(l.sku)}">−</button><input type="number" min="0" max="9999" inputmode="numeric" value="${n}" aria-label="Packs of ${esc(l.sku)}" name="packs-${esc(l.id)}" autocomplete="off"><button type="button" data-d="1" aria-label="One pack more of ${esc(l.sku)}">+</button></span></td>
          <td class="r num">${inrFull.format(l.price)}</td>
          <td class="r num" data-total>${inrFull.format(n * l.price)}</td>
          <td><div class="sup">${supLinks(l.search)}</div></td></tr>`;
      }).join("");
      more.textContent = showAll ? "Show Fewer Lines" : `Show All ${draft.length} Lines`;
      more.hidden = draft.length <= 10;
      totals();
    };
    const setPacks = (tr, n) => {
      const l = draft.find((x) => x.id === tr.dataset.id);
      n = Math.max(0, Math.min(9999, Math.round(Number(n) || 0)));
      packs[l.id] = n;
      $("input", tr).value = n;
      $("[data-total]", tr).textContent = inrFull.format(n * l.price);
      $(".stepper", tr).classList.toggle("edited", n !== l.packs);
      totals();
    };
    body.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-d]");
      if (!b) return;
      const tr = b.closest("tr");
      setPacks(tr, (packs[tr.dataset.id] || 0) + Number(b.dataset.d));
    });
    body.addEventListener("change", (e) => { if (e.target.matches("input")) setPacks(e.target.closest("tr"), e.target.value); });
    sel.addEventListener("change", () => { setParams({ cart: sel.value }); load(); });
    more.addEventListener("click", () => { showAll = !showAll; render(); });
    reset.addEventListener("click", () => { packs = Object.fromEntries(draft.map((l) => [l.id, l.packs])); render(); });

    const csvCell = (v) => (/[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
    $("#cart-csv").addEventListener("click", () => {
      const rows = [["SKU Code", "Product Name", "Pack", "Quantity", "Unit Price (INR)", "Line Total (INR)"]];
      draft.forEach((l) => { const n = packs[l.id] || 0; if (n) rows.push([l.id, l.sku, l.packLabel, n, l.price, n * l.price]); });
      const blob = new Blob([rows.map((r) => r.map(csvCell).join(",")).join("\n")], { type: "text/csv" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `cart_${sel.value}_${D.delivery}.csv`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    });
    $("#cart-wa").addEventListener("click", async (e) => {
      const site = D.sites.find((s) => s.id === sel.value);
      const byCat = {};
      draft.forEach((l) => { const n = packs[l.id] || 0; if (n) (byCat[l.cat] ||= []).push(`• ${l.sku} × ${n}`); });
      const t = totals();
      const text = [`*Indent – ${site.name}*`, `Delivery: ${dateShort.format(toDate(D.delivery))}`, "",
        ...Object.entries(byCat).flatMap(([c, ls]) => [`_${c}_`, ...ls, ""]), `*Total: ${inrFull.format(t.v)}* | ${t.n} items`].join("\n");
      const btn = e.currentTarget;
      try { await navigator.clipboard.writeText(text); btn.textContent = "Copied"; } catch { btn.textContent = "Copy Blocked by Browser"; }
      setTimeout(() => (btn.textContent = "Copy WhatsApp Text"), 2000);
    });
    load();
    return { show(id) { sel.value = id; setParams({ cart: id }); load(); } };
  })();

  // ------------------------------------------------------------ trial basket + bucket toggle
  (function trialBasket() {
    const T = D.trial;
    if (!T) return;
    const people = $("#tb-people"), body = $("#tb-rows"), reset = $("#tb-reset");
    const items = [...T.items];
    let packs = {}, draft = {};
    const checked = dateLong.format(toDate(T.checked));
    $("#tb-loc").textContent = T.location;
    $("#tb-note").textContent = `For the menu of ${dateShort.format(toDate(T.day))}`;
    $("#tb-fine").textContent = `Products and prices from ${T.platform}, ${T.location}, checked ${checked}. Prices change through the day. Nothing here places an order: you review and pay in the ${T.platform} app.`;

    const compute = () => {
      const n = Math.max(5, Math.min(300, Math.round(Number(people.value) || 20)));
      draft = Object.fromEntries(items.map((i) => [i.id, i.pp > 0 ? Math.max(1, Math.ceil(Math.round((i.pp * n / i.size) * 1e6) / 1e6)) : 0]));
      packs = { ...draft };
      render();
    };
    const totals = () => {
      let n = 0, total = 0, bulk = 0;
      items.forEach((i) => { const p = packs[i.id] || 0; if (!p) return; n++; total += p * i.price; bulk += p * i.size * i.bulk / 1000; });
      const prem = bulk ? total / bulk - 1 : 0;
      $("#tb-n").textContent = nf0.format(n);
      $("#tb-total").textContent = inrFull.format(total);
      $("#tb-total2").textContent = inrFull.format(total);
      $("#tb-prem").textContent = `+${Math.round(prem * 100)}%`;
      reset.hidden = !items.some((i) => (packs[i.id] || 0) !== draft[i.id]);
      return { n, total };
    };
    const render = () => {
      const sorted = [...items].sort((a, b) => (packs[b.id] || 0) - (packs[a.id] || 0) || a.name.localeCompare(b.name));
      body.innerHTML = sorted.map((i) => {
        const p = packs[i.id] || 0;
        const prem = i.bulk ? Math.round((i.qc / i.bulk - 1) * 100) : 0;
        return `<tr data-id="${esc(i.id)}">
          <td>${esc(i.name)}<span class="cat">Used in ${esc(i.dishes)}<span class="prem" title="Price per kg or litre against the bulk catalogue">+${prem}% vs bulk</span></span></td>
          <td class="num">${esc(i.pack)}</td>
          <td><span class="stepper${p !== draft[i.id] ? " edited" : ""}"><button type="button" data-d="-1" aria-label="One pack fewer of ${esc(i.name)}">−</button><input type="number" min="0" max="99" inputmode="numeric" value="${p}" aria-label="Packs of ${esc(i.name)}" name="tb-${esc(i.id)}" autocomplete="off"><button type="button" data-d="1" aria-label="One pack more of ${esc(i.name)}">+</button></span></td>
          <td class="r num">${inrFull.format(i.price)}</td>
          <td class="r num" data-total>${inrFull.format(p * i.price)}</td>
          <td><a class="buy-link" href="${esc(i.url)}" target="_blank" rel="noopener noreferrer" aria-label="Open ${esc(i.name)} on ${esc(T.platform)} (opens in a new tab)">Open<svg aria-hidden="true"><use href="#i-ext"/></svg></a></td></tr>`;
      }).join("");
      totals();
    };
    const setPacks = (tr, v) => {
      const id = tr.dataset.id, i = items.find((x) => x.id === id);
      const p = Math.max(0, Math.min(99, Math.round(Number(v) || 0)));
      packs[id] = p;
      $("input", tr).value = p;
      $("[data-total]", tr).textContent = inrFull.format(p * i.price);
      $(".stepper", tr).classList.toggle("edited", p !== draft[id]);
      totals();
    };
    body.addEventListener("click", (e) => { const b = e.target.closest("button[data-d]"); if (b) { const tr = b.closest("tr"); setPacks(tr, (packs[tr.dataset.id] || 0) + Number(b.dataset.d)); } });
    body.addEventListener("change", (e) => { if (e.target.matches("input")) setPacks(e.target.closest("tr"), e.target.value); });
    $$("[data-tbd]").forEach((b) => b.addEventListener("click", () => { people.value = Math.max(5, Math.min(300, (Number(people.value) || 20) + Number(b.dataset.tbd))); compute(); setParams({ people: people.value }); }));
    people.addEventListener("change", () => { compute(); setParams({ people: people.value }); });
    reset.addEventListener("click", () => { packs = { ...draft }; render(); });

    const lines = () => items.filter((i) => packs[i.id]);
    $("#tb-copy").addEventListener("click", async (e) => {
      const t = totals();
      const text = [`*Trial basket – ${people.value} people, ${dateShort.format(toDate(T.day))}*`, "",
        ...lines().map((i) => `• ${packs[i.id]} × ${i.name}  (${inrFull.format(packs[i.id] * i.price)})`), "",
        `*Total: ${inrFull.format(t.total)}* | ${t.n} items`].join("\n");
      const btn = e.currentTarget;
      try { await navigator.clipboard.writeText(text); btn.textContent = "Copied"; } catch { btn.textContent = "Copy Blocked by Browser"; }
      setTimeout(() => (btn.textContent = "Copy Checklist"), 2000);
    });
    $("#tb-csv").addEventListener("click", () => {
      const cell = (v) => (/[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
      const rows = [["Product", "Pack", "Packs", "Price (INR)", "Total (INR)", "Link"],
        ...lines().map((i) => [i.name, i.pack, packs[i.id], i.price, packs[i.id] * i.price, i.url])];
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([rows.map((r) => r.map(cell).join(",")).join("\n")], { type: "text/csv" }));
      a.download = `trial_basket_${people.value}p_${T.day}.csv`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    });

    // bucket toggle
    const show = (which) => {
      $$("[data-bucket]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.bucket === which)));
      $("#bucket-bulk").hidden = which !== "bulk";
      $("#bucket-trial").hidden = which !== "trial";
      $$("#bucket-bulk, #bucket-trial").forEach((el) => el.classList.add("in"));
      setParams({ bucket: which === "trial" ? "trial" : null });
    };
    $$("[data-bucket]").forEach((b) => b.addEventListener("click", () => show(b.dataset.bucket)));
    const pq = Number(params.get("people"));
    if (pq >= 5 && pq <= 300) people.value = pq;
    compute();
    show(params.get("bucket") === "trial" ? "trial" : "bulk");
  })();

  // ------------------------------------------------------------ POS day replay
  (function replay() {
    const P = D.pos;
    const site = D.sites.find((s) => s.id === P.site);
    $("#rp-title").textContent = `${P.site} · ${site.name.replace(" - ", " · ")}`;
    $("#rp-sub").textContent = `${dateLong.format(toDate(P.date))} · simulated Petpooja feed · ${nf0.format(P.bills)} bills`;
    $("#rp-fc").textContent = `forecast ${nf0.format(P.forecast)}`;
    const covTotal = Object.values(P.meals).flat().reduce((a, b) => a + b, 0);
    $("#rp-covers-of").textContent = `of ${nf0.format(covTotal)} today`;
    $("#rp-sample").innerHTML = P.sample.map((r) => `<tr><td class="num">${esc(r[0])}</td><td class="num">${esc(r[1])}</td><td>${esc(r[2])}</td><td>${esc(r[3])}</td><td class="r num">${r[4]}</td><td class="r num">${inrFull.format(r[5])}</td></tr>`).join("");

    const n = P.times.length, W = 720, H = 240, pad = { l: 34, r: 6, t: 8, b: 24 };
    const stack = P.times.map((_, i) => ["Breakfast", "Lunch", "Snacks"].map((m) => (P.meals[m] || [])[i] || 0));
    const maxBar = Math.max(...stack.map((s) => s.reduce((a, b) => a + b, 0)));
    const top = Math.ceil(maxBar / 50) * 50 || 50;
    const bw = (W - pad.l - pad.r) / n;
    const y = (v) => pad.t + (1 - v / top) * (H - pad.t - pad.b);
    const svg = $("#rp-chart");
    let base = "";
    for (let v = 0; v <= top; v += top / 2) base += `<line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${pad.l - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
    P.times.forEach((t, i) => { if (t.endsWith(":00") && i % 8 === 4) base += `<text x="${pad.l + i * bw + bw / 2}" y="${H - 6}" text-anchor="middle">${t}</text>`; });
    const cls = ["b", "l", "s"];

    const stockEl = $("#rp-stock");
    stockEl.innerHTML = P.stock.map((s) => `<li><span class="nm" title="${esc(s.sku)}">${esc(s.sku)}</span><span class="q" data-q></span><span class="track"><span class="fill" data-f></span></span></li>`).join("");
    const stockRows = $$("li", stockEl);

    let idx = -1, playing = false, timer = null, speed = 3;
    const draw = () => {
      let bars = "";
      for (let i = 0; i <= idx; i++) {
        let acc = 0;
        stack[i].forEach((v, k) => { if (!v) return; bars += `<rect class="${cls[k]}" x="${(pad.l + i * bw + 1).toFixed(1)}" width="${(bw - 2).toFixed(1)}" y="${y(acc + v).toFixed(1)}" height="${(y(acc) - y(acc + v)).toFixed(1)}" rx="1.5"/>`; acc += v; });
      }
      svg.innerHTML = `<desc id="rp-chart-desc">Covers per 15 minutes through the day, by meal.</desc>${base}${bars}`;
      const upto = (arr) => arr.slice(0, idx + 1).reduce((a, b) => a + b, 0);
      const cov = idx < 0 ? 0 : stack.slice(0, idx + 1).flat().reduce((a, b) => a + b, 0);
      const byMeal = ["Breakfast", "Lunch", "Snacks"].map((m) => upto(P.meals[m] || []));
      const takeEst = [byMeal[0] / 0.45, byMeal[1] / 1.0, byMeal[2] / 0.55];
      const paxEst = byMeal[2] > 0 ? Math.round(byMeal[1]) : Math.round(Math.max(0, ...takeEst));
      const clock = idx < 0 ? "07:00" : P.times[Math.min(n - 1, idx + 1)] || "18:30";
      $("#rp-clock").textContent = idx >= n - 1 ? "18:30" : clock;
      $("#rp-covers").textContent = nf0.format(cov);
      $("#rp-items").textContent = nf0.format(upto(P.items));
      $("#rp-sales").textContent = inrFull.format(upto(P.revenue));
      $("#rp-pax").textContent = nf0.format(paxEst);
      $("#rp-state").textContent = idx < 0 ? "Before service" : idx >= n - 1 ? "Day over" : playing ? "Live" : "Paused";
      P.stock.forEach((s, k) => {
        const used = idx < 0 ? 0 : s.used[Math.min(idx, s.used.length - 1)];
        const left = Math.max(0, s.opening - used);
        const share = s.opening ? left / s.opening : 0;
        $("[data-q]", stockRows[k]).textContent = `${qty(left, s.unit)} left of ${qty(s.opening, s.unit)}`;
        const f = $("[data-f]", stockRows[k]);
        f.style.transform = `scaleX(${share.toFixed(3)})`;
        f.classList.toggle("low", share < 0.2);
      });
      const done = idx >= n - 1;
      $("#rp-close").hidden = !done;
      if (done) $("#rp-close-text").textContent = `${nf0.format(P.actual)} people recorded against a forecast of ${nf0.format(P.forecast)}, and what was used comes off the stock sheet. Tomorrow’s forecast and order both start from these numbers.`;
    };
    const btn = $("#rp-play");
    const setBtn = () => {
      $("use", btn).setAttribute("href", playing ? "#i-pause" : "#i-play");
      $("span", btn).textContent = playing ? "Pause" : idx >= n - 1 ? "Replay the Day" : idx < 0 ? "Play the Day" : "Resume";
    };
    const tick = () => {
      if (idx >= n - 1) { stop(); return; }
      idx++; draw();
    };
    const start = () => {
      if (idx >= n - 1) idx = -1;
      playing = true; setBtn();
      clearInterval(timer);
      timer = setInterval(tick, 900 / speed);
    };
    const stop = () => { playing = false; clearInterval(timer); setBtn(); draw(); };
    btn.addEventListener("click", () => (playing ? stop() : start()));
    $("#rp-restart").addEventListener("click", () => { idx = -1; stop(); });
    $$("#replay [data-speed]").forEach((c) => c.addEventListener("click", () => {
      speed = Number(c.dataset.speed);
      $$("#replay [data-speed]").forEach((x) => x.setAttribute("aria-pressed", String(x === c)));
      if (playing) start();
    }));
    if (reduceMotion) { idx = n - 1; }
    draw(); setBtn();
  })();

  // ------------------------------------------------------------ sheets
  const sheetApi = (function sheetsView() {
    const pills = $("#sheet-pills");
    pills.innerHTML = D.sheets.map((s, i) => `<button class="chip" type="button" data-sheet="${s.key}" aria-pressed="${i === 0}">${esc(s.title)}</button>`).join("");
    const show = (key) => {
      const s = D.sheets.find((x) => x.key === key) || D.sheets[0];
      $$("button", pills).forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.sheet === s.key)));
      $("#sh-title").textContent = s.title;
      $("#sh-drives").textContent = s.drives;
      $("#sh-size").textContent = `${nf0.format(s.rows)} rows · ${s.columns.length} columns`;
      $("#sh-head").innerHTML = `<tr>${s.columns.map((c) => `<th scope="col">${esc(c)}</th>`).join("")}</tr>`;
      $("#sh-body").innerHTML = s.head.map((r) => `<tr>${r.map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`).join("");
      $("#sh-file").textContent = `First 5 of ${nf0.format(s.rows)} rows from data/${s.file}. In the app, edit it on the Data sheets page.`;
    };
    pills.addEventListener("click", (e) => { const b = e.target.closest("[data-sheet]"); if (b) show(b.dataset.sheet); });
    show("stock");
    return { show };
  })();

  // ------------------------------------------------------------ show the math drawer
  (function explain() {
    const dlg = $("#explain");
    if (!dlg.showModal) return;
    const ANCHOR = { headcount: "#forecast", orders: "#math", cart: "#cart", pos: "#loop", matching: "#matching",
                     data: "#sheets", impact: "#impact", overview: "#top", kitchens: "#kitchens" };
    const APP = { headcount: "Headcount", orders: "Kitchen order", cart: "Cart & checkout", pos: "POS live feed",
                  matching: "Name matching", data: "Data sheets", impact: "Time saved", overview: "Overview", kitchens: "All kitchens" };
    const valueFor = (btn) => {
      if (btn.dataset.from) return $(btn.dataset.from).textContent.trim();
      if (btn.classList.contains("count")) return btn.textContent.trim();
      const box = btn.closest(".stat, .step, .rs, .cart-sum, .impact-out, .hint-line, .clock-box");
      const v = box && $(".stat-value, .val, strong.num, .num", box);
      if (btn.closest(".hint-line")) return $("#k-total").textContent;
      return v ? v.textContent.trim() : "";
    };
    let opener = null;
    document.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-explain]");
      if (!btn) return;
      const ex = D.explain[btn.dataset.explain];
      if (!ex) return;
      opener = btn;
      $("#ex-title").textContent = ex.title;
      $("#ex-value").textContent = valueFor(btn);
      $("#ex-what").textContent = ex.what;
      $("#ex-formula").textContent = ex.formula;
      $("#ex-src-wrap").hidden = !ex.sources.length;
      $("#ex-sources").innerHTML = ex.sources.map((k) => `<button type="button" data-goto-sheet="${k}"><svg aria-hidden="true"><use href="#i-sheet"/></svg>${esc(D.sheetTitles[k])}</button>`).join("");
      const see = $("#ex-see");
      see.href = ANCHOR[ex.page] || "#math";
      see.hidden = btn.closest(ANCHOR[ex.page]) !== null;
      $("#ex-app").textContent = `In the app, change it on the ${APP[ex.page] || "Overview"} page.`;
      dlg.showModal();
    });
    const close = () => { dlg.close(); };
    $("#ex-close").addEventListener("click", close);
    dlg.addEventListener("click", (e) => { if (e.target === dlg) close(); });
    dlg.addEventListener("close", () => { if (opener && document.contains(opener)) opener.focus({ preventScroll: true }); });
    $("#ex-see").addEventListener("click", () => close());
    $("#ex-sources").addEventListener("click", (e) => {
      const b = e.target.closest("[data-goto-sheet]");
      if (!b) return;
      sheetApi.show(b.dataset.gotoSheet);
      close();
      $("#sheets").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" });
    });
  })();

  // kitchens list: open a kitchen in the calculator and the cart
  $("#kitchen-list").addEventListener("click", (e) => {
    const b = e.target.closest("[data-site]");
    if (!b) return;
    const s = $("#c-site");
    s.value = b.dataset.site;
    s.dispatchEvent(new Event("change"));
    cartApi.show(b.dataset.site);
    $("#math").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" });
  });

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
