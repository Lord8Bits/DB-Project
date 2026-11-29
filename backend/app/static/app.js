// DBTube – single-page UI for the data-layer demo. No framework, no build.
// Every screen shows which database answered (Vitess / Redis / Cassandra).
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const view = $("#view");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n) => Number(n ?? 0).toLocaleString();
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

// ---------------------------------------------------------------- state ---
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* ignore */ } },
};
let currentUser = store.get("userId", null);
// one playback session id per browser tab: Redis counts one view per session
const sessionId = (crypto.randomUUID ? crypto.randomUUID() : String(Math.random())).slice(0, 32);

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
  t.textContent = msg; t.className = "toast" + (error ? " error" : ""); t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), 3500);
}

function badge(kind, text) { return `<span class="badge ${kind}">${esc(text)}</span>`; }

function videoCard(v) {
  return `<a class="card" href="#/watch/${v.video_id}">
    <div class="thumb"><img loading="lazy" src="${esc(v.thumbnail)}" alt="">
      <span class="duration">${dur(v.vid_length)}</span></div>
    <div class="title">${esc(v.video_name)}</div>
    <div class="meta">${esc(v.channel_name ?? "")}</div>
    <div class="meta">${fmt(v.view_cnt)} views · ${ago(v.upload_date)}</div></a>`;
}

// ---------------------------------------------------------------- users ---
async function loadUsers() {
  const sel = $("#user-select");
  const users = await api("/users?limit=40");
  if (!currentUser && users.length) { currentUser = users[0].user_id; store.set("userId", currentUser); }
  const opts = users.map((u) => `<option value="${u.user_id}">#${u.user_id} ${esc(u.username)}</option>`);
  if (currentUser && !users.some((u) => u.user_id === currentUser))
    opts.unshift(`<option value="${currentUser}">#${currentUser}</option>`);
  sel.innerHTML = opts.join("") || `<option value="">(no users – run the seed)</option>`;
  sel.value = currentUser ?? "";
  sel.onchange = () => { currentUser = Number(sel.value); store.set("userId", currentUser); route(); };
}

// --------------------------------------------------------------- router ---
const routes = [
  [/^#?\/?$/, home],
  [/^#\/search\/(.+)$/, (q) => search(decodeURIComponent(q))],
  [/^#\/watch\/(\d+)$/, (id) => watch(Number(id))],
  [/^#\/channel\/(\d+)$/, (id) => channel(Number(id))],
  [/^#\/channels$/, channels],
  [/^#\/history$/, history],
  [/^#\/liked$/, liked],
  [/^#\/me$/, me],
  [/^#\/upload$/, upload],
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
      view.innerHTML = `<p class="muted">Loading…</p>`;
      try { await fn(...m.slice(1)); }
      catch (e) { view.innerHTML = `<div class="panel"><h3>Error</h3><p class="bad">${esc(e.message)}</p>
        <p class="muted">Is the stack running and seeded? <code>docker compose exec app python -m scripts.seed</code></p></div>`; }
      window.scrollTo(0, 0);
      return;
    }
  }
  view.innerHTML = "<p>Not found</p>";
}
window.addEventListener("hashchange", route);
$("#search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const q = $("#search-input").value.trim();
  if (q.length >= 2) location.hash = "#/search/" + encodeURIComponent(q);
});

// ---------------------------------------------------------------- pages ---
async function home() {
  const d = await api("/videos/trending?limit=24");
  view.innerHTML = `<div class="row"><h1>Trending</h1>
      ${badge(d.source === "cache" ? "hit" : "miss", d.source === "cache" ? "Redis HIT" : "Vitess scatter query (cache MISS)")}
      ${badge("", d.elapsed_ms + " ms")}<span class="spacer"></span>
      <span class="muted">List cached 30 s in Redis (<code>cache:trending:24</code>) – reload to see the hit.</span></div>
    <div class="grid" style="margin-top:14px">${d.videos.map(videoCard).join("")}</div>`;
}

async function search(q) {
  $("#search-input").value = q;
  const d = await api("/videos/search?q=" + encodeURIComponent(q));
  view.innerHTML = `<div class="row"><h1>Results for “${esc(q)}”</h1>
      ${badge("vitess", "FULLTEXT · scatter to all shards")} ${badge("", d.elapsed_ms + " ms")}</div>
    ${d.videos.length ? `<div class="grid" style="margin-top:14px">${d.videos.map(videoCard).join("")}</div>`
      : `<p class="muted">No video matches (MySQL FULLTEXT ignores very common and very short words).</p>`}`;
}

async function watch(id) {
  const [v, related] = await Promise.all([
    api(`/videos/${id}` + (currentUser ? `?user_id=${currentUser}` : "")),
    api("/videos/trending?limit=12"),
  ]);
  const m = v.metadata;
  view.innerHTML = `<div class="watch"><div>
      <div class="player"><img src="https://picsum.photos/seed/yt${m.video_id}/960/540" alt="">
        <div class="bar" id="bar"></div><div class="overlay" id="overlay">Playing… a view is counted after 5 s</div></div>
      <h1 style="margin-top:12px" id="vtitle">${esc(m.video_name)}</h1>
      <div class="row" style="margin-top:6px">
        <a href="#/channel/${m.channel_id}"><b>${esc(m.channel_name)}</b></a>
        <button id="sub-btn">Subscribe</button>
        <span class="spacer"></span>
        <span class="badge" id="views">${fmt(v.views)} views</span>
        <button id="like-btn" class="${v.liked ? "on" : ""}">👍 <span id="likes">${fmt(v.likes)}</span></button>
        <button id="edit-btn" title="UPDATE in Vitess + cache invalidation">✏️ Edit title</button>
      </div>
      <div class="row" style="margin-top:8px">
        ${badge(v.source === "cache" ? "hit" : "miss", v.source === "cache" ? "metadata: Redis HIT" : "metadata: Vitess (cache MISS → now cached)")}
        ${badge("", v.elapsed_ms + " ms")}
        ${badge("redis", "views/likes: Redis hash video:{" + id + "}:stats")}
        ${badge("vitess", m.category_name)}
      </div>
      <div class="panel" style="margin-top:12px">
        <div class="muted">Uploaded ${esc(m.upload_date)} · ${dur(m.vid_length)}</div>
        <p style="white-space:pre-line">${esc(m.description)}</p>
        <div class="tags">${(m.tags || []).map((t) => `<span class="tag">#${esc(t)}</span>`).join("")}</div>
      </div>
      <div class="panel"><div class="row"><h3>Comments</h3>${badge("cassandra", "Cassandra · comments_by_video")}</div>
        <textarea id="c-body" placeholder="Add a comment as user #${currentUser ?? "?"}"></textarea>
        <div class="row" style="margin-top:6px"><span class="spacer"></span><button class="primary" id="c-send">Comment</button></div>
        <div id="comments"><p class="muted">Loading…</p></div>
      </div>
    </div>
    <aside class="side-list"><h3>Up next</h3>${related.videos.filter((r) => r.video_id !== id)
      .map((r) => `<a class="item" href="#/watch/${r.video_id}"><div class="thumb"><img loading="lazy" src="${esc(r.thumbnail)}" alt=""></div>
        <div><div class="title">${esc(r.video_name)}</div><div class="muted">${esc(r.channel_name)}<br>${fmt(r.view_cnt)} views</div></div></a>`).join("")}
    </aside></div>`;

  // subscribe state
  const ch = await api(`/channels/${m.channel_id}` + (currentUser ? `?user_id=${currentUser}` : ""));
  setSub(ch.subscribed, ch.subscribe_cnt);
  $("#sub-btn").onclick = async () => {
    try {
      const r = $("#sub-btn").dataset.on === "1"
        ? await api(`/channels/${m.channel_id}/subscribe/${currentUser}`, { method: "DELETE" })
        : await api(`/channels/${m.channel_id}/subscribe`, { method: "POST", body: { user_id: currentUser } });
      setSub(r.subscribed, r.subscribe_cnt);
      toast("Transaction committed: subscriptions row + channels.subscribe_cnt");
    } catch (e) { toast(e.message, true); }
  };
  function setSub(on, n) {
    const b = $("#sub-btn"); b.dataset.on = on ? "1" : "0";
    b.className = on ? "on" : "primary"; b.textContent = `${on ? "Subscribed" : "Subscribe"} · ${fmt(n)}`;
  }

  // like / unlike (event id reused if the request is retried)
  $("#like-btn").onclick = async () => {
    const btn = $("#like-btn"); btn.disabled = true;
    const eventId = (crypto.randomUUID ? crypto.randomUUID() : String(Math.random())).replace(/-/g, "");
    try {
      const r = btn.classList.contains("on")
        ? await api(`/videos/${id}/like/${currentUser}?event_id=${eventId}`, { method: "DELETE" })
        : await api(`/videos/${id}/like`, { method: "POST", body: { user_id: currentUser, event_id: eventId } });
      if (r.applied || r.reason === "no_change") btn.classList.toggle("on");
      $("#likes").textContent = fmt(r.likes);
      toast(r.applied ? "MySQL ratings row written, Redis counter updated (Lua)" : "No change: " + r.reason);
    } catch (e) { toast(e.message, true); } finally { btn.disabled = false; }
  };

  $("#edit-btn").onclick = async () => {
    const name = prompt("New title (UPDATE yt_videos.videos + DEL cache key):", m.video_name);
    if (!name) return;
    try { await api(`/videos/${id}`, { method: "PATCH", body: { video_name: name } });
      toast("Updated in Vitess, Redis cache invalidated"); route(); }
    catch (e) { toast(e.message, true); }
  };

  // simulated playback -> qualified view after 5 s
  let t = 0;
  playbackTimer = setInterval(async () => {
    t += 0.25; $("#bar").style.width = Math.min(100, t * 20) + "%";
    if (t >= 5) {
      clearInterval(playbackTimer);
      try {
        const r = await api(`/videos/${id}/view`, { method: "POST", body: { user_id: currentUser, session_id: sessionId } });
        $("#views").textContent = fmt(r.views) + " views";
        $("#overlay").textContent = r.counted ? "View counted (Redis Lua script) + history event (Cassandra)"
          : "Already counted for this session (Redis SET NX) – history event still logged";
      } catch (e) { $("#overlay").textContent = e.message; }
    }
  }, 250);

  // comments
  $("#c-send").onclick = async () => {
    const body = $("#c-body").value.trim(); if (!body) return;
    try { await api(`/videos/${id}/comments`, { method: "POST", body: { user_id: currentUser, body } });
      $("#c-body").value = ""; loadComments(id); } catch (e) { toast(e.message, true); }
  };
  loadComments(id);
}

async function loadComments(videoId) {
  const box = $("#comments");
  const list = await api(`/videos/${videoId}/comments?limit=30`);
  if (!list.length) { box.innerHTML = `<p class="muted">No comments yet.</p>`; return; }
  box.innerHTML = list.map((c) => `<div class="comment" data-id="${c.comment_id}">
      <span class="who">@${esc(c.author_name)}</span> <span class="when">${ago(c.created_at)}</span>
      <div>${esc(c.body)}</div>
      <div class="actions"><button data-act="like">👍 ${fmt(c.likes)}</button>
        <button data-act="unlike">👎</button>
        <button data-act="replies">Replies</button><button data-act="reply">Reply</button>
        ${c.user_id === currentUser ? `<button data-act="delete">Delete</button>` : ""}</div>
      <div class="replies" hidden></div></div>`).join("");
  box.querySelectorAll(".comment").forEach((el) => {
    const cid = el.dataset.id;
    el.querySelector(".actions").onclick = async (e) => {
      const act = e.target.dataset.act; if (!act) return;
      try {
        if (act === "like" || act === "unlike") {
          const r = act === "like"
            ? await api(`/comments/${cid}/likes`, { method: "POST", body: { user_id: currentUser } })
            : await api(`/comments/${cid}/likes/${currentUser}`, { method: "DELETE" });
          el.querySelector('[data-act="like"]').textContent = "👍 " + fmt(r.likes);
          toast(r.changed ? "Cassandra LWT applied + counter updated" : "No change (LWT: row already in that state)");
        } else if (act === "replies") {
          await showReplies(el, cid);
        } else if (act === "reply") {
          const body = prompt("Reply:"); if (!body) return;
          await api(`/comments/${cid}/replies`, { method: "POST", body: { user_id: currentUser, body } });
          await showReplies(el, cid);
        } else if (act === "delete") {
          if (!confirm("Delete this comment, its replies and likes?")) return;
          await api(`/comments/${cid}`, { method: "DELETE" }); el.remove();
        }
      } catch (err) { toast(err.message, true); }
    };
  });
}

async function showReplies(el, cid) {
  const box = el.querySelector(".replies");
  const replies = await api(`/comments/${cid}/replies`);
  box.hidden = false;
  box.innerHTML = replies.length ? replies.map((r) => `<div class="comment"><span class="who">@${esc(r.author_name)}</span>
    <span class="when">${ago(r.created_at)}</span><div>${esc(r.body)}</div></div>`).join("")
    : `<p class="muted">No replies.</p>`;
}

async function channel(id) {
  const c = await api(`/channels/${id}` + (currentUser ? `?user_id=${currentUser}` : ""));
  view.innerHTML = `<div class="row"><h1>${esc(c.channel_name)}</h1>
      ${badge("vitess", "videos via consistent_lookup vindex")}</div>
    <p class="muted">by @${esc(c.owner)} · ${esc(c.country)} · created ${esc(c.creation_date)}</p>
    <div class="kpis" style="max-width:640px">
      <div class="kpi"><div class="v">${fmt(c.subscribe_cnt)}</div><div class="l">subscribers</div></div>
      <div class="kpi"><div class="v">${fmt(c.video_cnt)}</div><div class="l">videos</div></div>
      <div class="kpi"><div class="v">${fmt(c.total_view_cnt)}</div><div class="l">total views</div></div></div>
    <p>${esc(c.description ?? "")}</p>
    ${c.playlists.length ? `<h2>Playlists</h2><div class="tags">${c.playlists.map((p) =>
      `<span class="tag">${esc(p.title)} · ${p.video_cnt}</span>`).join("")}</div>` : ""}
    <h2>Videos</h2><div class="grid">${c.videos.map((v) => videoCard({ ...v, channel_name: c.channel_name })).join("")}</div>`;
}

async function channels() {
  const list = await api("/channels?limit=60");
  view.innerHTML = `<h1>Top channels</h1><p class="muted">yt_core.channels ordered by the denormalized <code>subscribe_cnt</code>.</p>
    <div class="panel"><table><tr><th>Channel</th><th class="num">Subscribers</th><th class="num">Videos</th><th class="num">Total views</th></tr>
    ${list.map((c) => `<tr><td><a href="#/channel/${c.channel_id}">${esc(c.channel_name)}</a></td>
      <td class="num">${fmt(c.subscribe_cnt)}</td><td class="num">${fmt(c.video_cnt)}</td><td class="num">${fmt(c.total_view_cnt)}</td></tr>`).join("")}
    </table></div>`;
}

async function history() {
  const list = await api(`/users/${currentUser}/history?limit=50`);
  view.innerHTML = `<div class="row"><h1>Watch history</h1>
      ${badge("cassandra", "watch_history_by_user · one partition read")}</div>
    <p class="muted">Every playback appends an event. Partition key = user_id, clustering = watched_at DESC: already sorted, no ORDER BY needed.</p>
    <div class="panel"><table><tr><th>When</th><th>Video</th><th>Channel</th></tr>
    ${list.map((h) => `<tr><td>${ago(h.watched_at)}</td><td><a href="#/watch/${h.video_id}">${esc(h.video_name)}</a></td>
      <td>${esc(h.channel_name)}</td></tr>`).join("") || `<tr><td colspan="3" class="muted">Empty – watch a video.</td></tr>`}</table></div>`;
}

async function liked() {
  const d = await api(`/users/${currentUser}/liked?limit=40`);
  view.innerHTML = `<div class="row"><h1>Liked videos</h1>
      ${badge("vitess", "ratings: scatter query, idx_ratings_user on each shard")} ${badge("", d.elapsed_ms + " ms")}</div>
    <div class="grid" style="margin-top:14px">${d.videos.map(videoCard).join("") || `<p class="muted">No likes yet.</p>`}</div>`;
}

async function me() {
  const u = await api(`/users/${currentUser}`);
  view.innerHTML = `<h1>@${esc(u.username)}</h1>
    <p class="muted">${esc(u.email)} · ${esc(u.country)} · joined ${esc(u.join_date)}</p>
    <h2>My channels</h2>${u.channels.length ? `<div class="tags">${u.channels.map((c) =>
      `<a class="tag" href="#/channel/${c.channel_id}">${esc(c.channel_name)} · ${fmt(c.subscribe_cnt)} subs</a>`).join("")}</div>`
      : `<p class="muted">This user owns no channel (pick another user to upload).</p>`}
    <h2>Subscriptions (${u.subscriptions.length})</h2>
    <div class="panel"><table><tr><th>Channel</th><th class="num">Subscribers</th><th>Since</th></tr>
    ${u.subscriptions.map((s) => `<tr><td><a href="#/channel/${s.channel_id}">${esc(s.channel_name)}</a></td>
      <td class="num">${fmt(s.subscribe_cnt)}</td><td>${ago(s.subscribed_at)}</td></tr>`).join("")}</table></div>`;
}

async function upload() {
  const [u, cats] = await Promise.all([api(`/users/${currentUser}`), api("/categories")]);
  if (!u.channels.length) {
    view.innerHTML = `<h1>Upload</h1><p class="muted">User #${currentUser} owns no channel. Pick another user in “Acting as”.</p>`;
    return;
  }
  view.innerHTML = `<h1>Upload a video</h1>
    <p class="muted">INSERT into the sharded <code>yt_videos.videos</code>: id from the Vitess sequence, shard chosen by xxhash(video_id),
      lookup row for channel_id written automatically, <code>channels.video_cnt</code> updated in yt_core.</p>
    <div class="panel" style="max-width:640px"><form id="up" style="display:grid;gap:10px">
      <label>Channel <select name="channel_id">${u.channels.map((c) => `<option value="${c.channel_id}">${esc(c.channel_name)}</option>`).join("")}</select></label>
      <label>Category <select name="category_id">${cats.map((c) => `<option value="${c.category_id}">${esc(c.category_name)}</option>`).join("")}</select></label>
      <label>Title <input name="video_name" required maxlength="255" style="width:100%"></label>
      <label>Description <textarea name="description"></textarea></label>
      <label>Length (seconds) <input name="vid_length" type="number" min="1" value="300"></label>
      <label>Tags (comma separated) <input name="tags" style="width:100%"></label>
      <div><button class="primary">Upload</button></div></form></div>`;
  $("#up").onsubmit = async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    try {
      const r = await api("/videos", { method: "POST", body: {
        channel_id: Number(f.get("channel_id")), category_id: Number(f.get("category_id")),
        video_name: f.get("video_name"), description: f.get("description"),
        vid_length: Number(f.get("vid_length")),
        tags: String(f.get("tags") || "").split(",").map((s) => s.trim()).filter(Boolean) } });
      toast("Video " + r.video_id + " created"); location.hash = "#/watch/" + r.video_id;
    } catch (err) { toast(err.message, true); }
  };
}

// ------------------------------------------------------------------ lab ---
async function lab() {
  view.innerHTML = `<h1>Lab – proofs for the demo</h1>
    <p class="muted">Each card runs a real query against the running databases.</p>
    <div class="lab-grid">
      <div class="panel" id="lab-health"><h3>Databases</h3><p class="muted">…</p></div>
      <div class="panel" id="lab-stats"><h3>Data volume</h3><p class="muted">…</p></div>
      <div class="panel" id="lab-index"><div class="row"><h3>Index benchmark</h3>${badge("vitess", "DROP / CREATE INDEX")}<span class="spacer"></span><button class="primary" data-run="index">Run</button></div>
        <p class="muted">“Videos liked by user X” on the <code>ratings</code> table of one shard, without then with <code>idx_ratings_user</code>.</p><div class="out"></div></div>
      <div class="panel" id="lab-cache"><div class="row"><h3>Cache benchmark</h3>${badge("redis", "cache-aside")}<span class="spacer"></span><button class="primary" data-run="cache">Run</button></div>
        <p class="muted">Read 50 video pages: (a) Vitess only, (b) cache cold, (c) cache warm.</p><div class="out"></div></div>
      <div class="panel" id="lab-routing"><div class="row"><h3>Vitess query routing</h3><select id="routing-ex"></select><button class="primary" data-run="routing">Explain</button></div>
        <p class="muted"><code>VEXPLAIN QUERIES</code>: the exact queries VTGate sent, and to which shard.</p><div class="out"></div></div>
      <div class="panel" id="lab-shards"><div class="row"><h3>Shard distribution</h3><span class="spacer"></span><button data-run="shards">Refresh</button></div><div class="out"></div></div>
      <div class="panel" id="lab-integrity"><div class="row"><h3>Integrity & ACID</h3>${badge("vitess", "FK · CHECK · ROLLBACK")}<span class="spacer"></span><button class="primary" data-run="integrity">Run</button></div><div class="out"></div></div>
      <div class="panel" id="lab-redis"><div class="row"><h3>Redis inspector</h3><input id="redis-vid" placeholder="video id" size="8"><button data-run="redis">Inspect</button><button data-run="flush">Flush now</button></div>
        <p class="muted">Keys of one video, the write-behind queue, and what MySQL has persisted.</p><div class="out"></div></div>
    </div>`;

  api("/lab/health").then((h) => { $("#lab-health").innerHTML = `<h3>Databases</h3><table>
    <tr><td><span class="dot vitess"></span>Vitess (MySQL)</td><td>${esc(h.vitess)}</td></tr>
    <tr><td><span class="dot redis"></span>Redis</td><td>${esc(h.redis)}</td></tr>
    <tr><td><span class="dot cassandra"></span>Cassandra</td><td>${esc(h.cassandra)}</td></tr></table>`; })
    .catch((e) => { $("#lab-health").innerHTML += `<p class="bad">${esc(e.message)}</p>`; });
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
  const rows = (o) => Object.entries(o).map(([k, v]) => `<tr><td><code>${esc(k)}</code></td><td class="num">${fmt(v)}</td></tr>`).join("");
  $("#lab-stats").innerHTML = `<h3>Data volume</h3><table>
    <tr><th colspan="2"><span class="dot vitess"></span>Vitess</th></tr>${rows(s.vitess)}
    <tr><th colspan="2"><span class="dot cassandra"></span>Cassandra</th></tr>${rows(s.cassandra)}
    <tr><th colspan="2"><span class="dot redis"></span>Redis</th></tr>
    <tr><td>keys</td><td class="num">${fmt(s.redis.keys)}</td></tr>
    <tr><td>memory</td><td class="num">${esc(s.redis.used_memory)}</td></tr>
    <tr><td>hit ratio (hits / misses)</td><td class="num">${s.redis.hit_ratio ?? "–"} (${fmt(s.redis.keyspace_hits)} / ${fmt(s.redis.keyspace_misses)})</td></tr>
    <tr><td>videos waiting for flush</td><td class="num">${fmt(s.redis.dirty_videos_waiting_flush)}</td></tr></table>`;
}

function bars(items, unit = "ms") {
  const max = Math.max(...items.map((i) => i.v), 0.001);
  return `<div class="barchart">${items.map((i) => `<div class="b"><span>${esc(i.l)}</span>
    <div class="track"><div class="fill ${i.good ? "good" : ""}" style="width:${Math.max(1, (i.v / max) * 100)}%"></div></div>
    <span class="num">${i.v} ${unit}</span></div>`).join("")}</div>`;
}

function renderRouting(r) {
  $("#lab-routing .out").innerHTML = `<p><b>${esc(r.label)}</b></p><pre>${esc(r.sql)}</pre>
    <p>Shards touched: ${r.shards_touched.map((s) => badge("vitess", s)).join(" ")}</p>
    <table><tr><th>#</th><th>keyspace</th><th>shard</th><th>query sent by VTGate</th></tr>
    ${r.queries_sent.map((q) => `<tr><td>${esc(q["#"])}</td><td>${esc(q.keyspace)}</td><td>${esc(q.shard)}</td><td><code>${esc(q.query)}</code></td></tr>`).join("")}</table>
    <details><summary class="muted">VEXPLAIN PLAN (JSON)</summary><pre>${esc(JSON.stringify(r.plan, null, 2))}</pre></details>`;
}

async function runLab(what, btn) {
  if (btn) btn.disabled = true;
  try {
    if (what === "index") {
      const r = await api("/lab/index-benchmark?runs=30", { method: "POST" });
      const ex = (e) => `type=<b>${esc(e.type)}</b> key=<b>${esc(e.key ?? "NULL")}</b> rows=${fmt(e.rows)} ${esc(e.Extra ?? "")}`;
      $("#lab-index .out").innerHTML = bars([
        { l: "without index", v: r.without_index.avg_ms },
        { l: "with index", v: r.with_index.avg_ms, good: true }]) +
        `<p><b class="ok">${r.speedup}× faster</b> · ${fmt(r.with_index.rows_in_shard)} rows in shard -80 · index built in ${fmt(r.index_build_ms)} ms</p>
        <p class="muted">EXPLAIN without: ${ex(r.without_index.explain)}<br>EXPLAIN with: ${ex(r.with_index.explain)}</p>
        <pre>${esc(r.ddl)}</pre>`;
    } else if (what === "cache") {
      const r = await api("/lab/cache-benchmark?videos=50", { method: "POST" });
      $("#lab-cache .out").innerHTML = bars([
        { l: "(a) Vitess, no cache", v: r.a_no_cache.avg_ms },
        { l: "(b) cache miss", v: r.b_cache_miss.avg_ms },
        { l: "(c) cache hit", v: r.c_cache_hit.avg_ms, good: true }]) +
        `<p><b class="ok">${r.speedup_hit_vs_db}× faster</b> on a hit · DB reads: miss ${r.b_cache_miss.db_reads}, hit ${r.c_cache_hit.db_reads}</p>`;
      loadStats();
    } else if (what === "routing") {
      renderRouting(await api("/lab/routing?example=" + $("#routing-ex").value));
    } else if (what === "shards") {
      const r = await api("/lab/shards");
      const tables = Object.keys(Object.values(r)[0] || {});
      $("#lab-shards .out").innerHTML = `<table><tr><th>table</th>${Object.keys(r).map((s) => `<th class="num">shard ${esc(s)}</th>`).join("")}</tr>
        ${tables.map((t) => `<tr><td><code>${esc(t)}</code></td>${Object.values(r).map((c) => `<td class="num">${fmt(c[t])}</td>`).join("")}</tr>`).join("")}</table>
        <p class="muted">xxhash(video_id) spreads videos evenly; ratings/video_tags follow their video (co-located). categories is a reference table: full copy on each shard.</p>`;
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
  } catch (e) { toast(e.message, true); } finally { if (btn) btn.disabled = false; }
}

// ---------------------------------------------------------------- start ---
loadUsers().catch((e) => toast("Cannot load users: " + e.message, true)).finally(route);
