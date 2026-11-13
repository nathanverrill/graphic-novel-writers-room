/* The one navigation bar, on every page: the book's lifecycle as four stages -
 * Imagine, Write, Draw, Ship - plus the campaign you are in, where it stands,
 * and a Backstage menu for everything that is setup rather than storytelling.
 *
 * Injected above each page's own header; no framework, include with defer. */

(function () {
  const WITH_P = ["/", "/ai", "/story", "/preproduction", "/production", "/renders", "/letter", "/voices", "/evals"];
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const params = new URLSearchParams(location.search);
  // the campaign is chosen once, on the front page; arriving with ?p= makes it stick
  let slug = params.get("p") || localStorage.getItem("wr.campaign") || "";
  if (params.get("p")) localStorage.setItem("wr.campaign", slug);

  // a campaign page reached without ?p= gets the chosen campaign put in its URL,
  // so what the page shows is always the context the bar names
  if (slug && !params.get("p") && WITH_P.includes(location.pathname) && location.pathname !== "/") {
    params.set("p", slug);
    location.replace(`${location.pathname}?${params}`);
    return;
  }

  const href = (path) => (WITH_P.includes(path) && slug ? `${path}?p=${encodeURIComponent(slug)}` : path);

  // which page of the production app serves each phase
  const PHASE_PAGE = {
    intake: "/preproduction", development: "/production", drafts: "/production",
    audition: "/production", writing: "/production", execution: "/production",
    lettering: "/letter", presscheck: "/production",
  };

  const STAGES = [
    ["Imagine", [["Sprint tools", "/tools"]]],
    ["Write", [["Story desk", "/story"], ["Pre-production", "/preproduction"], ["Production", "/production"]]],
    ["Draw", [["Art department", "/art"], ["Sheets", "/sheets"], ["Renders", "/renders"]]],
    ["Ship", [["Lettering", "/letter"]]],
  ];

  const filesHost = /^(localhost|127\.0\.0\.1)$/.test(location.hostname) ? "" :
    `${location.protocol}//files.${location.host}`;
  const BACKSTAGE = [
    ["The whole room", "/room"], ["One-button screen", "/quick"], ["Voices", "/voices"], ["Check the checker", "/evals"],
    ...(filesHost ? [["Files", filesHost]] : []),
  ];

  const here = location.pathname;
  const stageOf = (p) => STAGES.find(([, items]) => items.some(([, path]) => p === path || p.startsWith(path + "/")))?.[0];
  const current = stageOf(here);

  const menu = (label, items, open) => `
    <details class="wr-menu${open ? " wr-here" : ""}">
      <summary>${label}</summary>
      <div class="wr-drop">${items.map(([name, path]) =>
        `<a href="${href(path)}"${path === here ? ' aria-current="page"' : ""}${path.startsWith("http") ? ' target="_blank" rel="noreferrer"' : ""}>${name}</a>`).join("")}
      </div>
    </details>`;

  const bar = document.createElement("nav");
  bar.className = "wr-nav";
  bar.innerHTML = `
    <a class="wr-brand" href="/">Writers&rsquo; Room</a>
    <span class="wr-stages">
      ${STAGES.map(([name, items], i) =>
        (i ? '<i class="wr-arrow">→</i>' : "") + menu(name, items, name === current)).join("")}
    </span>
    <span class="wr-side">
      <a class="wr-campname${slug ? "" : " none"}" href="/"
         title="switch campaign - back to the front page">${slug ? esc(slug) : "choose a campaign →"}</a>
      <a class="wr-phase" hidden></a>
      ${slug ? `<a class="wr-ai" href="/ai?p=${encodeURIComponent(slug)}">AI Config</a>` : ""}
      ${menu("Backstage", BACKSTAGE)}
    </span>`;
  document.body.prepend(bar);

  // one open menu at a time; any click outside closes them
  bar.addEventListener("toggle", (e) => {
    if (e.target.open) for (const d of bar.querySelectorAll("details[open]")) if (d !== e.target) d.open = false;
  }, true);
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".wr-nav details")) for (const d of bar.querySelectorAll("details[open]")) d.open = false;
  });

  fetch("/api/projects").then((r) => r.json()).then(({ projects }) => {
    if (slug && !(projects || []).includes(slug)) {   // a renamed or deleted campaign
      slug = ""; localStorage.removeItem("wr.campaign");
      const label = bar.querySelector(".wr-campname");
      label.textContent = "choose a campaign →"; label.classList.add("none");
    }
    if (!slug) return;
    keyBanner();
    return fetch(`/api/projects/${encodeURIComponent(slug)}`).then((r) => r.json()).then((p) => {
      if (!p.phase) return;
      const chip = bar.querySelector(".wr-phase");
      chip.textContent = p.phase;
      chip.href = `${PHASE_PAGE[p.phase] || "/production"}?p=${encodeURIComponent(slug)}`;
      chip.title = `${slug} is in ${p.phase} - continue there`;
      chip.hidden = false;
    });
  }).catch(() => {});

  // inside a world, a missing or refused key says so under the bar, with the way to fix it
  function keyBanner() {
    if (here === "/ai") return;
    fetch(`/api/projects/${encodeURIComponent(slug)}/ai`).then((r) => (r.ok ? r.json() : null)).then((ai) => {
      if (!ai || ai.status === "ok") return;
      const b = document.createElement("div");
      b.className = "wr-keybanner";
      b.style.cssText = "background:#fff4e5;color:#7a4b00;border-bottom:1px solid #f0c27a;padding:.45rem 1rem;font-size:.85rem";
      b.innerHTML = `${ai.status === "missing" ? `No API key for ${esc(slug)} yet.` : `${esc(slug)}'s API key isn't working${ai.status_note ? ` (${esc(ai.status_note)})` : ""}.`}
        <a href="/ai?p=${encodeURIComponent(slug)}" style="margin-left:.5rem;font-weight:600">Set key</a>`;
      bar.after(b);
    }).catch(() => {});
  }
})();
