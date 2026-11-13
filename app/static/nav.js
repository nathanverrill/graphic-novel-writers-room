/* The one navigation bar, on every page (docs/plans/world-builder.md, "Navigation"):
 *
 *   World Builder   [world ▾]   Agents   Tools                 sam · editor  Sign out
 *   Overview  Bible  Comic  Backstage  AI Config          where it stands, from /status
 *   ⚠ No working API key for this world.  [Set key]       only inside a world
 *
 * The world comes from the page's URL (/worlds/<w>/..., or ?p= on a backstage page). The
 * status line is GET /api/worlds/<w>/status, the one source every screen's numbers come from.
 * Who is signed in is GET /api/me (app/auth.py): AI Config shows for admins only.
 * Include with defer; no framework. */

(function () {
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const enc = encodeURIComponent;
  if (!document.querySelector('link[href="/static/nav.css"]')) {
    const css = document.createElement("link");
    css.rel = "stylesheet"; css.href = "/static/nav.css";
    document.head.append(css);
  }
  const params = new URLSearchParams(location.search);
  const here = location.pathname;
  const inPath = here.match(/^\/worlds\/([a-z0-9][a-z0-9_-]*)(\/[a-z]+)?\/?$/);
  // backstage pages take the world as ?p= (and keep it in localStorage, as they always have)
  let world = window.WORLD || (inPath && inPath[1]) || params.get("p") || "";
  if (world) { try { localStorage.setItem("wr.campaign", world); } catch {} }
  const tab = inPath ? (inPath[2] || "") : "";

  const BACKSTAGE_PAGES = ["/preproduction", "/production", "/letter", "/renders", "/voices", "/evals", "/room"];
  const TABS = [["", "Overview"], ["/bible", "Bible"], ["/comic", "Comic"], ["/backstage", "Backstage"], ["/ai", "AI Config"]];
  const currentTab = inPath ? tab : here === "/story" ? "/bible" : BACKSTAGE_PAGES.includes(here) ? "/backstage" : null;
  const cur = (on) => (on ? ' aria-current="page"' : "");

  const bar = document.createElement("nav");
  bar.className = "wr-nav";
  bar.innerHTML = `
    <a class="wr-brand" href="/"${cur(here === "/")}>World Builder</a>
    <select class="wr-world" aria-label="World"><option value="">${world ? esc(world) : "Choose a world"}</option></select>
    <a href="/agents"${cur(here === "/agents")}>Agents</a>
    <a href="/tools"${cur(here === "/tools")}>Tools</a>
    <span class="wr-me"></span>`;
  document.body.prepend(bar);
  const me = fetch("/api/me").then((r) => (r.ok ? r.json() : null)).catch(() => null);
  me.then((m) => {
    if (!m || !m.auth) return;
    bar.querySelector(".wr-me").innerHTML =
      `${esc(m.user)} · ${esc(m.role)} <a href="/oauth2/sign_out?rd=${enc(location.origin + "/")}">Sign out</a>`;
  });
  const pick = bar.querySelector(".wr-world");
  pick.onchange = () => {
    if (pick.value) location.href = `/worlds/${enc(pick.value)}${currentTab && currentTab !== "/backstage" ? currentTab : ""}`;
  };

  Promise.all([fetch("/api/projects").then((r) => r.json()), me]).then(([{ projects }, m]) => {
    const admin = !m || m.role === "admin";
    projects = projects || [];
    if (world && !projects.includes(world)) world = "";
    pick.innerHTML = (world ? "" : `<option value="">Choose a world</option>`) +
      projects.map((p) => `<option value="${esc(p)}"${p === world ? " selected" : ""}>${esc(p)}</option>`).join("");
    if (!world || currentTab === null) return;
    const tabs = document.createElement("div");
    tabs.className = "wr-tabs";
    tabs.innerHTML = TABS.filter(([t]) => admin || t !== "/ai").map(([t, name]) => `<a href="/worlds/${enc(world)}${t}"${cur(t === currentTab)}>${name}</a>`).join("")
      + `<span class="wr-status"></span>`;
    bar.after(tabs);
    status(tabs.querySelector(".wr-status"), tabs, admin);
  }).catch(() => {});

  const money = (n) => `$${(n || 0).toFixed(2)}`;
  function status(el, tabs, admin) {
    fetch(`/api/worlds/${enc(world)}/status`).then((r) => (r.ok ? r.json() : null)).then((s) => {
      if (!s) return;
      const p = s.pages || {};
      el.innerHTML = [s.running ? "<b>working</b>" : s.phase ? esc(s.phase) : "",
        p.total ? `${p.drawn}/${p.total} drawn · ${p.approved} approved` : "",
        `<b>${money(s.spent?.total)}</b> spent`].filter(Boolean).join(" · ");
      el.title = `Writing ${money(s.spent?.writing)} · drawing ${money(s.spent?.drawing)} · other ${money(s.spent?.other)}`;
      window.dispatchEvent(new CustomEvent("wr:status", { detail: s }));
      if (s.key !== "ok" && currentTab !== "/ai") {
        const b = document.createElement("div");
        b.className = "wr-banner";
        b.innerHTML = `${s.key === "missing" ? `No API key for ${esc(s.name)} yet.` : `${esc(s.name)}'s API key isn't working.`}
          ${admin ? `<a href="/worlds/${enc(world)}/ai">Set key</a>` : "Ask an admin to set one."}`;
        tabs.after(b);
      }
    }).catch(() => {});
  }
})();
