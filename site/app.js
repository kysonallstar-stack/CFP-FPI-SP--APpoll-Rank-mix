// CFB Blend front end. Loads data.json once, then renders views from the URL hash:
// #games (home), #rankings, #playoff, #surprises, #whatif, #about, #team/<id>
"use strict";

const state = { data: null, byId: new Map(), sort: { key: "rank", asc: true } };
const $ = (sel) => document.querySelector(sel);

// ---------- formatting ----------------------------------------------------
function pct(p) {
  if (p == null) return "–";
  if (p === 0) return "–";
  if (p < 0.005) return "<1%";
  if (p > 0.995 && p < 1) return ">99%";
  return Math.round(p * 100) + "%";
}
const dash = (v) => (v == null ? "–" : v);
// AP column: rank, "RV" for teams receiving votes outside the Top 25, or a dash.
const apTag = (t) => (t.ap ? t.ap : t.ap_pts ? `<span class="dim" title="Receiving votes: ${t.ap_pts} points">RV</span>` : "–");
// Week-over-week change. Rank: ▲ = moved up. Rating: signed points.
function moveTag(d) {
  if (d == null) return `<span class="dim">–</span>`;
  if (d === 0) return `<span class="dim">–</span>`;
  return d > 0 ? `<span class="win">▲${d}</span>` : `<span class="loss">▼${-d}</span>`;
}
function ratingTag(d) {
  if (d == null) return `<span class="dim">–</span>`;
  if (Math.abs(d) < 0.05) return `<span class="dim">0.0</span>`;
  return `<span class="${d > 0 ? "win" : "loss"}">${d > 0 ? "+" : "−"}${Math.abs(d).toFixed(1)}</span>`;
}
const range = (r) => (r ? (r[0] === r[1] ? `${r[0]}` : `${r[0]}–${r[1]}`) : "–");
const rankOrDash = (r) => (r ? "#" + r : "–");
const signed = (x, d = 1) => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(d);
const confName = (c) => (c === "FBS Independents" ? "Independent" : c);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const rec = (t) => `${t.w}-${t.l}` + (t.cw + t.cl ? ` (${t.cw}-${t.cl})` : "");
const rankTag = (id) => { const t = state.byId.get(id); return t ? `#${t.rank}` : "FCS"; };
function teamLink(id, name) {
  return state.byId.has(id) ? `<a href="#team/${id}">${esc(name)}</a>` : esc(name);
}

// ---------- rankings ------------------------------------------------------
// One column list; each view (All, Ratings, Playoff, ...) shows a subset, so a
// phone never has to scroll through 14 columns.
const COLS = [
  { key: "rank", label: "#", asc: true, views: "*", cell: (t) => t.rank },
  { key: "d_rank", label: "±", title: "Places moved since last week", views: "all ratings should sources", cell: (t) => moveTag(t.d_rank) },
  { key: "name", label: "Team", asc: true, team: true, views: "*" },
  { key: "rating", label: "Rating", title: "Points better than an average FBS team on a neutral field",
    views: "all ratings", cell: (t) => ratingCell(t) },
  { key: "rr_lo", label: "Likely", asc: true, title: "Where they'd rank 80% of the time, given how uncertain the ratings still are",
    views: "all ratings", cls: "dim", cell: (t) => range(t.rr) },
  { key: "xw", label: "Wins", title: "Projected final wins (hover for the likely range)", views: "all ratings",
    cell: (t) => `<span title="Likely ${range(t.wr)} wins">${t.xw.toFixed(1)}</span>` },
  { key: "best_rank", label: "Best", asc: true, title: "Best so far: rank on this season's results only", views: "all should",
    cell: (t) => dash(t.best_rank) },
  { key: "earned_rank", label: "Earned", asc: true, title: "Earned: rank by strength of record", views: "all should",
    cell: (t) => dash(t.earned_rank) },
  { key: "sor", label: "SOR", asc: true, title: "Chance a typical playoff-level team does at least this well against this schedule (lower = more impressive)",
    views: "should", cell: (t) => (t.sor != null ? pct(t.sor) : "–") },
  { key: "share", label: "Pre", title: "How much of our model's rating is still the preseason projection", views: "all",
    cls: "dim", cell: (t) => (t.share != null ? pct(t.share) : "–") },
  { key: "p_playoff", label: "CFP%", title: "Chance to make the 12-team playoff", views: "all playoff",
    cell: (t) => `<span class="${t.p_playoff >= 0.5 ? "pct-hi" : ""}">${pct(t.p_playoff)}</span>` },
  { key: "p_bye", label: "Bye", title: "Chance of a first-round bye (top-4 seed)", views: "playoff", cell: (t) => pct(t.p_bye) },
  { key: "p_conf", label: "Conf", title: "Chance to win the conference", views: "playoff", cell: (t) => pct(t.p_conf) },
  { key: "cfp", label: "CFP", asc: true, title: "Committee ranking", views: "all playoff", cfp: true, cell: (t) => dash(t.cfp) },
  { key: "ap", label: "AP", asc: true, views: "all sources", cell: (t) => apTag(t) },
  { key: "mdl_rank", label: "Model", asc: true, title: "Our model alone (before blending with SP+ and FPI)", views: "sources",
    cell: (t) => dash(t.mdl_rank) },
  { key: "sp", label: "SP+", asc: true, views: "all sources", cell: (t) => dash(t.sp) },
  { key: "fpi", label: "FPI", asc: true, views: "all sources", cell: (t) => dash(t.fpi) },
];
const showsIn = (c, view) => c.views === "*" || c.views.split(" ").includes(view);

function ratingCell(t) {
  const { lo, hi } = state.ratingSpan;
  const w = Math.max(2, Math.round(((t.rating - lo) / (hi - lo)) * 100));
  return `<span class="rcell"><span class="rbar"><i style="width:${w}%"></i></span>${t.rating.toFixed(1)}</span>`;
}

function teamCell(t) {
  const mark = t.logo ? logo(t) : `<span class="swatch" style="background:${esc(t.color || "")}"></span>`;
  return `<div class="teamcell">${mark}
    <span><span class="tname">${esc(t.name)}</span><span class="trec">${rec(t)} · ${esc(confName(t.conf))}</span></span></div>`;
}

function renderRankings() {
  const q = $("#search").value.trim().toLowerCase();
  const conf = $("#conf").value;
  const showAll = $("#all").checked || q || conf;
  const { key, asc } = state.sort;
  const hasCfp = state.data.teams.some((t) => t.cfp != null);
  const cols = COLS.filter((c) => showsIn(c, state.view) && (!c.cfp || hasCfp));
  document.querySelectorAll("#rank-views button").forEach((b) =>
    b.setAttribute("aria-pressed", String(b.dataset.view === state.view)));

  let rows = state.data.teams.filter((t) =>
    (!q || t.name.toLowerCase().includes(q) || (t.abbr || "").toLowerCase() === q) &&
    (!conf || t.conf === conf));
  if (!showAll) rows = rows.filter((t) => t.rank <= 25);
  const val = (t) => (key === "name" ? t.name : t[key]);
  rows.sort((a, b) => {
    const x = val(a), y = val(b);
    if (x == null && y == null) return a.rank - b.rank;
    if (x == null) return 1;                  // blanks (e.g. unranked in AP) always last
    if (y == null) return -1;
    const c = typeof x === "string" ? x.localeCompare(y) : x - y;
    return (asc ? c : -c) || a.rank - b.rank;
  });

  $("#rank-table thead").innerHTML = `<tr>${cols.map((c) => `<th data-sort="${c.key}" class="${c.team ? "team-col" : "num"}${
    c.key === key ? " sorted" + (asc ? " asc" : "") : ""}"${c.title ? ` title="${esc(c.title)}"` : ""}>${c.label}</th>`).join("")}</tr>`;
  $("#rank-table tbody").innerHTML = rows.map((t) => `<tr data-id="${t.id}" tabindex="0">${cols.map((c) =>
    c.team ? `<td class="team-col">${teamCell(t)}</td>` : `<td class="num ${c.cls || ""}">${c.cell(t)}</td>`).join("")}</tr>`).join("")
    || `<tr><td colspan="${cols.length}" class="dim">No teams match.</td></tr>`;
}

// ---------- this week -----------------------------------------------------
function gameCard(g, extra) {
  const hp = g.home_win_prob;
  const fav = g.predicted_margin >= 0 ? g.home : g.away;
  const where = g.neutral ? "neutral site" : `at ${esc(g.home)}`;
  const aid = state.byId.has(g.away_id) ? g.away_id : null, hid = state.byId.has(g.home_id) ? g.home_id : null;
  // Expected score [home, away], shown beside each side's win chance.
  const xs = (i) => g.expected_score ? `<span class="xs" title="Expected score">${g.expected_score[i]}</span>` : "";
  return `<div class="card">
    <div class="matchup">
      <span class="who">${teamLink(aid, g.away)} <span class="rk">${aid ? rankTag(aid) : ""}</span></span>
      <span class="pr">${xs(1)}${pct(1 - hp)}</span>
      <span class="who">${g.neutral ? "vs" : "@"} ${teamLink(hid, g.home)} <span class="rk">${hid ? rankTag(hid) : ""}</span></span>
      <span class="pr">${xs(0)}${pct(hp)}</span>
    </div>
    <div class="probbar" aria-hidden="true"><span style="width:${Math.round((1 - hp) * 100)}%"></span></div>
    <div class="meta">${esc(fav)} by ${Math.abs(g.predicted_margin).toFixed(1)} · ${where}${g.start ? " · " + fmtDate(g.start) : ""}</div>
    ${extra || ""}
  </div>`;
}
function fmtDate(iso) {
  const d = new Date(iso);
  return d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}
function moversList(g) {
  if (!g.movers || !g.movers.length) return "";
  return `<ul class="movers">${g.movers.slice(0, 4).map((m) => {
    const playing = m.team === g.home || m.team === g.away;
    let win = m.if_home_wins, loss = m.if_home_loses, label;
    if (playing) {
      if (m.team === g.away) [win, loss] = [loss, win];
      label = `${pct(win)} with a win, ${pct(loss)} with a loss`;
    } else {
      label = `${pct(m.if_home_wins)} if ${esc(g.home)} wins, ${pct(m.if_home_loses)} if not`;
    }
    return `<li><span>${esc(m.team)}</span><span class="delta">${label}</span></li>`;
  }).join("")}</ul>`;
}
// Sum over all teams of |P(playoff | home wins) - P(playoff | home loses)|, in percentage points.
const swingText = (s) => s >= 0.005
  ? `Moves playoff odds ${Math.round(s * 100)} points in total (all teams combined)`
  : "Little effect on playoff odds";

const GAME_SORTS = {
  quality:   { note: "Best games on paper: ranked by the weaker team's rating, so both teams are good.",
               key: (g) => -g.quality },
  swing:     { note: "Games whose result moves playoff odds the most, added up over every team affected.",
               key: (g) => -g.swing },
  closeness: { note: "Closest to a coin flip first.",
               key: (g) => g.closeness },
};

function renderGames() {
  const d = state.data;
  const sort = state.gameSort || "quality";
  $("#games-title").textContent = d.next_week ? `Week ${d.next_week}` : "No games left";
  $("#games-note").textContent = GAME_SORTS[sort].note;
  document.querySelectorAll("#game-sort button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.sort === sort)));

  const games = [...(d.week_games || [])].sort((a, b) =>
    GAME_SORTS[sort].key(a) - GAME_SORTS[sort].key(b) || b.quality - a.quality);
  const shown = state.showAllGames ? games : games.slice(0, 10);
  $("#week-games").innerHTML = shown.map((g) => {
    // Anything between 40% and 60% is a toss-up, whatever the sort.
    const tag = g.closeness <= 0.1 ? "Toss-up"
      : sort === "swing" ? `${Math.round(g.swing * 100)} pt swing`
      : sort === "closeness" ? `${pct(Math.max(g.home_win_prob, 1 - g.home_win_prob))} favorite` : "";
    const extra = `<div class="meta">${swingText(g.swing)}${tag ? `<span class="tag">${esc(tag)}</span>` : ""}</div>` +
      (sort === "swing" ? moversList(g) : "");
    return gameCard(g, extra);
  }).join("") || `<p class="note">No regular-season games left.${d.final_field
    ? ` The playoff is on: see each team's chances in the <a href="#playoff">bracket</a>.` : ""}</p>`;

  const more = $("#more-games");
  more.hidden = games.length <= 10;
  more.textContent = state.showAllGames ? "Show top 10" : `Show all ${games.length} games`;
}

// ---------- scorecard -------------------------------------------------------
// Season to date: our picks vs. the Vegas closing line and the AP poll, each
// scored on the games it had a say in.
function renderScorecard() {
  const c = state.data.scorecard, el = $("#scorecard");
  el.hidden = !c || !c.total.games;
  if (el.hidden) return;
  const t = c.total, share = (a, b) => (b ? Math.round((100 * a) / b) + "%" : "–");
  const miss = (abs, n) => (n ? (abs / n).toFixed(1) : "–");
  const weeks = Object.keys(c.weeks).map(Number).sort((a, b) => a - b);
  // "Last week" = the latest week with a real slate (skips e.g. a lone Army-Navy week).
  const lwk = weeks.slice().reverse().find((w) => c.weeks[w].games >= 10) ?? weeks[weeks.length - 1];
  const lw = lwk != null ? c.weeks[lwk] : null;
  const rows = weeks.slice().reverse().map((w) => {
    const x = c.weeks[w];
    return `<tr><td class="num">${w}</td><td class="num">${x.right}-${x.games - x.right}</td>
      <td class="num">${x.vegas_games ? `${x.vegas_right}-${x.vegas_games - x.vegas_right}` : "–"}</td>
      <td class="num">${x.ap_games ? `${x.model_on_ap_right}-${x.ap_right}` : "–"}</td>
      <td class="num">${miss(x.model_on_vegas_abs, x.vegas_games)}</td><td class="num">${miss(x.vegas_abs, x.vegas_games)}</td></tr>`;
  }).join("");
  el.innerHTML = `
    <h3 class="ptitle">How we're doing</h3>
    <div class="vs">
      <div class="vsrow"><span>Picks right</span><b>${share(t.right, t.games)}</b><b class="dim">${share(t.vegas_right, t.vegas_games)}</b></div>
      <div class="vsrow"><span>Avg. miss, points</span><b>${miss(t.model_on_vegas_abs, t.vegas_games)}</b><b class="dim">${miss(t.vegas_abs, t.vegas_games)}</b></div>
      <div class="vsrow vshead"><span></span><span>Us</span><span>Vegas</span></div>
    </div>
    <p class="note">On ${t.ap_games} games with a ranked team: us ${share(t.model_on_ap_right, t.ap_games)}, the AP poll
      ${share(t.ap_right, t.ap_games)}.${lw ? ` Week ${lwk}: we went ${lw.right}-${lw.games - lw.right}${
      lw.vegas_games ? `, Vegas ${lw.vegas_right}-${lw.vegas_games - lw.vegas_right}` : ""}.` : ""}</p>
    <details class="more-box"><summary>Week by week</summary>
      <div class="table-scroll wi-table"><table class="btable">
        <thead><tr><th class="num">Wk</th><th class="num">Us</th><th class="num">Vegas</th>
          <th class="num" title="Wins picked right on games with an AP-ranked team: us-AP">Us-AP</th>
          <th class="num">Miss</th><th class="num" title="Vegas miss">V miss</th></tr></thead>
        <tbody>${rows}</tbody></table></div>
      <p class="note">Each FBS game predicted with the ratings from the week before it. Us and Vegas: picks right-wrong.
        Us-AP: winners picked right by us and by the AP poll (its higher-ranked team). Misses are average points
        off the final margin.</p>
    </details>`;
}

// ---------- home: headline, top 10, movers, playoff --------------------------
function titleOdds() {
  const d = state.data;
  if (!d.final_field) return null;
  const params = { k: d.settings.margin_scale || 1, sigma: d.settings.sigma, hfa: d.settings.hfa };
  return CFBSim.bracket(d.final_field.seeds.map((x) => x.id), (id) => state.byId.get(id).rating, params);
}

function renderHome() {
  const d = state.data, teams = d.teams;
  const top = teams.slice().sort((a, b) => a.rank - b.rank);
  // Only real moves: after a week with a game or two (Army-Navy), nothing qualifies.
  const moved = teams.filter((t) => t.d_rating != null && Math.abs(t.d_rating) >= 0.5);
  const up = moved.slice().sort((a, b) => b.d_rating - a.d_rating).slice(0, 3);
  const down = moved.slice().sort((a, b) => a.d_rating - b.d_rating).slice(0, 3);
  const br = titleOdds();
  const games = d.week_games || [];
  const best = games.slice().sort((a, b) => b.quality - a.quality)[0];
  const tossups = games.filter((g) => g.closeness <= 0.1).length;

  // Headline: four quick facts.
  const fact = (big, small, href) => `<a class="fact" href="${href}"><b>${big}</b><span>${small}</span></a>`;
  const facts = [fact(`${logo(top[0])}${esc(top[0].name)}`, `Our #1 · rating ${top[0].rating.toFixed(1)}`, `#team/${top[0].id}`)];
  if (br) {
    const [fid, fp] = br.titleOdds[0];
    facts.push(fact(`${logo(state.byId.get(fid))}${esc(state.byId.get(fid).name)}`, `Title favorite · ${pct(fp)}`, "#playoff"));
    const upsets = br.rounds[0].games.filter((g) => Math.min(g.pA, 1 - g.pA) >= 0.4).length;
    facts.push(fact(`${upsets} of 4`, "first-round games are toss-ups", "#playoff"));
  } else {
    if (best) facts.push(fact(`${esc(best.away)} ${best.neutral ? "vs" : "at"} ${esc(best.home)}`, "Game of the week", "#games"));
    if (games.length) facts.push(fact(`${tossups}`, `toss-ups among ${games.length} games`, "#games"));
    const fav = teams.slice().sort((a, b) => b.p_playoff - a.p_playoff)[0];
    if (!best) facts.push(fact(`${logo(fav)}${esc(fav.name)}`, `Most likely in · ${pct(fav.p_playoff)}`, "#playoff"));
  }
  if (up[0]) facts.push(fact(`${logo(up[0])}${esc(up[0].name)}`, `Biggest riser · ${signed(up[0].d_rating)} pts`, `#team/${up[0].id}`));
  $("#headline").innerHTML = `<div class="facts">${facts.join("")}</div>`;

  // Top 10 with rating bars.
  $("#top10").innerHTML = `<h3 class="ptitle">Top 10 <a href="#rankings">All →</a></h3>
    <ol class="mini">${top.slice(0, 10).map((t) => `<li data-id="${t.id}"><span class="mrank">${t.rank}</span>
      ${logo(t)}<span class="mname">${esc(t.name)}<small>${rec(t)}</small></span>
      <span class="mmove">${moveTag(t.d_rank)}</span>${ratingCell(t)}</li>`).join("")}</ol>`;

  // Biggest moves in rating since last week.
  const mrow = (t) => `<li data-id="${t.id}">${logo(t)}<span class="mname">${esc(t.name)}<small>#${t.rank} · ${rec(t)}</small></span>
    <span class="mmove">${ratingTag(t.d_rating)}</span></li>`;
  $("#movers").innerHTML = moved.length ? `<h3 class="ptitle">Biggest moves</h3>
    <p class="note">Rating change since last week, in points.</p>
    <ol class="mini">${up.map(mrow).join("")}</ol><ol class="mini">${down.map(mrow).join("")}</ol>` : "";
  $("#movers").hidden = !moved.length;

  // Postseason: the playoff's first round and title odds on the home page.
  const hp = $("#home-playoff");
  $("#games-block").hidden = !games.length && !!br;
  if (!br || games.length) { hp.innerHTML = ""; return; }
  const r1 = br.rounds[0];
  const side = (id, seed, p, fav) => { const t = state.byId.get(id);
    return `<a class="brow${fav ? " fav" : ""}" href="#team/${id}"><span class="bseed">${seed}</span>${logo(t)}
      <span class="bname">${esc(t.name)}</span><span class="bp">${pct(p)}</span></a>`; };
  const maxp = br.titleOdds[0][1];
  hp.innerHTML = `
    <h2>Playoff: first round</h2>
    <p class="note">At the higher seed's stadium. Percentages are each team's chance to win.</p>
    <div class="bround">${r1.games.map((g) => `<div class="bgame">${side(g.a, g.seedA, g.pA, g.winner === g.a)}${
      side(g.b, g.seedB, 1 - g.pA, g.winner === g.b)}</div>`).join("")}</div>
    <h2>Who wins it all</h2>
    <p class="note">Every possible path through the bracket counted. <a href="#playoff">Full bracket →</a></p>
    <div class="panel"><ol class="mini bars">${br.titleOdds.filter(([, p]) => p >= 0.005).map(([id, p]) => {
      const t = state.byId.get(id);
      return `<li data-id="${id}">${logo(t)}<span class="mname">${esc(t.name)}</span>
        <span class="hbar"><i style="width:${Math.round((p / maxp) * 100)}%"></i></span><b class="mp">${pct(p)}</b></li>`;
    }).join("")}</ol></div>`;
}

// ---------- surprises --------------------------------------------------------
// Two kinds: teams far from their preseason projection (our model), and teams
// the humans (committee, else AP) rank far from our two "should" lenses.
function renderSurprises() {
  const d = state.data, el = $("#surprises");
  const teams = d.teams;
  // Teams new to FBS had no projection (they start near the bottom), so they'd always "surprise".
  const moved = teams.filter((t) => t.mdl != null && t.pre != null && !t.new_fbs).map((t) => ({ t, dv: t.mdl - t.pre }));
  const up = moved.slice().sort((a, b) => b.dv - a.dv).slice(0, 10);
  const down = moved.slice().sort((a, b) => a.dv - b.dv).slice(0, 10);
  // Dumbbells on one shared scale (every row comparable): gray = preseason, blue = now.
  const shown = [...up, ...down];
  const dlo = Math.min(...shown.map(({ t }) => Math.min(t.pre, t.mdl))), dhi = Math.max(...shown.map(({ t }) => Math.max(t.pre, t.mdl)));
  const at = (v) => (((v - dlo) / (dhi - dlo)) * 100).toFixed(1);
  const mrow = ({ t, dv }) => `<li class="drow" data-id="${t.id}"><div class="dtop"><span>${logo(t)} <b>${esc(t.name)}</b> <span class="dim">${rec(t)}</span></span>
    <span class="ranks">${t.pre.toFixed(1)} → ${t.mdl.toFixed(1)} <span class="${dv > 0 ? "win" : "loss"}">(${dv > 0 ? "▲" : "▼"}${Math.abs(dv).toFixed(1)})</span></span></div>
    <div class="dumb" aria-hidden="true"><span class="dseg ${dv > 0 ? "up" : "down"}" style="left:${at(Math.min(t.pre, t.mdl))}%;width:${
      (at(Math.max(t.pre, t.mdl)) - at(Math.min(t.pre, t.mdl))).toFixed(1)}%"></span>
      <span class="dot pre" style="left:${at(t.pre)}%"></span><span class="dot now" style="left:${at(t.mdl)}%"></span></div></li>`;

  const useCfp = teams.some((t) => t.cfp != null), human = useCfp ? "CFP" : "AP";
  const hr = (t) => (useCfp ? t.cfp : t.ap) || 26;
  const lens = teams.some((t) => t.earned_rank != null);
  // Our view: average of the Earned and Best ranks (before week 4: the rating rank).
  const ours = (t) => (lens ? (t.earned_rank + t.best_rank) / 2 : t.rank);
  const diff = teams.filter((t) => !lens || t.earned_rank != null).map((t) => ({ t, g: ours(t) - hr(t) }));
  const GAP = 4;          // smaller differences are noise
  const over = diff.filter((x) => hr(x.t) <= 25 && x.g >= GAP).sort((a, b) => b.g - a.g).slice(0, 10);
  const under = diff.filter((x) => ours(x.t) <= 25 && x.g <= -GAP).sort((a, b) => a.g - b.g).slice(0, 10);
  const vrow = ({ t }) => `<li data-id="${t.id}"><span>${logo(t)} <b>${esc(t.name)}</b> <span class="dim">${rec(t)}</span></span>
    <span class="ranks">${human} ${hr(t) <= 25 ? "#" + hr(t) : "unranked"} · ${lens
      ? `Earned #${t.earned_rank} · Best #${t.best_rank}` : `Our rating #${t.rank}`}</span></li>`;

  el.innerHTML = `
    <h2>Better or worse than we projected</h2>
    <p class="note">Our model's rating now vs. its preseason projection, in points vs. an average team. Big moves
      are what the projection missed: a breakout, an injury, a coaching change that worked, or a schedule
      that hid something.</p>
    <div class="plegend"><span><i class="pre"></i>Preseason</span><span><i class="now"></i>Now</span>
      <span class="dim">all bars share one scale, ${dlo.toFixed(0)} to ${dhi.toFixed(0)} points</span></div>
    <div class="split">
      <div><h3>Better than projected</h3><ol class="dlist">${up.map(mrow).join("")}</ol></div>
      <div><h3>Worse than projected</h3><ol class="dlist">${down.map(mrow).join("")}</ol></div>
    </div>
    <h2>Overvalued and undervalued</h2>
    <p class="note">The ${useCfp ? "committee's ranking" : "AP poll"} vs. ${lens
      ? "our two \u201cshould\u201d views averaged: <b>Earned</b> (strength of record) and <b>Best so far</b> (results only)"
      : "our rating (the results-only views start after week 4)"}. Unranked counts as 26th; gaps under ${GAP} places are left out.</p>
    <div class="split">
      <div><h3>${human} likes them more</h3><ol class="dlist">${over.map(vrow).join("") || "<li>None</li>"}</ol></div>
      <div><h3>We like them more</h3><ol class="dlist">${under.map(vrow).join("") || "<li>None</li>"}</ol></div>
    </div>`;
}

// ---------- playoff: who should be in ----------------------------------------
function renderFields() {
  const d = state.data, el = $("#fields"), f = d.fields || {};
  const cols = [["committee", d.final_field ? "Committee" : "Committee (projected)"],
                ["earned", "Earned"], ["best", "Best so far"]].filter(([k]) => f[k]);
  if (!f.committee) { el.innerHTML = ""; return; }
  const count = new Map();
  cols.forEach(([k]) => f[k].forEach((id) => count.set(id, (count.get(id) || 0) + 1)));
  const cell = (id) => {
    const t = state.byId.get(id), n = count.get(id);
    return `<td class="fcell ${n === cols.length ? "all" : n === 1 && cols.length > 1 ? "solo" : ""}">
      <a href="#team/${id}">${logo(t)}<span>${esc(t.name)}</span></a></td>`;
  };
  const rows = Array.from({ length: 12 }, (_, i) => `<tr><td class="num dim">${i + 1}</td>${
    cols.map(([k]) => cell(f[k][i])).join("")}</tr>`).join("");
  const everyone = [...count].filter(([, n]) => n === cols.length).map(([id]) => state.byId.get(id).name);
  const debated = [...count].filter(([, n]) => n < cols.length).map(([id]) => {
    const t = state.byId.get(id);
    const ins = cols.filter(([k]) => f[k].includes(id)).map(([, label]) => label);
    return `<li data-id="${id}"><span>${logo(t)} <b>${esc(t.name)}</b> <span class="dim">${rec(t)}</span></span>
      <span class="ranks">in: ${ins.join(", ")}</span></li>`;
  });
  const champ = new Set(d.champions || []);
  el.innerHTML = `
    <h2>Who should be in?</h2>
    <p class="note">The committee never decided whether the playoff is for the teams that <b>earned</b> it or the
      <b>best</b> teams, so here are both next to the committee's ${d.final_field ? "field" : "likely field"}. Each
      uses the real rules: conference champions${d.final_field ? "" : " (actual, or the most likely so far)"}, the best
      Group of 6 team, Notre Dame in if top 12. <b>Earned</b>: strength of record. <b>Best so far</b>: this season's
      results only. Shaded: in every field. Underlined: in only one.</p>
    ${cols.length < 3 ? `<p class="note">Earned and Best so far start after week 4.</p>` : ""}
    <div class="table-scroll wi-table"><table class="ftable">
      <thead><tr><th class="num" title="Seed">#</th>${cols.map(([, label]) => `<th>${label}</th>`).join("")}</tr></thead>
      <tbody>${rows}</tbody></table></div>
    ${cols.length > 1 ? `<p class="note"><b>In every field:</b> ${everyone.map(esc).join(", ") || "nobody"}.</p>
      <h3>The debate</h3><ol class="dlist">${debated.join("") || "<li>Every view agrees.</li>"}</ol>` : ""}
    <p class="note">Conference champions used: ${[...champ].map((id) => state.byId.get(id)?.name).filter(Boolean).map(esc).join(", ")}.</p>`;
}

function renderOdds() {
  const d = state.data, el = $("#odds");
  if (d.final_field) { el.innerHTML = ""; return; }
  const top = d.teams.filter((t) => t.p_playoff >= 0.005).sort((a, b) => b.p_playoff - a.p_playoff).slice(0, 25);
  el.innerHTML = `<h2>Playoff odds</h2>
    <p class="note">Chance to be in the committee's actual field, from ${d.sims.toLocaleString()} simulated seasons.
      This one predicts the committee, rules and habits included.</p>
    <ol class="dlist">${top.map((t) => `<li data-id="${t.id}"><span>${logo(t)} <b>${esc(t.name)}</b> <span class="dim">${rec(t)}</span></span>
      <span class="ranks">${pct(t.p_playoff)} · bye ${pct(t.p_bye)} · conf ${pct(t.p_conf)}</span></li>`).join("")}</ol>`;
}

// ---------- team detail ---------------------------------------------------
// Rating by week as a small SVG line chart. Per the dataviz rules: label only the
// start, the end and the best/worst weeks (never every point); a crosshair and
// readout on hover or arrow keys; and a plain table with every value.
function historyChart(t) {
  const pts = t.hist;
  if (!pts || pts.length < 2) return `<p class="note">Not enough weeks yet.</p>`;
  const W = Math.round(Math.min(640, Math.max(300, ($("main").clientWidth || 640) - 40))), H = W < 500 ? 170 : 190;
  const L = 34, R = 16, T = 22, B = 26;
  const ys = pts.map((p) => p[2]);
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const pad = Math.max(2, (hi - lo) * 0.15); lo -= pad; hi += pad;
  const x = (i) => L + (i * (W - L - R)) / (pts.length - 1);
  const y = (v) => T + ((hi - v) * (H - T - B)) / (hi - lo);
  const step = (hi - lo) > 24 ? 10 : (hi - lo) > 10 ? 5 : 2;
  const ticks = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[2]).toFixed(1)}`).join("");
  const ranks = pts.map((p) => p[1]);
  const keep = new Set([0, pts.length - 1, ranks.indexOf(Math.min(...ranks)), ranks.lastIndexOf(Math.max(...ranks))]);
  const every = Math.max(1, Math.ceil(pts.length / Math.floor(W / 48)));
  state.chart = { pts, x, y, W, H, T, B };
  return `<svg viewBox="0 0 ${W} ${H}" class="lchart" tabindex="0" role="img"
      aria-label="Rating by week: ${pts.map((p) => `week ${p[0]} rank ${p[1]} rating ${p[2].toFixed(1)}`).join("; ")}">
    ${ticks.map((v) => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" class="grid"/>
      <text x="${L - 6}" y="${y(v) + 4}" text-anchor="end" class="ax">${v}</text>`).join("")}
    <line class="xh" x1="0" x2="0" y1="${T - 6}" y2="${H - B}" visibility="hidden"/>
    <path d="${line}" class="ln"/>
    ${pts.map((p, i) => `<circle cx="${x(i)}" cy="${y(p[2])}" r="4" class="pt"/>
      ${keep.has(i) ? `<text x="${x(i)}" y="${y(p[2]) - 10}" text-anchor="middle" class="rk">#${p[1]}</text>` : ""}
      ${i % every === 0 || i === pts.length - 1 ? `<text x="${x(i)}" y="${H - 8}" text-anchor="middle" class="ax">${p[0]}</text>` : ""}`).join("")}
    <rect class="hit" x="0" y="0" width="${W}" height="${H}"/>
  </svg><div class="ctip" hidden></div>
  <div class="note">Rating in points (left) by week (bottom); rank shown at the start, the end, and the best and
    worst weeks. Hover or use the arrow keys for every week.</div>
  <details class="tview"><summary>Show as a table</summary>
    <table><thead><tr><th>Week</th><th class="num">Rank</th><th class="num">Rating</th></tr></thead>
    <tbody>${pts.map((p) => `<tr><td>${p[0]}</td><td class="num">#${p[1]}</td><td class="num">${p[2].toFixed(1)}</td></tr>`).join("")}</tbody></table>
  </details>`;
}

// Crosshair + readout: snaps to the nearest week; same on keyboard focus.
function bindChart(box) {
  const svg = box && box.querySelector(".lchart");
  if (!svg || !state.chart) return;
  const { pts, x, y, W } = state.chart, tip = box.querySelector(".ctip"), xh = svg.querySelector(".xh");
  let cur = pts.length - 1;
  const show = (i) => {
    cur = Math.max(0, Math.min(pts.length - 1, i));
    const [wk, rk, rt] = pts[cur], scale = svg.getBoundingClientRect().width / W;
    xh.setAttribute("x1", x(cur)); xh.setAttribute("x2", x(cur)); xh.setAttribute("visibility", "visible");
    tip.replaceChildren();                       // textContent only: no HTML from data
    const v = document.createElement("b"); v.textContent = rt.toFixed(1);
    const l = document.createElement("span"); l.textContent = `Week ${wk} · rank #${rk}`;
    tip.append(v, l);
    tip.hidden = false;
    // SVG elements have no offsetLeft/Top: measure against the chart box instead.
    const sr = svg.getBoundingClientRect(), br = box.getBoundingClientRect();
    const left = x(cur) * scale + (sr.left - br.left), top = y(rt) * scale + (sr.top - br.top);
    tip.style.left = `${Math.min(Math.max(left - tip.offsetWidth / 2, 4), box.clientWidth - tip.offsetWidth - 4)}px`;
    // Above the point if there's room, else below it.
    tip.style.top = `${top - tip.offsetHeight - 12 >= 0 ? top - tip.offsetHeight - 12 : top + 14}px`;
  };
  const hide = () => { tip.hidden = true; xh.setAttribute("visibility", "hidden"); };
  svg.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * W;
    let best = 0;
    pts.forEach((_, i) => { if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i; });
    show(best);
  });
  svg.addEventListener("pointerleave", hide);
  svg.addEventListener("focus", () => show(cur));
  svg.addEventListener("blur", hide);
  svg.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); show(cur + (e.key === "ArrowRight" ? 1 : -1)); }
  });
}

// Preseason projection vs. now on one scale.
function projBar(t) {
  const all = state.data.teams.filter((x) => x.mdl != null);
  const lo = Math.min(...all.map((x) => Math.min(x.mdl, x.pre ?? x.mdl))), hi = Math.max(...all.map((x) => Math.max(x.mdl, x.pre ?? x.mdl)));
  const at = (v) => ((v - lo) / (hi - lo)) * 100;
  const a = at(t.pre), b = at(t.mdl), up = t.mdl >= t.pre;
  return `<div class="pbar" aria-hidden="true">
      <span class="pseg ${up ? "up" : "down"}" style="left:${Math.min(a, b)}%;width:${Math.abs(b - a)}%"></span>
      <span class="pdot pre" style="left:${a}%"></span><span class="pdot now" style="left:${b}%"></span>
    </div>
    <div class="plegend"><span><i class="pre"></i>Preseason ${t.pre.toFixed(1)}</span>
      <span><i class="now"></i>Now ${t.mdl.toFixed(1)} <b class="${up ? "win" : "loss"}">(${signed(t.mdl - t.pre)})</b></span>
      <span class="dim">scale: worst to best FBS team</span></div>`;
}

function renderTeam(id) {
  const t = state.byId.get(id);
  const el = $("#view-team");
  if (!t) { el.innerHTML = `<p>Team not found. <a href="#rankings">Back to rankings</a></p>`; return; }
  const games = state.data.games.filter((g) => g.h === id || g.a === id);
  const trend = t.d_rating == null ? ""
    : `<p class="trend">Since last week: ${moveTag(t.d_rank)} in rank, ${ratingTag(t.d_rating)} rating points${
        Math.abs(t.d_rating) < 0.5 ? " (about the same)" : t.d_rating > 0 ? " (rated higher)" : " (rated lower)"}</p>`;
  const sched = games.map((g) => {
    const home = g.h === id;
    const opp = home ? g.an : g.hn, oppId = home ? g.a : g.h;
    const site = g.n ? "vs" : home ? "vs" : "@";
    let res;
    if (g.hp != null) {
      const us = home ? g.hp : g.apts, them = home ? g.apts : g.hp;
      res = `<span class="${us > them ? "win" : "loss"}">${us > them ? "W" : "L"} ${us}-${them}</span>`;
      if (g.exp != null) {
        // How the result compared with what the model predicted beforehand.
        const expected = home ? g.exp : -g.exp, diff = (us - them) - expected;
        res += ` <span class="vsexp ${diff >= 0 ? "win" : "loss"}" title="Model expected ${expected > 0 ? "+" : ""}${expected.toFixed(1)}; result was ${
          diff >= 0 ? "better" : "worse"} by ${Math.abs(diff).toFixed(1)}">(${diff >= 0 ? "+" : "−"}${Math.abs(diff).toFixed(1)})</span>`;
      }
    } else {
      const p = home ? g.p : 1 - g.p;
      const score = g.xs ? ` <span class="xs" title="Expected score">${home ? g.xs[0] : g.xs[1]}-${home ? g.xs[1] : g.xs[0]}</span>` : "";
      res = `<span title="Win probability">${pct(p)}</span>${score}`;
    }
    return `<li><span class="wk">Wk ${g.wk}</span>
      <span>${site} ${teamLink(oppId, opp)} ${state.byId.has(oppId) ? `<span class="dim">${rankTag(oppId)}</span>` : ""}${g.n ? ' <span class="dim">(N)</span>' : ""}</span>
      <span class="res">${res}</span></li>`;
  }).join("");
  const mdlRank = t.mdl_rank;
  const src = [["Our rating", t.rank], ["Our model", mdlRank], ["AP", t.ap || (t.ap_pts ? "RV" : null)],
               ...(t.cfp ? [["CFP", t.cfp]] : []), ["SP+", t.sp], ["FPI", t.fpi]]
    .map(([k, v]) => `<span class="chip"><span>${k}</span><b>${v == null ? "–" : v === "RV" ? "RV" : "#" + v}</b></span>`).join("");
  const proj = t.mdl == null ? "" : `
    <h3>Our projection</h3>
    <div class="panel">${projBar(t)}
      <p class="note">Ratings are points vs. an average FBS team on a neutral field. The preseason projection counts as
        ${state.data.model ? state.data.model.prior_games : 4} games' worth of evidence and fades as real games come in;
        it's still <b>${pct(t.share)}</b> of this rating. Uncertainty: ±${(1.28 * t.sd).toFixed(1)} points (80%).
        ${t.earned_rank ? `<br><b>Earned #${t.earned_rank}:</b> a typical playoff-level team would win about ${t.bench_w} games
        against this exact schedule, and would match or beat ${esc(t.name)}'s ${t.w}-${t.l} ${pct(t.sor)} of the time.` : ""}</p>
    </div>`;
  const tile = (big, label, small) => `<div class="stat"><b>${big}</b><span>${label}</span>${small ? `<small>${small}</small>` : ""}</div>`;
  el.innerHTML = `
    <a class="back" href="#rankings">← Rankings</a>
    <div class="team-hero" style="--team:${esc(t.color || "#888")}">
      ${t.logo ? `<img class="hero-logo" src="${esc(t.logo)}" alt="" width="56" height="56" onerror="this.remove()">` : ""}
      <div class="hero-text"><h2>${esc(t.name)}</h2>
        <div class="dim">${rec(t)} · ${esc(confName(t.conf))}</div></div>
      <div class="hero-num"><b>${t.rating.toFixed(1)}</b><span>#${t.rank} rating</span></div>
    </div>
    <div class="stats four">
      ${tile(pct(t.p_playoff), "Playoff", `bye ${pct(t.p_bye)} · conf ${pct(t.p_conf)}`)}
      ${tile("#" + t.rank, "Rank", `likely ${range(t.rr)}`)}
      ${tile(t.xw.toFixed(1), "Wins", `likely ${range(t.wr)}`)}
      ${tile(`${rankOrDash(t.earned_rank)} / ${rankOrDash(t.best_rank)}`, "Earned / Best", "should-be-in views")}
    </div>
    <h3>Rating by week</h3>
    ${trend}
    <div class="panel chart">${historyChart(t)}</div>
    ${proj}
    <h3>Where each source ranks them</h3>
    <div class="chips">${src}</div>
    <h3>Schedule</h3>
    <ul class="sched">${sched}</ul>
    <p class="note">On finished games, the number in brackets is the final margin minus the margin predicted
      beforehand (points better or worse than expected). Beating expectations is what pushes a rating up, even in a
      loss. Upcoming games show the chance of winning and the expected score.</p>
    ${state.data.whatif && games.some((g) => g.hp == null)
      ? `<button type="button" class="more" id="win-out">What if ${esc(t.name)} wins out?</button>` : ""}
`;
  bindChart(el.querySelector(".chart"));
  const btn = $("#win-out");
  if (btn) btn.addEventListener("click", () => winOut(id));
}

// ---------- what if ------------------------------------------------------
// Picks live in state.picks ({gameId: "home" | "away"}) and in localStorage so
// they survive a reload. The simulation runs in a Web Worker (whatif-worker.js)
// using site/sim.js, the browser copy of the Python simulator.
const WI_SIMS = 5000, WI_SEED = 2026;
const wi = { worker: null, pending: new Map(), nextId: 1, baseline: null };

function loadPicks() {
  try { return JSON.parse(localStorage.getItem("cfb-picks-" + state.data.season + "-" + state.data.week)) || {}; }
  catch { return {}; }
}
function savePicks() {
  try { localStorage.setItem("cfb-picks-" + state.data.season + "-" + state.data.week, JSON.stringify(state.picks)); }
  catch { /* private browsing etc.: picks just won't persist */ }
}

function runSim(picks) {
  const opts = { sims: WI_SIMS, seed: WI_SEED, picks };
  if (!wi.worker && typeof Worker !== "undefined") {
    try {
      wi.worker = new Worker("whatif-worker.js?v=" + encodeURIComponent(window.BUILD || ""));
      wi.worker.onmessage = (e) => { wi.pending.get(e.data.id)(e.data.result); wi.pending.delete(e.data.id); };
    } catch { wi.worker = false; }
  }
  if (!wi.worker) {   // no worker support: run on the main thread
    return new Promise((res) => setTimeout(() => res(CFBSim.simulate(state.data.whatif, opts)), 30));
  }
  const id = wi.nextId++;
  return new Promise((res) => { wi.pending.set(id, res); wi.worker.postMessage({ id, inp: state.data.whatif, opts }); });
}

function remainingGames() {
  const ids = new Set(state.data.whatif.games.map((g) => g[0]));
  return state.data.games.filter((g) => g.hp == null && ids.has(g.id));
}

function renderWhatifGames() {
  const wk = $("#wi-week").value;
  const q = $("#wi-search").value.trim().toLowerCase();
  const games = remainingGames().filter((g) =>
    (wk === "all" || String(g.wk) === wk) &&
    (!q || g.hn.toLowerCase().includes(q) || g.an.toLowerCase().includes(q)));
  const side = (g, which) => {
    const id = which === "home" ? g.h : g.a;
    const name = which === "home" ? g.hn : g.an;
    const p = which === "home" ? g.p : 1 - g.p;
    const on = state.picks[g.id] === which;
    return `<button type="button" class="pick" data-g="${g.id}" data-side="${which}" aria-pressed="${on}">
      <span class="pick-name">${esc(name)}${state.byId.has(id) ? ` <span class="rk">${rankTag(id)}</span>` : ""}</span>
      <span class="pick-p">${pct(p)}</span></button>`;
  };
  $("#wi-games").innerHTML = games.map((g) => `
    <div class="wi-game">
      <div class="wi-meta">Wk ${g.wk}${g.n ? " · neutral" : ""}${g.ph ? " · placeholder" : ""}</div>
      <div class="wi-sides">${side(g, "away")}<span class="at">${g.n ? "vs" : "@"}</span>${side(g, "home")}</div>
    </div>`).join("") || `<p class="note">No games match.</p>`;
  const n = Object.keys(state.picks).length;
  $("#wi-count").textContent = n ? `${n} pick${n > 1 ? "s" : ""}` : "No picks yet";
  $("#wi-run").disabled = !n;
}

async function simulateWhatif() {
  const box = $("#wi-results");
  const picks = { ...state.picks };
  if (!Object.keys(picks).length) return;
  box.innerHTML = `<p class="note">Simulating ${WI_SIMS.toLocaleString()} seasons…</p>`;
  $("#wi-run").disabled = true;
  // The baseline is run by the same browser simulator, so the comparison isn't
  // mixing two different sets of random draws.
  if (!wi.baseline) wi.baseline = await runSim({});
  const r = await runSim(picks);
  $("#wi-run").disabled = false;
  const ids = state.data.whatif.ids;
  const rows = ids.map((id, i) => ({ t: state.byId.get(id), i,
    before: wi.baseline.playoff[i], after: r.playoff[i], bye: r.bye[i], conf: r.conf[i], xw: r.wins[i] }))
    .filter((x) => x.t && Math.abs(x.after - x.before) >= 0.005)
    .sort((a, b) => Math.abs(b.after - b.before) - Math.abs(a.after - a.before))
    .slice(0, 25);
  const sign = (d) => (d > 0 ? "+" : "") + Math.round(d * 100);
  box.innerHTML = rows.length ? `
    <h3>How your picks change playoff odds</h3>
    <div class="table-scroll wi-table"><table>
      <thead><tr><th class="team-col">Team</th><th class="num">Before</th><th class="num">After</th>
        <th class="num">Change</th><th class="num">Bye</th><th class="num">Conf</th><th class="num">xW</th></tr></thead>
      <tbody>${rows.map((x) => `<tr data-id="${x.t.id}">
        <td class="team-col"><div class="teamcell"><span class="swatch" style="background:${esc(x.t.color || "")}"></span>
          <span class="tname">${esc(x.t.name)}</span></div></td>
        <td class="num">${pct(x.before)}</td><td class="num pct-hi">${pct(x.after)}</td>
        <td class="num ${x.after > x.before ? "win" : "loss"}">${sign(x.after - x.before)}</td>
        <td class="num">${pct(x.bye)}</td><td class="num">${pct(x.conf)}</td><td class="num">${x.xw.toFixed(1)}</td>
      </tr>`).join("")}</tbody></table></div>
    <p class="note">Change is in percentage points of playoff odds. Both columns come from ${WI_SIMS.toLocaleString()}
      in-browser simulations, so differences under ~2 points are noise.</p>`
    : `<p class="note">Your picks barely move anyone's playoff odds (all changes under 1 point).</p>`;
  renderBracket($("#wi-bracket"), projectedSeeds(r.score, r.conf), {
    title: "Projected bracket with your picks",
    note: "Same method as the Bracket tab, using the simulations with your picks locked in.",
  });
}

function initWhatif() {
  const wf = state.data.whatif;
  if (!wf) {
    // Replaces #wi-bracket too: init() must not assume it exists.
    $("#wi-body").innerHTML = `<p>The playoff field is set, so there's nothing left to simulate.
      See <a href="#playoff">the bracket</a>.</p>`;
    return;
  }
  $("#wi-sims").textContent = WI_SIMS.toLocaleString();
  state.picks = loadPicks();
  const weeks = [...new Set(remainingGames().map((g) => g.wk))].sort((a, b) => a - b);
  $("#wi-week").innerHTML = weeks.map((w) => `<option value="${w}">Week ${w}</option>`).join("") +
    `<option value="all">All weeks</option>`;
  $("#wi-week").addEventListener("change", renderWhatifGames);
  $("#wi-search").addEventListener("input", renderWhatifGames);
  $("#wi-games").addEventListener("click", (e) => {
    const b = e.target.closest(".pick");
    if (!b) return;
    const g = Number(b.dataset.g);
    if (state.picks[g] === b.dataset.side) delete state.picks[g];
    else state.picks[g] = b.dataset.side;
    savePicks();
    renderWhatifGames();
  });
  $("#wi-reset").addEventListener("click", () => {
    state.picks = {};
    savePicks();
    $("#wi-results").innerHTML = "";
    $("#wi-bracket").innerHTML = "";
    renderWhatifGames();
  });
  $("#wi-run").addEventListener("click", simulateWhatif);
  $("#wi-results").addEventListener("click", (e) => {
    const row = e.target.closest("[data-id]");
    if (row) location.hash = "team/" + row.dataset.id;
  });
  renderWhatifGames();
}

// "What if they win out?" from a team page: pick every remaining game for them.
function winOut(id) {
  for (const g of remainingGames()) {
    if (g.h === id) state.picks[g.id] = "home";
    else if (g.a === id) state.picks[g.id] = "away";
  }
  savePicks();
  $("#wi-week").value = "all";
  $("#wi-search").value = state.byId.get(id).name;
  location.hash = "whatif";
  renderWhatifGames();
  simulateWhatif();
}

// ---------- bracket ---------------------------------------------------------
const logo = (t) => (t && t.logo
  ? `<img class="logo" src="${esc(t.logo)}" alt="" width="22" height="22" loading="lazy" onerror="this.remove()">` : "");

// Render a 12-team bracket into `el`. seeds: team ids in seed order.
// The table is the real answer (every path counted); the matchup cards below it
// only show the single most likely path, so their percentages are head-to-head.
function renderBracket(el, seeds, { title, note }) {
  const params = { k: state.data.settings.margin_scale || 1, sigma: state.data.settings.sigma, hfa: state.data.settings.hfa };
  const b = CFBSim.bracket(seeds, (id) => state.byId.get(id).rating, params);
  const row = (id, seed, p, win) => {
    const t = state.byId.get(id);
    return `<a class="brow${win ? " fav" : ""}" href="#team/${id}"><span class="bseed">${seed}</span>${logo(t)}
      <span class="bname">${esc(t.name)}</span><span class="bp">${pct(p)}</span></a>`;
  };
  // An upset pick: we favor the team with the worse seed.
  const upset = (g) => (g.winner === g.a ? g.seedA > g.seedB : g.seedB > g.seedA);
  const game = (g) => `<div class="bgame">${row(g.a, g.seedA, g.pA, g.winner === g.a)}${row(g.b, g.seedB, 1 - g.pA, g.winner === g.b)}
    ${upset(g) ? `<div class="bflag">We favor the lower seed</div>` : ""}</div>`;
  const cell = (p) => `<td class="num${p >= 0.5 ? " pct-hi" : ""}">${p >= 0.9995 ? "✓" : pct(p)}</td>`;
  const [r1, ...later] = b.rounds;
  el.innerHTML = `
    <h2>${esc(title)}</h2>
    <p class="note">${note}</p>
    <h3>Chance to reach each round</h3>
    <div class="table-scroll wi-table"><table class="btable">
      <thead><tr><th class="num" title="Seed">#</th><th class="team-col">Team</th><th class="num" title="Quarterfinals">QF</th>
        <th class="num" title="Semifinals">Semis</th><th class="num">Final</th><th class="num">Title</th></tr></thead>
      <tbody>${seeds.map((id, i) => {
        const t = state.byId.get(id), a = b.advance.get(id);
        return `<tr data-id="${id}"><td class="num dim">${i + 1}</td>
          <td class="team-col"><div class="teamcell">${logo(t)}<span class="tname">${esc(t.name)}</span></div></td>
          ${a.map(cell).join("")}</tr>`;
      }).join("")}</tbody></table></div>
    <p class="note">Every possible path counts: a team's title chance includes every opponent it might face,
      weighted by how likely each one is to get there. Seeds 1–4 have byes into the quarterfinals.</p>
    <h3>${r1.name}</h3>
    <p class="note">At the higher seed's stadium. Percentages are each team's chance to win the game.</p>
    <div class="bround">${r1.games.map(game).join("")}</div>
    <h3>Most likely path</h3>
    <p class="note">The single most likely team from each side, round by round (neutral sites). Percentages are
      the chance to win <em>if</em> that matchup happens, so they don't multiply into the table above.</p>
    ${later.map((r) => `<h3 class="bsub">${r.name}</h3><div class="bround">${r.games.map(game).join("")}</div>`).join("")}`;
}

function projectedSeeds(score, pConf) {
  const inp = state.data.whatif;
  return CFBSim.projectField(inp, score, pConf).map((i) => inp.ids[i]);
}

function renderBracketView() {
  const el = $("#bracket");
  const d = state.data;
  if (d.final_field) {
    renderBracket(el, d.final_field.seeds.map((x) => x.id), {
      title: "The playoff field",
      note: "Set by the committee's final rankings. Win chances come from our ratings.",
    });
  } else if (d.whatif && d.whatif.projection) {
    renderBracket(el, projectedSeeds(d.whatif.projection.score, d.whatif.projection.p_conf), {
      title: "Projected bracket",
      note: `If the season went as the simulations expect: each conference's most likely champion, then the
        committee rules applied to every team's average standing across ${d.sims.toLocaleString()} simulated seasons.
        Try your own results on the <a href="#whatif">What if</a> tab.`,
    });
  } else {
    el.innerHTML = `<p class="note">No bracket yet.</p>`;
  }
}

// ---------- routing -------------------------------------------------------
function route() {
  const hash = location.hash.slice(1) || "games";
  let [view, arg] = hash.split("/");
  view = { bracket: "playoff", disagree: "surprises" }[view] || view;      // old links
  const name = ["rankings", "games", "playoff", "surprises", "whatif", "about", "team"].includes(view) ? view : "games";
  document.querySelectorAll(".view").forEach((v) => (v.hidden = v.id !== "view-" + name));
  document.querySelectorAll(".tabs a").forEach((a) =>
    a.classList.toggle("active", a.dataset.tab === name || (name === "team" && a.dataset.tab === "rankings")));
  if (name === "team") renderTeam(Number(arg));
  window.scrollTo(0, 0);
}

function init(data) {
  state.data = data;
  data.teams.forEach((t) => { t.rr_lo = t.rr ? t.rr[0] : null; state.byId.set(t.id, t); });
  // Our model's own rank (before blending), and the span the rating bars cover.
  data.teams.filter((t) => t.mdl != null).sort((a, b) => b.mdl - a.mdl).forEach((t, i) => (t.mdl_rank = i + 1));
  const rts = data.teams.map((t) => t.rating);
  state.ratingSpan = { lo: Math.min(...rts), hi: Math.max(...rts) };
  let saved = null;
  try { saved = localStorage.getItem("cfb-view"); } catch {}
  state.view = saved || (window.matchMedia("(min-width: 900px)").matches ? "all" : "ratings");

  const updated = new Date(data.generated_at);
  $("#subtitle").textContent = data.final_field
    ? `${data.season} · the playoff field is set`
    : `${data.season} · through week ${data.week} · ${data.sims.toLocaleString()} simulated seasons`;
  const label = { ap: "AP poll", cfp: "CFP rankings", sp: "SP+", fpi: "FPI", elo: "Elo" };
  const stale = Object.entries(data.stale || {})
    .map(([k, wk]) => `${label[k] || k} is from week ${wk} (this week's isn't out yet)`);
  $("#updated").textContent = `Last updated ${updated.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}` +
    (stale.length ? ` · ${stale.join(" · ")}` : "") +
    (data.missing.length ? ` · missing: ${data.missing.join(", ")}` : "");
  $("#about-sims").textContent = data.sims.toLocaleString();
  $("#about-hfa").textContent = data.settings.hfa;
  if (data.model) {
    $("#about-stretch").textContent = data.model.stretch;
    $("#about-prior").textContent = data.model.prior_games;
  }

  const confs = [...new Set(data.teams.map((t) => t.conf))].sort();
  $("#conf").insertAdjacentHTML("beforeend", confs.map((c) => `<option value="${esc(c)}">${esc(confName(c))}</option>`).join(""));

  renderRankings();
  renderScorecard();
  renderGames();
  renderHome();
  renderFields();
  renderOdds();
  renderBracketView();
  renderSurprises();
  initWhatif();

  document.querySelectorAll("#game-sort button").forEach((b) => b.addEventListener("click", () => {
    state.gameSort = b.dataset.sort;
    renderGames();
  }));
  $("#more-games").addEventListener("click", () => { state.showAllGames = !state.showAllGames; renderGames(); });

  $("#search").addEventListener("input", renderRankings);
  $("#conf").addEventListener("change", renderRankings);
  $("#all").addEventListener("change", renderRankings);
  $("#rank-table thead").addEventListener("click", (e) => {
    const th = e.target.closest("th");
    if (!th) return;
    const key = th.dataset.sort;
    // Ranks sort ascending first; odds and ratings sort biggest first.
    const ascFirst = !!(COLS.find((c) => c.key === key) || {}).asc;
    state.sort = state.sort.key === key ? { key, asc: !state.sort.asc } : { key, asc: ascFirst };
    renderRankings();
  });
  document.querySelectorAll("#rank-views button").forEach((b) => b.addEventListener("click", () => {
    state.view = b.dataset.view;
    try { localStorage.setItem("cfb-view", state.view); } catch {}
    renderRankings();
  }));
  const openRow = (e) => {
    const row = e.target.closest("[data-id]");
    if (row && !e.target.closest("a")) location.hash = "team/" + row.dataset.id;
  };
  $("#rank-table tbody").addEventListener("click", openRow);
  $("#rank-table tbody").addEventListener("keydown", (e) => { if (e.key === "Enter") openRow(e); });
  $("#view-surprises").addEventListener("click", openRow);
  $("#view-games").addEventListener("click", openRow);
  $("#view-playoff").addEventListener("click", openRow);
  $("#wi-bracket")?.addEventListener("click", openRow);   // gone once the field is set

  window.addEventListener("hashchange", route);
  route();
}

// If this page is an old cached copy (phones and home-screen apps hold on to
// files), reload once so the latest code loads. build.txt is written at deploy.
(function checkBuild() {
  if (!window.BUILD || window.BUILD.startsWith("__")) return;   // local preview: no build number
  fetch("build.txt", { cache: "no-store" })
    .then((r) => (r.ok ? r.text() : null))
    .then((latest) => {
      latest = latest && latest.trim();
      if (!latest || latest === window.BUILD) return;
      const key = "cfb-reloaded-" + latest;
      try { if (sessionStorage.getItem(key)) return; sessionStorage.setItem(key, "1"); } catch { /* ignore */ }
      location.replace(location.pathname + "?b=" + encodeURIComponent(latest) + location.hash);
    })
    .catch(() => {});
})();

fetch("data.json", { cache: "no-cache" })
  .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
  .then(init)
  .catch((err) => {
    $("#subtitle").textContent = "Couldn't load data.";
    document.querySelector("main").innerHTML = `<p>Couldn't load the rankings (${esc(err.message)}). Try refreshing.</p>`;
  });
