(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const listView = $("#list-view");
  const detailView = $("#detail-view");
  const state = { bills: [], closeness: "すべて", category: "すべて" };
  const CLOSENESS = ["すべて", "身近", "一部の人に関係", "制度の内側"];

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function fmtDate(iso) {
    if (!iso) return "";
    const [y, m, d] = iso.split("-").map(Number);
    return `${y}年${m}月${d}日`;
  }

  function voteText(b) {
    if (b.attitude === "全会一致") return { text: "全会一致で可決", split: false };
    if (b.against && b.against.length) return { text: `反対: ${b.against.join("、")}`, split: true };
    return { text: b.attitude ? `衆議院: ${b.attitude}` : "", split: false };
  }

  function chip(label, pressed, onClick) {
    const el = document.createElement("button");
    el.type = "button";
    el.className = "chip";
    el.textContent = label;
    el.setAttribute("aria-pressed", String(pressed));
    el.addEventListener("click", onClick);
    return el;
  }

  function renderFilters() {
    const cc = $("#closeness-chips");
    cc.replaceChildren(...CLOSENESS.map((c) =>
      chip(c === "すべて" ? "すべて" : c, state.closeness === c, () => { state.closeness = c; renderList(); })));
    const cats = ["すべて", ...new Set(state.bills.flatMap((b) => b.categories || []))];
    $("#category-chips").replaceChildren(...cats.map((c) =>
      chip(c === "すべて" ? "分野: すべて" : c, state.category === c, () => { state.category = c; renderList(); })));
  }

  function renderList() {
    renderFilters();
    const shown = state.bills.filter((b) =>
      (state.closeness === "すべて" || b.closeness === state.closeness) &&
      (state.category === "すべて" || (b.categories || []).includes(state.category)));
    const cards = shown.map((b) => {
      const v = voteText(b);
      const li = document.createElement("li");
      li.innerHTML = `
        <a class="card" href="#bill/${esc(b.id)}">
          <div class="meta"><span>${esc(fmtDate(b.enacted))} 成立</span><span>${esc(b.kind)}</span></div>
          <h2>${esc(b.short_title)}</h2>
          <p class="official">${esc(b.title)}</p>
          <p class="one">${esc(b.one_liner)}</p>
          <div class="foot">
            <span class="badge close-${esc(b.closeness)}">${esc(b.closeness)}</span>
            ${(b.categories || []).map((c) => `<span class="badge">${esc(c)}</span>`).join("")}
            <span class="vote ${v.split ? "split" : ""}">${esc(v.text)}</span>
          </div>
        </a>`;
      return li;
    });
    $("#cards").replaceChildren(...cards);
    $("#empty").hidden = shown.length > 0;
  }

  function list(items) {
    return `<ul>${(items || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  }

  function renderDetail(b) {
    const parties = (arr) => arr.length
      ? `<div class="parties">${arr.map((p) => `<span class="party">${esc(p)}</span>`).join("")}</div>`
      : `<span class="muted">なし</span>`;
    const minutes = (b.sources.minutes || []).filter((m) => m.url);
    const steps = [
      b.shu_passed && `<li>${esc(fmtDate(b.shu_passed))} 衆議院で可決</li>`,
      b.san_passed && `<li>${esc(fmtDate(b.san_passed))} 参議院で可決 → <strong>成立</strong></li>`,
      b.promulgated && `<li>${esc(fmtDate(b.promulgated))} 公布（国民に知らされる）</li>`,
    ].filter(Boolean).join("");

    detailView.innerHTML = `
      <button class="back" type="button">← 一覧にもどる</button>
      <header class="detail-head">
        <div class="meta muted">${esc(fmtDate(b.enacted))} 成立 ・ 第${esc(b.session)}回国会 ・ ${esc(b.kind)}（提出: ${esc(b.proposer || "—")}）</div>
        <h1>${esc(b.short_title)}</h1>
        <p class="official">${esc(b.title)}</p>
      </header>
      <p class="lead">${esc(b.one_liner)}</p>

      <section class="section">
        <h2><span class="q">Q</span>何が決まったの？</h2>
        <p>${esc(b.summary)}</p>
      </section>

      <section class="section">
        <h2><span class="q">Q</span>なぜ必要なの？</h2>
        <p>${esc(b.background)}</p>
      </section>

      <section class="section">
        <h2><span class="q">Q</span>何が変わるの？</h2>
        ${list(b.changes)}
      </section>

      <section class="section">
        <h2><span class="q">Q</span>だれに関係あるの？</h2>
        <div class="who">${(b.who_affected || []).map((w) => `<div><strong>${esc(w.who)}</strong>${esc(w.impact)}</div>`).join("")}</div>
      </section>

      <section class="section">
        <h2><span class="q">Q</span>社会はどう変わる？</h2>
        <div class="balance">
          <div class="pro"><h3>期待されていること</h3>${list(b.expected_changes)}</div>
          <div class="con"><h3>心配されていること</h3>${list(b.concerns)}</div>
        </div>
      </section>

      <section class="section">
        <h2><span class="q">Q</span>いつから？</h2>
        <p>${esc(b.effective)}</p>
      </section>

      <section class="section">
        <h2><span class="q">Q</span>どの党が賛成・反対した？</h2>
        <p class="muted">衆議院での採決（${esc(b.attitude || "—")}）</p>
        <div class="votes">
          <div class="row"><span class="label for">賛成</span>${parties(b.for || [])}</div>
          <div class="row"><span class="label against">反対</span>${parties(b.against || [])}</div>
        </div>
      </section>

      ${steps ? `<section class="section"><h2>ここまでの流れ</h2><ol class="timeline">${steps}</ol></section>` : ""}

      ${(b.glossary || []).length ? `
      <section class="section">
        <h2>ことばの説明</h2>
        <dl class="glossary">${b.glossary.map((g) => `<dt>${esc(g.term)}</dt><dd>${esc(g.meaning)}</dd>`).join("")}</dl>
      </section>` : ""}

      <section class="section">
        <h2>元の資料</h2>
        <ul class="sources">
          ${b.sources.keika ? `<li><a href="${esc(b.sources.keika)}" target="_blank" rel="noopener">衆議院：審議の経過</a></li>` : ""}
          ${b.sources.honbun ? `<li><a href="${esc(b.sources.honbun)}" target="_blank" rel="noopener">衆議院：法案の本文</a></li>` : ""}
          ${minutes.map((m) => `<li><a href="${esc(m.url)}" target="_blank" rel="noopener">国会会議録：${esc(m.date)} ${esc(m.house)} ${esc(m.meeting)}（${esc(m.speaker)}・${esc(m.role)}）</a></li>`).join("")}
        </ul>
      </section>

      <p class="ai-note">この解説はAI（Claude）が上の資料をもとに作りました。まちがいや言いすぎがあるかもしれません。正確な内容は元の資料で確かめてください。</p>
      <button class="back" type="button">← 一覧にもどる</button>
    `;
    detailView.querySelectorAll(".back").forEach((el) => el.addEventListener("click", () => { location.hash = ""; }));
  }

  function route() {
    const m = location.hash.match(/^#bill\/(.+)$/);
    const bill = m && state.bills.find((b) => b.id === decodeURIComponent(m[1]));
    if (bill) {
      renderDetail(bill);
      listView.hidden = true;
      detailView.hidden = false;
      document.title = `${bill.short_title} — 法案ナビ`;
      window.scrollTo(0, 0);
    } else {
      detailView.hidden = true;
      listView.hidden = false;
      document.title = "法案ナビ — 国会で決まった法律を、やさしく";
    }
  }

  async function init() {
    try {
      const res = await fetch("data/bills.json", { cache: "no-cache" });
      const data = await res.json();
      state.bills = data.bills;
      const pending = data.pending || [];
      const total = data.bills.length + pending.length;
      const sessions = [...new Set(data.bills.map((b) => b.session))];
      $("#session-heading").textContent = sessions.length === 1
        ? `第${sessions[0]}回国会で成立した法律（${total}本）`
        : `成立した法律（${total}本）`;
      if (pending.length) {
        $("#pending-summary").textContent = `このうち${pending.length}本は解説を準備中です`;
        $("#pending-list").innerHTML = pending.map((p) => {
          const name = p.keika ? `<a href="${esc(p.keika)}" target="_blank" rel="noopener">${esc(p.title)}</a>` : esc(p.title);
          return `<li>${name}<span class="muted">（${esc(fmtDate(p.enacted))} 成立）</span></li>`;
        }).join("");
        $("#pending").hidden = false;
      }
      $("#updated").textContent = `最終更新: ${data.updated}（日本時間）`;
    } catch (e) {
      $("#updated").textContent = "データを読み込めませんでした。";
      console.error(e);
    }
    renderList();
    route();
  }

  window.addEventListener("hashchange", route);
  init();
})();
