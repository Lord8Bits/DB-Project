// OURTUBE – single-page UI for the data-layer demo. No framework, no build.
// Every screen shows which database answered (Vitess / Redis / Cassandra).
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const view = $("#view");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n) => Number(n ?? 0).toLocaleString();
const compact = (n) => new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(Number(n ?? 0));
const dur = (s) => { s = Number(s) || 0; const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`; };
const ago = (d) => {
  if (!d) return "";
  const t = new Date(String(d).replace(" ", "T"));
  const sec = (Date.now() - t.getTime()) / 1000;
  const units = [["year", 31536000], ["month", 2592000], ["day", 86400], ["hour", 3600],
                 ["minute", 60]];
  for (const [u, s] of units) if (sec >= s) { const n = Math.floor(sec / s);
    return `${n} ${u}${n > 1 ? "s" : ""} ago`; }
  return "just now";
};
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2) + Date.now());

// ---------------------------------------------------------------- icons ---
const ICONS = {
  home: '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  tv: '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="m8 3 4 4 4-4"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  thumb: '<path d="M7 10v11M7 10l4-7a2 2 0 0 1 3 2l-1 5h6a2 2 0 0 1 2 2.3l-1.4 7A2 2 0 0 1 17.6 21H7m0-11H4a1 1 0 0 0-1 1v9a1 1 0 0 0 1 1h3"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5M5 20h14"/>',
  flask: '<path d="M9 3h6M10 3v6L4.5 18.5A2 2 0 0 0 6.2 21.5h11.6a2 2 0 0 0 1.7-3L14 9V3M7 15h10"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
  "play-fill": '<path d="M7 4.5v15l13-7.5z" class="f"/>',
  reply: '<path d="M10 9V5l-7 7 7 7v-4.1c5 0 8.5 1.6 11 5.1-1-5-4-10-11-11z"/>',
  trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
  chat: '<path d="M21 12a8 8 0 0 1-11.7 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/>',
  check: '<path d="m5 12 5 5L20 7"/>',
  alert: '<circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/>',
  db: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  bolt: '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
  route: '<circle cx="6" cy="19" r="2"/><circle cx="18" cy="5" r="2"/><path d="M8 19h8a3 3 0 0 0 0-6H8a3 3 0 0 1 0-6h8"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  shield: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
};
function icon(name, cls = "") {
  const fill = name.endsWith("-fill");
  return `<svg class="ic ${fill ? "fill" : ""} ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ""}</svg>`;
}
function hydrateIcons(root = document) {
  root.querySelectorAll("i[data-icon]").forEach((i) => { i.outerHTML = icon(i.dataset.icon); });
}

// colourful initials avatar; the hue comes from the name so it is stable
function hue(s) { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) % 360; return h; }
function avatar(name, size = "") {
  const n = String(name ?? "?").replace(/^@/, "");
  return `<span class="avatar ${size}" style="--h:${hue(n)}">${esc(n.charAt(0) || "?")}</span>`;
}

// ---------------------------------------------------------------- state ---
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* ignore */ } },
};
let currentUser = store.get("userId", null);
// one playback session id per browser tab: Redis counts one view per session
const sessionId = uuid().slice(0, 32);

async function api(path, opts = {}) {
  const res = await fetch("/api" + path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail ? (typeof data.detail === "string"
    ? data.detail : JSON.stringify(data.detail)) : res.statusText);
  return data;
}

function toast(msg, error = false) {
  const t = $("#toast");
  t.innerHTML = icon(error ? "alert" : "check") + `<span>${esc(msg)}</span>`;
  t.className = "toast" + (error ? " error" : "");
  void t.offsetWidth;            // restart the entrance transition
  t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), 3500);
}

function badge(kind, text) { return `<span class="badge ${kind || "plain"}">${esc(text)}</span>`; }
function animate(el, cls) {
  if (!el) return;
  el.classList.remove(cls); void el.offsetWidth; el.classList.add(cls);
  el.addEventListener("animationend", () => el.classList.remove(cls), { once: true });
}
function setText(el, text) { if (el.textContent !== text) { el.textContent = text; animate(el, "bump"); } }

// numbers with data-count="1234" count up from 0 when they appear
function countUp(root = view) {
  root.querySelectorAll("[data-count]").forEach((el) => {
    const target = Number(el.dataset.count) || 0;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches || target === 0) { el.textContent = fmt(target); return; }
    const t0 = performance.now(), d = 900;
    const step = (now) => {
      const p = Math.min(1, (now - t0) / d), e = 1 - Math.pow(1 - p, 3);
      el.textContent = fmt(Math.round(target * e));
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
}

// thumbnails fade in once loaded (capture phase: load does not bubble)
document.addEventListener("load", (e) => { if (e.target.tagName === "IMG") e.target.classList.add("loaded"); }, true);
document.addEventListener("error", (e) => { if (e.target.tagName === "IMG") e.target.classList.add("loaded"); }, true);

function videoCard(v, i = 0) {
  return `<a class="card" href="#/watch/${v.video_id}" style="--i:${i}">
    <div class="thumb"><img loading="lazy" src="${esc(v.thumbnail)}" alt="">
      <span class="play-hint">${icon("play-fill")}</span>
      <span class="duration">${dur(v.vid_length)}</span></div>
    <div class="card-body">${avatar(v.channel_name)}
      <div><div class="title">${esc(v.video_name)}</div>
      <div class="meta">${esc(v.channel_name ?? "")}</div>
      <div class="meta">${compact(v.view_cnt)} views · ${ago(v.upload_date)}</div></div></div></a>`;
}

// ------------------------------------------------------------ skeletons ---
const skelCard = () => `<div><div class="skel thumb" style="aspect-ratio:16/9"></div>
  <div class="skel line"></div><div class="skel line w60"></div><div class="skel line w40"></div></div>`;
const skeleton = (n = 12) => `<div class="skel h1"></div><div class="grid">${Array.from({ length: n }, skelCard).join("")}</div>`;
const empty = (ic, text) => `<div class="empty">${icon(ic)}<p>${text}</p></div>`;

// ---------------------------------------------------------------- theme ---
function currentTheme() {
  return document.documentElement.dataset.theme ||
    (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
}
function paintThemeButton() { $("#theme-btn").innerHTML = icon(currentTheme() === "dark" ? "sun" : "moon"); }
$("#theme-btn").onclick = () => {
  const next = currentTheme() === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next; store.set("theme", next);
  paintThemeButton(); animate($("#theme-btn"), "pop");
};

// ---------------------------------------------------------------- users ---
async function loadUsers() {
  const sel = $("#user-select");
  const users = await api("/users?limit=40");
  if (!currentUser && users.length) { currentUser = users[0].user_id; store.set("userId", currentUser); }
  const opts = users.map((u) => `<option value="${u.user_id}" data-name="${esc(u.username)}">#${u.user_id} ${esc(u.username)}</option>`);
  if (currentUser && !users.some((u) => u.user_id === currentUser))
    opts.unshift(`<option value="${currentUser}">#${currentUser}</option>`);
  sel.innerHTML = opts.join("") || `<option value="">(no users – run the seed)</option>`;
  sel.value = currentUser ?? "";
  const paint = () => { const o = sel.selectedOptions[0]; $("#me-avatar").outerHTML =
    avatar(o?.dataset.name || o?.textContent || "?", "sm").replace("<span ", '<span id="me-avatar" '); };
  paint();
  await refreshChannelLink();
  sel.onchange = async () => { currentUser = Number(sel.value); store.set("userId", currentUser); paint();
    await refreshChannelLink(); route(); };
}

// "Create channel" is offered only to a user who owns no channel yet
async function refreshChannelLink() {
  const link = $('.sidebar [data-nav="new-channel"]');
  let has = true;
  try { has = currentUser ? (await api(`/users/${currentUser}`)).channels.length > 0 : true; } catch { /* keep hidden */ }
  link.hidden = has;
  return has;
}

// --------------------------------------------------------------- router ---
const routes = [
  [/^#?\/?$/, () => home()],
  [/^#\/category\/(\d+)$/, (id) => home(Number(id))],
  [/^#\/search\/(.+)$/, (q) => search(decodeURIComponent(q))],
  [/^#\/watch\/(\d+)$/, (id) => watch(Number(id))],
  [/^#\/channel\/(\d+)$/, (id) => channel(Number(id))],
  [/^#\/channels$/, channels],
  [/^#\/history$/, history],
  [/^#\/liked$/, liked],
  [/^#\/me$/, me],
  [/^#\/upload$/, upload],
  [/^#\/new-channel$/, newChannel],
  [/^#\/lab$/, lab],
];
let playbackTimer = null;

async function route() {
  clearInterval(playbackTimer);
  const h = location.hash || "#/";
  document.querySelectorAll(".sidebar a").forEach((a) =>
    a.classList.toggle("active", a.getAttribute("href") === h));
  for (const [re, fn] of routes) {
    const m = h.match(re);
    if (m) {
      view.classList.remove("enter");
      view.innerHTML = skeleton();
      window.scrollTo({ top: 0, behavior: "instant" });
      try { await fn(...m.slice(1)); }
      catch (e) { view.innerHTML = `<div class="panel" style="max-width:640px"><div class="panel-head">${icon("alert")}<h3>Something went wrong</h3></div>
        <p class="bad">${esc(e.message)}</p>
        <p class="muted">Is the stack running and seeded? <code>docker compose exec app python -m scripts.seed</code></p></div>`; }
      void view.offsetWidth; view.classList.add("enter");
      countUp();
      return;
    }
  }
  view.innerHTML = empty("search", "Page not found");
}
window.addEventListener("hashchange", route);
$("#search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const q = $("#search-input").value.trim();
  if (q.length >= 2) location.hash = "#/search/" + encodeURIComponent(q);
});

// ---------------------------------------------------------------- pages ---
let categoryList = null;
async function home(catId = null) {
  const [cats, d] = await Promise.all([
    categoryList ?? api("/categories").then((c) => (categoryList = c)),
    catId ? api(`/videos/by-category/${catId}?limit=24`) : api("/videos/trending?limit=24"),
  ]);
  const cat = cats.find((c) => c.category_id === catId);
  const chips = `<div class="chips" role="tablist" aria-label="Categories">
      <a class="chip ${catId ? "" : "on"}" href="#/" role="tab" aria-selected="${!catId}">All</a>
      ${cats.map((c) => `<a class="chip ${c.category_id === catId ? "on" : ""}" href="#/category/${c.category_id}" role="tab"
        aria-selected="${c.category_id === catId}">${esc(c.category_name)}</a>`).join("")}</div>`;
  const head = catId
    ? `<div class="page-head"><h1>${esc(cat?.category_name ?? "Category")}</h1>
        ${badge("vitess", "scatter query · idx_videos_category_date on each shard")} ${badge("", d.elapsed_ms + " ms")}
        <p class="sub">Newest videos first: <code>WHERE category_id = ${catId} ORDER BY upload_date DESC</code>.</p></div>`
    : `<div class="page-head"><h1>Trending</h1>
        ${badge(d.source === "cache" ? "hit" : "miss", d.source === "cache" ? "Redis HIT" : "Vitess scatter query (cache MISS)")}
        ${badge("", d.elapsed_ms + " ms")}
        <p class="sub">List cached 30 s in Redis (<code>cache:trending:24</code>) – reload to see the hit.</p></div>`;
  view.innerHTML = chips + head + (d.videos.length
    ? `<div class="grid">${d.videos.map(videoCard).join("")}</div>`
    : empty("grid", "No videos in this category yet."));
  view.querySelector(".chip.on")?.scrollIntoView({ block: "nearest", inline: "nearest" });
}

async function search(q) {
  $("#search-input").value = q;
  const d = await api("/videos/search?q=" + encodeURIComponent(q));
  view.innerHTML = `<div class="page-head"><h1>Results for “${esc(q)}”</h1>
      ${badge("vitess", "FULLTEXT · scatter to all shards")} ${badge("", d.elapsed_ms + " ms")}
      <p class="sub">${fmt(d.videos.length)} video(s) found</p></div>
    ${d.videos.length ? `<div class="grid">${d.videos.map(videoCard).join("")}</div>`
      : empty("search", "No video matches (MySQL FULLTEXT ignores very common and very short words).")}`;
}

async function watch(id) {
  const [v, related] = await Promise.all([
    api(`/videos/${id}` + (currentUser ? `?user_id=${currentUser}` : "")),
    api("/videos/trending?limit=12"),
  ]);
  const m = v.metadata;
  view.innerHTML = `<div class="watch"><div>
      <div class="player" id="player"><img src="https://picsum.photos/seed/yt${m.video_id}/960/540" alt="">
        <div class="center"><div class="big-play">${icon("play-fill")}</div></div>
        <div class="track"><div class="bar" id="bar"></div></div>
        <div class="overlay" id="overlay">Playing… a view is counted after 5 s</div></div>
      <h1 class="video-title" id="vtitle">${esc(m.video_name)}</h1>
      <div class="channel-row">
        <a class="who" href="#/channel/${m.channel_id}">${avatar(m.channel_name)}
          <div><b>${esc(m.channel_name)}</b><span class="muted" id="sub-count"></span></div></a>
        <button id="sub-btn" class="primary">Subscribe</button>
        <span class="spacer"></span>
        <span class="badge plain">${icon("chart")}<span id="views">${fmt(v.views)} views</span></span>
        <div class="pill-group">
          <button id="like-btn" class="${v.liked ? "on" : ""}" title="Like">${icon("thumb")}<span id="likes">${fmt(v.likes)}</span></button>
        </div>
      </div>
      <div class="row" style="margin-top:12px">
        ${badge(v.source === "cache" ? "hit" : "miss", v.source === "cache" ? "metadata: Redis HIT" : "metadata: Vitess (cache MISS → now cached)")}
        ${badge("", v.elapsed_ms + " ms")}
        ${badge("redis", "views/likes: Redis hash video:{" + id + "}:stats")}
        ${badge("vitess", m.category_name)}
      </div>
      <div class="panel desc" style="margin-top:16px">
        <b>${fmt(v.views)} views · ${esc(m.upload_date)} · ${dur(m.vid_length)}</b>
        <p>${esc(m.description)}</p>
        <div class="tags">${(m.tags || []).map((t) => `<span class="tag">#${esc(t)}</span>`).join("")}</div>
      </div>
      <div class="panel"><div class="panel-head">${icon("chat")}<h3>Comments</h3>${badge("cassandra", "Cassandra · comments_by_video")}</div>
        <div class="compose">${avatar($("#user-select").selectedOptions[0]?.dataset.name || "?")}
          <div><textarea id="c-body" placeholder="Add a comment as user #${currentUser ?? "?"}"></textarea>
          <div class="row"><button class="primary" id="c-send">Comment</button></div></div></div>
        <div id="comments" style="margin-top:8px"><div class="skel line"></div><div class="skel line w60"></div></div>
      </div>
    </div>
    <aside class="side-list"><h3>Up next</h3>${related.videos.filter((r) => r.video_id !== id)
      .map((r, i) => `<a class="item" href="#/watch/${r.video_id}" style="--i:${i}"><div class="thumb"><img loading="lazy" src="${esc(r.thumbnail)}" alt="">
        <span class="duration">${dur(r.vid_length)}</span></div>
        <div><div class="title">${esc(r.video_name)}</div><div class="muted">${esc(r.channel_name)}<br>${compact(r.view_cnt)} views</div></div></a>`).join("")}
    </aside></div>`;

  // subscribe state
  const ch = await api(`/channels/${m.channel_id}` + (currentUser ? `?user_id=${currentUser}` : ""));
  setSub(ch.subscribed, ch.subscribe_cnt, false);
  $("#sub-btn").onclick = async () => {
    const b = $("#sub-btn"); b.disabled = true; b.classList.add("busy");
    try {
      const r = b.dataset.on === "1"
        ? await api(`/channels/${m.channel_id}/subscribe/${currentUser}`, { method: "DELETE" })
        : await api(`/channels/${m.channel_id}/subscribe`, { method: "POST", body: { user_id: currentUser } });
      setSub(r.subscribed, r.subscribe_cnt, true);
      toast("Transaction committed: subscriptions row + channels.subscribe_cnt");
    } catch (e) { toast(e.message, true); } finally { b.disabled = false; b.classList.remove("busy"); }
  };
  function setSub(on, n, anim) {
    const b = $("#sub-btn"); b.dataset.on = on ? "1" : "0";
    b.className = on ? "on" : "primary"; b.textContent = on ? "Subscribed" : "Subscribe";
    const c = $("#sub-count"); const txt = `${fmt(n)} subscribers`;
    if (anim) { setText(c, txt); animate(b, "pop"); } else c.textContent = txt;
  }

  // like / unlike (event id reused if the request is retried)
  $("#like-btn").onclick = async () => {
    const btn = $("#like-btn"); btn.disabled = true;
    const eventId = uuid().replace(/-/g, "");
    try {
      const r = btn.classList.contains("on")
        ? await api(`/videos/${id}/like/${currentUser}?event_id=${eventId}`, { method: "DELETE" })
        : await api(`/videos/${id}/like`, { method: "POST", body: { user_id: currentUser, event_id: eventId } });
      if (r.applied || r.reason === "no_change") btn.classList.toggle("on");
      animate(btn.querySelector(".ic"), "pop");
      setText($("#likes"), fmt(r.likes));
      toast(r.applied ? "MySQL ratings row written, Redis counter updated (Lua)" : "No change: " + r.reason);
    } catch (e) { toast(e.message, true); } finally { btn.disabled = false; }
  };

  // simulated playback -> qualified view after 5 s
  let t = 0;
  playbackTimer = setInterval(async () => {
    t += 0.25; $("#bar").style.width = Math.min(100, t * 20) + "%";
    if (t >= 5) {
      clearInterval(playbackTimer);
      try {
        const r = await api(`/videos/${id}/view`, { method: "POST", body: { user_id: currentUser, session_id: sessionId } });
        setText($("#views"), fmt(r.views) + " views");
        $("#player").classList.add("done");
        $("#player .big-play").innerHTML = icon("check");
        $("#overlay").textContent = r.counted ? "View counted (Redis Lua script) + history event (Cassandra)"
          : "Already counted for this session (Redis SET NX) – history event still logged";
      } catch (e) { $("#overlay").textContent = e.message; }
    }
  }, 250);

  // comments
  $("#c-send").onclick = async () => {
    const body = $("#c-body").value.trim(); if (!body) return;
    const b = $("#c-send"); b.disabled = true; b.classList.add("busy");
    try { await api(`/videos/${id}/comments`, { method: "POST", body: { user_id: currentUser, body } });
      $("#c-body").value = ""; await loadComments(id); toast("Comment written to Cassandra"); }
    catch (e) { toast(e.message, true); } finally { b.disabled = false; b.classList.remove("busy"); }
  };
  loadComments(id);
}

function commentHtml(c, i, small = false) {
  return `<div class="comment" data-id="${c.comment_id ?? ""}" style="--i:${i}">${avatar(c.author_name, small ? "sm" : "")}
    <div><span class="who">@${esc(c.author_name)}</span><span class="when">${ago(c.created_at)}</span>
    <div class="text">${esc(c.body)}</div>
    ${small ? "" : `<div class="actions"><button data-act="like" title="Like">${icon("thumb")}<span>${fmt(c.likes)}</span></button>
      <button data-act="unlike" title="Remove like">${icon("thumb", "flip")}</button>
      <button data-act="replies">Replies</button><button data-act="reply">${icon("reply")}Reply</button>
      ${c.user_id === currentUser ? `<button data-act="delete" title="Delete">${icon("trash")}</button>` : ""}</div>
    <form class="reply-box" hidden><textarea placeholder="Reply as user #${currentUser ?? "?"}" maxlength="2000"></textarea>
      <div class="row"><button type="button" class="ghost" data-act="cancel-reply">Cancel</button>
      <button type="submit" class="primary">Reply</button></div></form>
    <div class="replies" hidden></div>`}</div></div>`;
}

async function loadComments(videoId) {
  const box = $("#comments");
  const list = await api(`/videos/${videoId}/comments?limit=30`);
  if (!list.length) { box.innerHTML = empty("chat", "No comments yet. Be the first!"); return; }
  box.innerHTML = list.map((c, i) => commentHtml(c, i)).join("");
  box.querySelectorAll(".comment[data-id]").forEach((el) => {
    const cid = el.dataset.id;
    el.querySelector(".actions").onclick = async (e) => {
      const btn = e.target.closest("button"); const act = btn?.dataset.act; if (!act) return;
      try {
        if (act === "like" || act === "unlike") {
          const r = act === "like"
            ? await api(`/comments/${cid}/likes`, { method: "POST", body: { user_id: currentUser } })
            : await api(`/comments/${cid}/likes/${currentUser}`, { method: "DELETE" });
          setText(el.querySelector('[data-act="like"] span'), fmt(r.likes));
          animate(btn.querySelector(".ic"), "pop");
          toast(r.changed ? "Cassandra LWT applied + counter updated" : "No change (LWT: row already in that state)");
        } else if (act === "replies") {
          await showReplies(el, cid);
        } else if (act === "reply") {
          const form = el.querySelector(".reply-box");
          form.hidden = !form.hidden;
          if (!form.hidden) form.querySelector("textarea").focus();
        } else if (act === "delete") {
          if (!confirm("Delete this comment, its replies and likes?")) return;
          await api(`/comments/${cid}`, { method: "DELETE" });
          el.style.transition = "opacity .3s, transform .3s"; el.style.opacity = "0"; el.style.transform = "translateX(16px)";
          setTimeout(() => el.remove(), 300);
        }
      } catch (err) { toast(err.message, true); }
    };
    const form = el.querySelector(".reply-box");
    const ta = form.querySelector("textarea");
    form.querySelector('[data-act="cancel-reply"]').onclick = () => { ta.value = ""; form.hidden = true; };
    ta.onkeydown = (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) form.requestSubmit(); };
    form.onsubmit = async (e) => {
      e.preventDefault();
      const body = ta.value.trim(); if (!body) return;
      const b = form.querySelector('[type="submit"]'); b.disabled = true; b.classList.add("busy");
      try {
        await api(`/comments/${cid}/replies`, { method: "POST", body: { user_id: currentUser, body } });
        ta.value = ""; form.hidden = true;
        await showReplies(el, cid);
        toast("Reply written to Cassandra");
      } catch (err) { toast(err.message, true); } finally { b.disabled = false; b.classList.remove("busy"); }
    };
  });
}

async function showReplies(el, cid) {
  const box = el.querySelector(".replies");
  const replies = await api(`/comments/${cid}/replies`);
  box.hidden = false;
  box.innerHTML = replies.length ? replies.map((r, i) => commentHtml(r, i, true)).join("")
    : `<p class="muted">No replies.</p>`;
}

async function channel(id) {
  const c = await api(`/channels/${id}` + (currentUser ? `?user_id=${currentUser}` : ""));
  view.innerHTML = `<div class="channel-hero" style="--h:${hue(c.channel_name)}">${avatar(c.channel_name, "lg")}
      <div><div class="row"><h1>${esc(c.channel_name)}</h1>${badge("vitess", "videos via consistent_lookup vindex")}</div>
      <p class="muted" style="margin:4px 0 0">by @${esc(c.owner)} · ${esc(c.country)} · created ${esc(c.creation_date)}</p></div></div>
    <div class="kpis">
      <div class="kpi"><div class="v" data-count="${c.subscribe_cnt}">0</div><div class="l">subscribers</div></div>
      <div class="kpi"><div class="v" data-count="${c.video_cnt}">0</div><div class="l">videos</div></div>
      <div class="kpi"><div class="v" data-count="${c.total_view_cnt}">0</div><div class="l">total views</div></div></div>
    ${c.description ? `<p style="max-width:760px">${esc(c.description)}</p>` : ""}
    ${c.playlists.length ? `<h2>Playlists</h2><div class="tags">${c.playlists.map((p) =>
      `<span class="tag">${esc(p.title)} · ${p.video_cnt}</span>`).join("")}</div>` : ""}
    <h2>Videos</h2><div class="grid" style="margin-top:0">${c.videos.map((v, i) => videoCard({ ...v, channel_name: c.channel_name }, i)).join("")}</div>`;
}

async function channels() {
  const list = await api("/channels?limit=60");
  view.innerHTML = `<div class="page-head"><h1>Top channels</h1>${badge("vitess", "yt_core.channels")}
      <p class="sub">Ordered by the denormalized <code>subscribe_cnt</code> counter.</p></div>
    <div class="panel table-wrap" style="margin-top:16px;padding:6px 8px"><table><tr><th class="rank">#</th><th>Channel</th><th class="num">Subscribers</th><th class="num">Videos</th><th class="num">Total views</th></tr>
    ${list.map((c, i) => `<tr><td class="rank">${i + 1}</td><td><a class="cell-ch" href="#/channel/${c.channel_id}">${avatar(c.channel_name, "sm")}${esc(c.channel_name)}</a></td>
      <td class="num">${fmt(c.subscribe_cnt)}</td><td class="num">${fmt(c.video_cnt)}</td><td class="num">${fmt(c.total_view_cnt)}</td></tr>`).join("")}
    </table></div>`;
}

async function history() {
  const list = await api(`/users/${currentUser}/history?limit=50`);
  view.innerHTML = `<div class="page-head"><h1>Watch history</h1>
      ${badge("cassandra", "watch_history_by_user · one partition read")}
      <p class="sub">Every playback appends an event. Partition key = user_id, clustering = watched_at DESC: already sorted, no ORDER BY needed.</p></div>
    ${list.length ? `<div class="panel table-wrap" style="margin-top:16px;padding:6px 8px"><table><tr><th>When</th><th>Video</th><th>Channel</th></tr>
    ${list.map((h) => `<tr><td class="muted">${ago(h.watched_at)}</td><td><a href="#/watch/${h.video_id}">${esc(h.video_name)}</a></td>
      <td><span class="cell-ch">${avatar(h.channel_name, "sm")}${esc(h.channel_name)}</span></td></tr>`).join("")}</table></div>`
      : empty("clock", "Empty – watch a video.")}`;
}

async function liked() {
  const d = await api(`/users/${currentUser}/liked?limit=40`);
  view.innerHTML = `<div class="page-head"><h1>Liked videos</h1>
      ${badge("vitess", "ratings: scatter query, idx_ratings_user on each shard")} ${badge("", d.elapsed_ms + " ms")}</div>
    ${d.videos.length ? `<div class="grid">${d.videos.map(videoCard).join("")}</div>` : empty("thumb", "No likes yet.")}`;
}

async function me() {
  const u = await api(`/users/${currentUser}`);
  view.innerHTML = `<div class="channel-hero" style="--h:${hue(u.username)}">${avatar(u.username, "lg")}
      <div><h1>@${esc(u.username)}</h1>
      <p class="muted" style="margin:4px 0 0">${esc(u.email)} · ${esc(u.country)} · joined ${esc(u.join_date)}</p></div></div>
    <h2>My channels</h2>${u.channels.length ? `<div class="tags">${u.channels.map((c) =>
      `<a class="tag" href="#/channel/${c.channel_id}">${esc(c.channel_name)} · ${fmt(c.subscribe_cnt)} subs</a>`).join("")}</div>`
      : `<p class="muted">This user owns no channel yet.</p>
    <a class="btn primary" href="#/new-channel" style="margin-top:4px">${icon("tv")}Create a channel</a>`}
    <h2>Subscriptions (${u.subscriptions.length})</h2>
    ${u.subscriptions.length ? `<div class="panel table-wrap" style="padding:6px 8px"><table><tr><th>Channel</th><th class="num">Subscribers</th><th>Since</th></tr>
    ${u.subscriptions.map((s) => `<tr><td><a class="cell-ch" href="#/channel/${s.channel_id}">${avatar(s.channel_name, "sm")}${esc(s.channel_name)}</a></td>
      <td class="num">${fmt(s.subscribe_cnt)}</td><td class="muted">${ago(s.subscribed_at)}</td></tr>`).join("")}</table></div>`
      : empty("tv", "No subscriptions yet.")}`;
}

async function upload() {
  const [u, cats] = await Promise.all([api(`/users/${currentUser}`), api("/categories")]);
  if (!u.channels.length) {
    view.innerHTML = `<div class="page-head"><h1>Upload</h1></div>
      ${empty("upload", `User #${currentUser} owns no channel yet.`)}
      <p style="text-align:center"><a class="btn primary" href="#/new-channel">${icon("tv")}Create a channel</a></p>`;
    return;
  }
  view.innerHTML = `<div class="page-head"><h1>Upload a video</h1>${badge("vitess", "sharded INSERT")}
      <p class="sub">INSERT into the sharded <code>yt_videos.videos</code>: id from the Vitess sequence, shard chosen by xxhash(video_id),
      lookup row for channel_id written automatically, <code>channels.video_cnt</code> updated in yt_core.</p></div>
    <div class="panel" style="max-width:680px;margin-top:16px"><form id="up" class="form">
      <div class="two">
        <label>Channel <select name="channel_id">${u.channels.map((c) => `<option value="${c.channel_id}">${esc(c.channel_name)}</option>`).join("")}</select></label>
        <label>Category <select name="category_id">${cats.map((c) => `<option value="${c.category_id}">${esc(c.category_name)}</option>`).join("")}</select></label>
      </div>
      <label>Title <input name="video_name" required maxlength="255" placeholder="My awesome video"></label>
      <label>Description <textarea name="description" placeholder="What is it about?"></textarea></label>
      <div class="two">
        <label>Length (seconds) <input name="vid_length" type="number" min="1" value="300"></label>
        <label>Tags <input name="tags" placeholder="sql, vitess, demo"><span class="hint">comma separated</span></label>
      </div>
      <div><button class="primary" id="up-btn">${icon("upload")}Upload</button></div></form></div>`;
  $("#up").onsubmit = async (e) => {
    e.preventDefault();
    const f = new FormData(e.target); const b = $("#up-btn"); b.disabled = true; b.classList.add("busy");
    try {
      const r = await api("/videos", { method: "POST", body: {
        channel_id: Number(f.get("channel_id")), category_id: Number(f.get("category_id")),
        video_name: f.get("video_name"), description: f.get("description"),
        vid_length: Number(f.get("vid_length")),
        tags: String(f.get("tags") || "").split(",").map((s) => s.trim()).filter(Boolean) } });
      toast("Video " + r.video_id + " created"); location.hash = "#/watch/" + r.video_id;
    } catch (err) { toast(err.message, true); } finally { b.disabled = false; b.classList.remove("busy"); }
  };
}

async function newChannel() {
  const u = await api(`/users/${currentUser}`);
  if (u.channels.length) {
    const c = u.channels[0];
    view.innerHTML = `<div class="page-head"><h1>Create a channel</h1></div>
      ${empty("tv", `@${esc(u.username)} already owns the channel “${esc(c.channel_name)}”. One channel per account.`)}
      <p style="text-align:center"><a class="btn primary" href="#/channel/${c.channel_id}">${icon("tv")}Go to my channel</a></p>`;
    return;
  }
  view.innerHTML = `<div class="page-head"><h1>Create a channel</h1>${badge("vitess", "INSERT yt_core.channels")}
      <p class="sub">Unsharded keyspace: the <code>FOREIGN KEY</code> on <code>user_id</code> guarantees the owner exists.
      Owner: <b>@${esc(u.username)}</b> (user #${u.user_id}).</p></div>
    <div class="panel" style="max-width:680px;margin-top:16px"><form id="new-ch" class="form">
      <div class="two">
        <label>Channel name <input name="channel_name" required maxlength="100" placeholder="My channel"></label>
        <label>Country <input name="country" required maxlength="2" minlength="2" pattern="[A-Za-z]{2}"
          value="${esc(u.country || "")}" placeholder="MA"><span class="hint">2-letter code</span></label>
      </div>
      <label>Description <textarea name="description" maxlength="1000" placeholder="What is this channel about?"></textarea></label>
      <div><button class="primary" id="ch-btn">${icon("tv")}Create channel</button></div></form></div>`;
  $("#new-ch").onsubmit = async (e) => {
    e.preventDefault();
    const f = new FormData(e.target); const b = $("#ch-btn"); b.disabled = true; b.classList.add("busy");
    try {
      const r = await api("/channels", { method: "POST", body: {
        user_id: currentUser, channel_name: f.get("channel_name"),
        description: f.get("description"), country: String(f.get("country")).toUpperCase() } });
      toast(`Channel “${r.channel_name}” created (id ${r.channel_id})`);
      await refreshChannelLink();
      location.hash = "#/channel/" + r.channel_id;
    } catch (err) { toast(err.message, true); } finally { b.disabled = false; b.classList.remove("busy"); }
  };
}

// ------------------------------------------------------------------ lab ---
function labCard(id, i, ic, title, tools, desc = "") {
  return `<div class="panel" id="${id}" style="--i:${i}"><div class="panel-head"><span class="lab-ic">${icon(ic)}</span><h3>${title}</h3>
    <span class="spacer"></span>${tools}</div>${desc ? `<p class="muted" style="margin:0">${desc}</p>` : ""}<div class="out"></div></div>`;
}

async function lab() {
  view.innerHTML = `<div class="page-head"><h1>Lab – proofs for the demo</h1>
      <p class="sub">Each card runs a real query against the running databases.</p></div>
    <div class="lab-grid">
      ${labCard("lab-health", 0, "db", "Databases", "", "")}
      ${labCard("lab-stats", 1, "layers", "Data volume", "", "")}
      ${labCard("lab-index", 2, "bolt", "Index benchmark", `${badge("vitess", "DROP / CREATE INDEX")}<button class="primary" data-run="index">Run</button>`,
        "“Videos liked by user X” on the <code>ratings</code> table of one shard, without then with <code>idx_ratings_user</code>.")}
      ${labCard("lab-search", 3, "search", "Search index benchmark", `${badge("vitess", "B-tree · FULLTEXT")}<button class="primary" data-run="search">Run</button>`,
        "Video search fields: title prefix without / with <code>idx_videos_name</code>, and word search <code>LIKE '%word%'</code> vs the <code>FULLTEXT</code> index. Plans from <code>EXPLAIN ANALYZE</code>.")}
      ${labCard("lab-viral", 4, "bolt", "Viral video isolation", `${badge("redis", "counters")} ${badge("cassandra", "partitions")}<button class="primary" data-run="viral">Simulate</button>`,
        "2,000 views + 200 comments hit the most viewed video: where does the load go?")}
      ${labCard("lab-cache", 5, "chart", "Cache benchmark", `${badge("redis", "cache-aside")}<button class="primary" data-run="cache">Run</button>`,
        "Read 50 video pages: (a) Vitess only, (b) cache cold, (c) cache warm.")}
      ${labCard("lab-routing", 6, "route", "Vitess query routing", `<select id="routing-ex"></select><button class="primary" data-run="routing">Explain</button>`,
        "<code>VEXPLAIN QUERIES</code>: the exact queries VTGate sent, and to which shard.")}
      ${labCard("lab-shards", 7, "grid", "Shard distribution", `<button data-run="shards">Refresh</button>`, "")}
      ${labCard("lab-integrity", 8, "shield", "Integrity & ACID", `${badge("vitess", "FK · CHECK · ROLLBACK")}<button class="primary" data-run="integrity">Run</button>`, "")}
      ${labCard("lab-redis", 9, "layers", "Redis inspector", `<input id="redis-vid" placeholder="video id" size="8"><button data-run="redis">Inspect</button><button data-run="flush">Flush now</button>`,
        "Keys of one video, the write-behind queue, and what MySQL has persisted.")}
    </div>`;
  $("#lab-health .out").innerHTML = $("#lab-stats .out").innerHTML = `<div class="skel line"></div><div class="skel line w60"></div><div class="skel line w40"></div>`;

  api("/lab/health").then((h) => { $("#lab-health .out").innerHTML = `<table>
    <tr><td><span class="dot vitess"></span>Vitess (MySQL)</td><td class="ok">${esc(h.vitess)}</td></tr>
    <tr><td><span class="dot redis"></span>Redis</td><td class="ok">${esc(h.redis)}</td></tr>
    <tr><td><span class="dot cassandra"></span>Cassandra</td><td class="ok">${esc(h.cassandra)}</td></tr></table>`; })
    .catch((e) => { $("#lab-health .out").innerHTML = `<p class="bad">${esc(e.message)}</p>`; });
  loadStats();
  runLab("shards");
  const ex = await api("/lab/routing?example=by_video_id").catch(() => null);
  if (ex) {
    $("#routing-ex").innerHTML = Object.entries(ex.examples).map(([k, label]) =>
      `<option value="${k}">${esc(label)}</option>`).join("");
    renderRouting(ex);
  }
  view.querySelectorAll("[data-run]").forEach((b) => (b.onclick = () => runLab(b.dataset.run, b)));
}

async function loadStats() {
  const s = await api("/lab/stats");
  const rows = (o) => Object.entries(o).map(([k, v]) => `<tr><td><code>${esc(k)}</code></td><td class="num" data-count="${Number(v) || 0}">${fmt(v)}</td></tr>`).join("");
  const out = $("#lab-stats .out");
  out.innerHTML = `<table>
    <tr><th colspan="2"><span class="dot vitess"></span>Vitess</th></tr>${rows(s.vitess)}
    <tr><th colspan="2"><span class="dot cassandra"></span>Cassandra</th></tr>${rows(s.cassandra)}
    <tr><th colspan="2"><span class="dot redis"></span>Redis</th></tr>
    <tr><td>keys</td><td class="num">${fmt(s.redis.keys)}</td></tr>
    <tr><td>memory</td><td class="num">${esc(s.redis.used_memory)}</td></tr>
    <tr><td>hit ratio (hits / misses)</td><td class="num">${s.redis.hit_ratio ?? "–"} (${fmt(s.redis.keyspace_hits)} / ${fmt(s.redis.keyspace_misses)})</td></tr>
    <tr><td>videos waiting for flush</td><td class="num">${fmt(s.redis.dirty_videos_waiting_flush)}</td></tr></table>`;
  countUp(out);
}

function bars(items, unit = "ms") {
  const max = Math.max(...items.map((i) => i.v), 0.001);
  return `<div class="barchart">${items.map((i) => `<div class="b"><span>${esc(i.l)}</span>
    <div class="track"><div class="fill ${i.good ? "good" : ""}" style="width:${Math.max(1, (i.v / max) * 100)}%"></div></div>
    <span class="num">${i.v} ${unit}</span></div>`).join("")}</div>`;
}

function analyze(title, res) {
  return res.explain_analyze ? `<details><summary class="muted">${esc(title)}</summary><pre>${esc(res.explain_analyze)}</pre></details>` : "";
}

function renderRouting(r) {
  $("#lab-routing .out").innerHTML = `<p><b>${esc(r.label)}</b></p><pre>${esc(r.sql)}</pre>
    <p>Shards touched: ${r.shards_touched.map((s) => badge("vitess", s)).join(" ")}</p>
    <div class="table-wrap"><table><tr><th>#</th><th>keyspace</th><th>shard</th><th>query sent by VTGate</th></tr>
    ${r.queries_sent.map((q) => `<tr><td>${esc(q["#"])}</td><td>${esc(q.keyspace)}</td><td>${esc(q.shard)}</td><td><code>${esc(q.query)}</code></td></tr>`).join("")}</table></div>
    <details><summary class="muted">VEXPLAIN PLAN (JSON)</summary><pre>${esc(JSON.stringify(r.plan, null, 2))}</pre></details>`;
}

async function runLab(what, btn) {
  if (btn) { btn.disabled = true; btn.classList.add("busy"); }
  try {
    if (what === "index") {
      const r = await api("/lab/index-benchmark?runs=30", { method: "POST" });
      const ex = (e) => `type=<b>${esc(e.type)}</b> key=<b>${esc(e.key ?? "NULL")}</b> rows=${fmt(e.rows)} ${esc(e.Extra ?? "")}`;
      $("#lab-index .out").innerHTML = bars([
        { l: "without index", v: r.without_index.avg_ms },
        { l: "with index", v: r.with_index.avg_ms, good: true }]) +
        `<p class="big-win"><b class="ok">${r.speedup}× faster</b> · ${fmt(r.with_index.rows_in_shard)} rows in shard -80 · index built in ${fmt(r.index_build_ms)} ms</p>
        <p class="muted">EXPLAIN without: ${ex(r.without_index.explain)}<br>EXPLAIN with: ${ex(r.with_index.explain)}</p>
        <pre>${esc(r.ddl)}</pre>${analyze("EXPLAIN ANALYZE with the index", r.with_index)}`;
    } else if (what === "search") {
      const r = await api("/lab/search-benchmark?runs=3", { method: "POST" });
      const p = r.prefix, f = r.fulltext;
      $("#lab-search .out").innerHTML = `<p><b>1. Title prefix</b> <code>video_name LIKE 'Recipe%'</code></p>` +
        bars([{ l: "no index (full scan)", v: p.without_index.avg_ms },
              { l: "idx_videos_name", v: p.with_index.avg_ms, good: true }]) +
        `<p class="big-win"><b class="ok">${p.speedup}× faster</b> · EXPLAIN type ${esc(p.without_index.explain.type)} → ${esc(p.with_index.explain.type)} · index built in ${fmt(p.index_build_ms)} ms</p>
        <p><b>2. Word search</b> (${r.terms.length} words)</p>` +
        bars([{ l: "LIKE '%word%' (scan)", v: f.like_scan.avg_ms },
              { l: "FULLTEXT MATCH", v: f.fulltext_index.avg_ms, good: true }]) +
        `<p class="big-win"><b class="ok">${f.speedup}× faster</b> · ${fmt(f.fulltext_index.rows_in_shard)} videos in shard -80</p>
        ${analyze("EXPLAIN ANALYZE prefix, no index", p.without_index)}${analyze("EXPLAIN ANALYZE prefix, with index", p.with_index)}
        ${analyze("EXPLAIN ANALYZE LIKE scan", f.like_scan)}${analyze("EXPLAIN ANALYZE FULLTEXT", f.fulltext_index)}`;
    } else if (what === "viral") {
      const r = await api("/lab/viral-simulation?views=2000&comments=200", { method: "POST" });
      const v = r.views, maxRows = Math.max(...r.comments.partitions.map((x) => x.rows), 1);
      $("#lab-viral .out").innerHTML = `<p><b>${esc(r.video.video_name)}</b> (id ${r.video.video_id}) lives on Vitess shard ${badge("vitess", r.video.vitess_shard)}; the other shard received nothing.</p>
        <table>
          <tr><td>${badge("redis", "Redis")} views absorbed</td><td class="num">${fmt(v.sent)} in ${fmt(v.elapsed_ms)} ms (${fmt(v.views_per_second)}/s)</td></tr>
          <tr><td>${badge("vitess", "MySQL")} UPDATEs for these views</td><td class="num ok">${v.mysql_writes} instead of ${fmt(v.mysql_writes_without_redis)}</td></tr>
          <tr><td>MySQL view_cnt before → during → after flush</td><td class="num">${fmt(v.mysql_view_cnt_before)} → ${fmt(v.mysql_view_cnt_during_burst)} → ${fmt(v.mysql_view_cnt_after_flush)}</td></tr>
          <tr><td>${badge("vitess", "MySQL")} reads for ${r.page_reads.page_loads} page loads</td><td class="num ok">${r.page_reads.mysql_reads}</td></tr>
        </table>
        <p><b>${badge("cassandra", "Cassandra")} ${fmt(r.comments.sent)} comments in ${fmt(r.comments.elapsed_ms)} ms</b>, partition key <code>${esc(r.comments.partition_key)}</code>:</p>` +
        bars(r.comments.partitions.map((x) => ({ l: x.partition, v: x.rows, good: true })), "rows");
    } else if (what === "cache") {
      const r = await api("/lab/cache-benchmark?videos=50", { method: "POST" });
      $("#lab-cache .out").innerHTML = bars([
        { l: "(a) Vitess, no cache", v: r.a_no_cache.avg_ms },
        { l: "(b) cache miss", v: r.b_cache_miss.avg_ms },
        { l: "(c) cache hit", v: r.c_cache_hit.avg_ms, good: true }]) +
        `<p class="big-win"><b class="ok">${r.speedup_hit_vs_db}× faster</b> on a hit · DB reads: miss ${r.b_cache_miss.db_reads}, hit ${r.c_cache_hit.db_reads}</p>`;
      loadStats();
    } else if (what === "routing") {
      renderRouting(await api("/lab/routing?example=" + $("#routing-ex").value));
    } else if (what === "shards") {
      const r = await api("/lab/shards");
      const tables = Object.keys(Object.values(r)[0] || {});
      const out = $("#lab-shards .out");
      out.innerHTML = `<table><tr><th>table</th>${Object.keys(r).map((s) => `<th class="num">shard ${esc(s)}</th>`).join("")}</tr>
        ${tables.map((t) => `<tr><td><code>${esc(t)}</code></td>${Object.values(r).map((c) => `<td class="num" data-count="${Number(c[t]) || 0}">${fmt(c[t])}</td>`).join("")}</tr>`).join("")}</table>
        <p class="muted">xxhash(video_id) spreads videos evenly; ratings/video_tags follow their video (co-located). categories is a reference table: full copy on each shard.</p>`;
      countUp(out);
    } else if (what === "integrity") {
      const r = await api("/lab/integrity-demo", { method: "POST" });
      $("#lab-integrity .out").innerHTML = `<table>${r.map((t) => {
        const ok = t.rejected ?? t.rolled_back;
        return `<tr><td>${esc(t.test)}</td><td class="${ok ? "ok" : "bad"}">${ok ? "✔ protected" : "✘ NOT protected"}</td></tr>
          <tr><td colspan="2" class="muted"><code>${esc(t.mysql_error ?? t.error ?? "")}</code>
          ${t.subscribe_cnt_before !== undefined ? `<br>subscribe_cnt before ${t.subscribe_cnt_before}, after ${t.subscribe_cnt_after}, row kept: ${t.subscription_row_kept}` : ""}</td></tr>`;
      }).join("")}</table>`;
    } else if (what === "redis" || what === "flush") {
      if (what === "flush") { const f = await api("/lab/flush", { method: "POST" });
        toast(`Write-behind: ${f.videos_flushed} video(s) written to MySQL`); }
      const vid = $("#redis-vid").value || (location.hash.match(/\d+/) || [])[0];
      if (!vid) { toast("Enter a video id (open a video first)", true); return; }
      $("#lab-redis .out").innerHTML = `<pre>${esc(JSON.stringify(await api("/lab/redis/" + vid), null, 2))}</pre>`;
    }
  } catch (e) { toast(e.message, true); } finally { if (btn) { btn.disabled = false; btn.classList.remove("busy"); } }
}

// ---------------------------------------------------------------- start ---
hydrateIcons();
paintThemeButton();
matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", paintThemeButton);
loadUsers().catch((e) => toast("Cannot load users: " + e.message, true)).finally(route);
