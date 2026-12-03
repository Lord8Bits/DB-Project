# Prompt used to generate the OURTUBE web UI

> The project guide allows AI for the UI. This is the full prompt that describes the
> front end (`backend/app/static/index.html`, `style.css`, `app.js`). Paste it as-is
> into an AI assistant to regenerate the same interface.

---

## The prompt

You are a senior front-end engineer and product designer. Build the complete web UI
for **OURTUBE**, a YouTube-style demo app whose real purpose is to *show off a
polyglot database back end* (Vitess/MySQL, Redis, Cassandra) during a university
presentation. The UI must look like a polished modern video platform, while every
screen also shows, with small coloured badges, **which database answered and how
fast**.

### 1. Technical constraints

- Exactly **three files**, no framework, no build step, no npm:
  - `index.html` – static shell (top bar, sidebar, `<main id="view">`, toast).
  - `style.css` – all styling, design tokens as CSS custom properties.
  - `app.js` – vanilla ES2020, `"use strict"`, a hash router, all rendering by
    template strings into `#view`.
- Served by FastAPI: HTML at `/`, assets at `/static/...`, JSON API under `/api`.
- **No external CSS/JS/fonts** (the demo may run offline). Font stack:
  `"Inter", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`.
- **Icons are inline SVG** (24×24 viewBox, `stroke="currentColor"`, stroke-width 1.9,
  round caps/joins, `fill="none"`), stored in a JS object `ICONS` and rendered with
  `icon(name, extraClass)`. In `index.html`, write `<i data-icon="home"></i>` and replace
  these with SVGs at start-up (`hydrateIcons()`). Icons needed: home, tv, clock, thumb
  (thumbs-up), user, upload, flask, search, moon, sun, edit (pencil), play-fill (solid
  triangle), reply, trash, chat bubble, check, alert (circle with !), db (cylinder),
  bolt, route, grid (4 squares), shield-check, layers, chart (bars). No emojis anywhere
  in the UI chrome.
- Escape every server value with an `esc()` helper (`& < > " '`) before putting it in HTML.
- `fmt(n)` = `toLocaleString()`. `compact(n)` = `Intl.NumberFormat("en", {notation: "compact"})`
  (shows "17M views"). `dur(sec)` → `m:ss`. `ago(date)` → "3 days ago" / "just now".
- `api(path, opts)` wraps `fetch("/api"+path)`: JSON body, returns `null` on 204, and throws
  an `Error` whose message is `detail` from the JSON error body.
- Wrap all `localStorage` access in try/catch (`store.get/set`). Keys: `userId`, `theme`.

### 2. Design system (tokens on `:root`)

Light theme:
- `--bg #f6f7f9`, `--panel #ffffff`, `--text #0f1115`, `--muted #5d6472`, `--line #e6e8ec`
- `--chip #eff1f4`, `--chip-hover #e4e7ec`
- `--bg-elev rgba(255,255,255,.78)` (for the frosted top bar)

Dark theme:
- `--bg #0b0c0f`, `--panel #14161b`, `--text #eceef2`, `--muted #9097a3`, `--line #23262e`
- `--chip #1c1f26`, `--chip-hover #262a33`, `--bg-elev rgba(16,18,23,.72)`
- Shadows become darker/softer.

Brand and status colours:
- **Accent:** `--accent #ff2d55`, plus `--accent-grad: linear-gradient(135deg, #ff6a3d, #ff2d55 55%, #d6246e)`.
- **Accent soft:** `--accent-soft` = accent at 10% (16% in dark).
- **Database colours, used everywhere for consistency:**
  - Vitess `#e8781a` (orange)
  - Redis `#e0342c` (red)
  - Cassandra `#2f86d6` (blue)
- **Status:** ok `#18a058`, bad `#e5484d`.

Shape and elevation:
- Radii: 8 / 14 / 20 px (`--radius-sm`, `--radius`, `--radius-lg`); pills use 999px.
- Three shadow levels (`--shadow-sm`, `--shadow`, `--shadow-lg`).
- Focus ring: `0 0 0 3px rgba(255,45,85,.25)`.

Easing:
- `--ease: cubic-bezier(.2,.8,.2,1)`
- `--ease-spring: cubic-bezier(.34,1.56,.64,1)` (slight overshoot, for "pop" effects)

Theme rules:
- Dark mode follows `prefers-color-scheme: dark` **unless** `<html data-theme="light">`.
- `<html data-theme="dark">` forces dark.
- A tiny inline `<script>` in `<head>` applies the saved theme before first paint, so
  the page never flashes the wrong theme.

Typography:
- Body 14px/1.5, antialiased.
- h1 26px/750 weight with letter-spacing −0.02em.
- h2 18px/700.
- h3 15px/650.
- Code uses `ui-monospace, "Cascadia Code", Consolas`. Inline `code` sits on a chip
  background with 6px radius.

### 3. Global components

- **Buttons:**
  - pill-shaped, weight 600, chip background, padding 8×16;
  - hover → `--chip-hover`; `:active` → `scale(.96)`.
  - `.primary` uses the accent gradient, white text and a coloured glow shadow
    (stronger on hover).
  - `.on` is the toggled state, with inverted colours (text colour as background).
  - `.ghost` is transparent; `.icon-btn` is square with padding 9.
  - `.busy` appends a 12px spinning ring (CSS `::after`, border with a transparent
    right side). Every async button gets `disabled + busy` while its request runs.
- **Inputs, selects, textareas:**
  - 10px radius, 1px line border; the border turns accent on focus, with the focus ring.
- **Badges:**
  - small pills (11.5px/600) with a 6px coloured dot made with `::before`.
  - Variants:
    - `.vitess`, `.redis`, `.cassandra`: text in the database colour on a 12% tinted
      background (`color-mix(in srgb, <colour> 12%, transparent)`);
    - `.hit`: solid green, white text, and a pulsing dot;
    - `.miss`: solid orange;
    - `.plain`: no dot.
- **Avatars:**
  - a circle with the first letter of the name, uppercase, white, bold;
  - background is `linear-gradient(135deg, hsl(h 75% 60%), hsl(h+40 70% 48%))`, where
    `h` = a stable hash of the name (`h = (h*31 + charCode) % 360`), passed as the CSS
    variable `--h`;
  - sizes: 36px (default), 28px (`.sm`), 72px (`.lg`).
- **Panels:**
  - panel background, 1px line border, 14px radius, padding 18×20, small shadow;
  - `.panel-head` is a flex row (icon + h3 + badges + spacer + tools).
- **Tables:**
  - full width, cells padded 10×12, line separators, no border on the last row;
  - uppercase 12px muted headers;
  - row hover tint;
  - `.num` columns right-aligned with tabular numbers;
  - inside panels with padding 6×8, wrapped in `.table-wrap { overflow-x: auto }`.
- **Toast:**
  - fixed bottom-right, 14px radius, inverted colours, large shadow;
  - shows an icon (green check, or alert on error) plus the message;
  - hidden by `opacity:0; translateY(16px) scale(.96)` and shown with `.show` (spring
    transition); auto-hides after 3.5 s;
  - `.error` has a red background;
  - on phones it spans the full width (16px gutters).
- **Empty state (`.empty`):** a centred 40px faded icon plus a muted sentence.
- **Skeletons (`.skel`):**
  - shimmer gradient (`chip → chip-hover → chip`, background-size 200%, 1.3 s linear loop);
  - shapes: a title bar (`.h1`, 260×30), 16:9 thumbnails, text lines (`.line`, `.w60`, `.w40`).

### 4. Layout shell (`index.html`)

- **Top bar** (sticky, 64px high, z-index 20):
  - frosted glass: `--bg-elev` with `backdrop-filter: saturate(180%) blur(16px)`, plus a
    bottom border;
  - **Left:** the brand. A 34×24 rounded "logo" with the accent gradient and a white
    play triangle, then **OURTUBE** in 19px/800, then a small outlined pill
    "data-layer demo". On hover the logo rotates −8° and scales to 1.08 (spring).
  - **Centre:** the search form, max 620px. A search icon sits inside on the left;
    the input is a 999px pill on chip background (panel background + accent border on
    focus); a **primary "Search" button** sits *inside* the input on the right
    (absolutely positioned). The query must be ≥2 characters; submitting goes to
    `#/search/<q>`.
  - **Right:**
    - an "acting as" pill (chip background) holding a small avatar of the current
      user and a borderless `<select>` of users (`#id username`, from
      `GET /api/users?limit=40`). Changing it saves `userId`, repaints the avatar and
      re-renders the page.
    - a ghost icon button that toggles the theme (moon icon in light mode, sun icon in
      dark mode, with a pop animation when clicked).
- **Sidebar** (236px, sticky under the top bar, full height):
  - links with icon + label: Home, Channels.
  - small uppercase section label "YOU", then: History (right-aligned tiny tag
    "Cassandra"), Liked videos (tag "Vitess"), My profile, Upload.
  - label "DEMO", then: Lab (proofs).
  - links are muted text, 10px radius, padding 9×12; the icon scales on hover;
  - the **active** link (its href equals the current hash) gets the accent-soft
    background, accent text and a 4px accent-gradient bar on the left edge that slides in;
  - at the bottom, above a line, a "DATABASES" legend: three coloured dots with soft
    halos for Vitess/MySQL, Redis and Cassandra.
- `<main id="view">`: padding 24×32 (16 on phones), `min-width: 0`.

### 5. Motion (clean, fast, never blocking)

- **Page enter:**
  - after each route renders, remove and re-add the class `enter` on `#view`;
  - its direct children run `fade-up` (opacity 0 → 1, translateY 12px → 0, 0.45 s),
    staggered 0 / 40 / 80 / 120 ms.
- **Cards and list items:**
  - each has `style="--i:<index>"` and runs `fade-up` with
    `animation-delay: min(i,16) × 35ms`;
  - this applies to video cards, "up next" items, comments (30 ms step) and Lab cards
    (50 ms step).
- **Thumbnails:**
  - images start at `opacity:0` and get the class `.loaded` on `load` or `error`;
    listen on `document` in the capture phase, because `load` doesn't bubble;
  - on card hover: the thumbnail lifts 3px and gets a large shadow, the image zooms to
    1.06, a bottom gradient fades in, a white round play button pops in at the centre
    (scale .6 → 1, spring), and the title turns accent.
- **Like button:**
  - the icon "pops" (scale 1.25 with −10° rotation, then back; spring);
  - the liked state turns accent and fills the thumb icon.
- **Number changes:**
  - when a counter's text changes (likes, views, subscribers), it does a small 4px
    "bump" (`setText()` helper);
  - KPI numbers with `data-count="N"` **count up** from 0 with an ease-out cubic over
    900 ms (`requestAnimationFrame`).
- **Bar charts:** fills grow from the left (`scaleX 0 → 1`, 1 s), staggered 0 / 120 / 240 ms.
- **Player:**
  - the poster image does a slow Ken-Burns zoom (30 s alternate);
  - a central frosted play button has an expanding ring pulse;
  - the progress bar (gradient with a glow) fills over 5 s.
- **Other effects:**
  - deleted comments fade and slide 16px right before removal;
  - opening replies plays an `expand` animation;
  - the theme change transitions the background and text colour over 0.3 s.
- Wrap everything in `@media (prefers-reduced-motion: reduce)`, which sets durations to
  ~0 and makes the count-up jump straight to its final value.

### 6. Router and pages

The hash router has the routes below. Route handling:
- On each route:
  - clear the playback timer;
  - set the active sidebar link;
  - render a **skeleton** (title bar + 12 skeleton cards);
  - scroll to the top instantly;
  - `await` the page function;
  - trigger the `enter` animation and `countUp()`.
- On error, render a panel ("Something went wrong", red message, and the hint
  `docker compose exec app python -m scripts.seed`).

**Page header pattern (`.page-head`):** h1, badges inline, then a muted `.sub` line that
takes the full width.

**Video card:**
- a 16:9 thumbnail (14px radius) with the duration chip (bottom-right, black 78%) and a
  hidden play-hint;
- below it, a 36px channel avatar next to: the title (15px/650, clamped to 2 lines), the
  channel name, and `compact(views) views · ago(upload_date)`;
- grid: `repeat(auto-fill, minmax(260px, 1fr))`, gap 28×20; one column on phones.

1. `#/` **Home / Trending**
   - Data: `GET /videos/trending?limit=24` → `{source, elapsed_ms, videos[]}`.
   - Header: "Trending", then a badge (`hit` "Redis HIT" if `source==="cache"`, otherwise
     `miss` "Vitess scatter query (cache MISS)"), then a plain "N ms" badge.
   - Sub line: "List cached 30 s in Redis (`cache:trending:24`) – reload to see the hit."
   - Body: the video grid.
2. `#/search/<q>` **Search**
   - Data: `GET /videos/search?q=`.
   - Header: "Results for “q”", the badge vitess "FULLTEXT · scatter to all shards", and
     the ms badge.
   - Sub line: "N video(s) found".
   - Body: the grid, or an empty state (search icon) explaining that MySQL FULLTEXT
     ignores very common and very short words.
3. `#/watch/<id>` **Watch**
   - Layout: two columns (`minmax(0,1fr) 360px`, gap 28); one column below 1100px.
   - Data: `GET /videos/<id>?user_id=` and `GET /videos/trending?limit=12` in parallel.
   - **Player:** 16:9, black, 20px radius, large shadow, poster
     `https://picsum.photos/seed/yt<id>/960/540`; a frosted round play button with a
     pulsing ring; the bottom track (5px) is filled by the gradient bar; a frosted pill
     overlay reads "Playing… a view is counted after 5 s".
   - **Simulated playback:** every 250 ms add 5% to the bar. At 5 s, call
     `POST /videos/<id>/view {user_id, session_id}`. The session id is one random UUID
     per tab. Then:
     - the player gets `.done`: the play button turns green, scales to .85 and shows a
       check icon;
     - the overlay turns green and reads "View counted (Redis Lua script) + history
       event (Cassandra)", or "Already counted for this session (Redis SET NX) – history
       event still logged";
     - the views text bumps.
   - **Title** (22px), then the channel row:
     - channel avatar + bold name + muted "N subscribers" (a link to the channel);
     - a primary **Subscribe** button. Its state comes from
       `GET /channels/<cid>?user_id=` (`subscribed`, `subscribe_cnt`). Clicking calls
       `POST /channels/<cid>/subscribe {user_id}` or
       `DELETE /channels/<cid>/subscribe/<uid>`. The button becomes `.on` "Subscribed",
       pops, and the count bumps; toast "Transaction committed: subscriptions row +
       channels.subscribe_cnt".
     - a spacer, then a plain views badge with the chart icon;
     - a **pill group** (one chip pill split by a divider) with
       - the like button (thumb icon + count). Clicking calls
         `POST /videos/<id>/like {user_id, event_id}` or
         `DELETE /videos/<id>/like/<uid>?event_id=`, with a fresh UUID without dashes.
         Toggle `.on` if `applied` or `reason==="no_change"`; toast "MySQL ratings row
         written, Redis counter updated (Lua)", or "No change: <reason>";
       - Edit (pencil). It opens a `prompt()` for the new title, calls
         `PATCH /videos/<id> {video_name}`, toasts "Updated in Vitess, Redis cache
         invalidated" and re-renders.
   - **Badge row:**
     - `hit` "metadata: Redis HIT", or `miss` "metadata: Vitess (cache MISS → now cached)";
     - the ms badge;
     - a redis badge "views/likes: Redis hash video:{id}:stats";
     - a vitess badge with the category name.
   - **Description box** (chip background, no border): bold "N views · upload date ·
     m:ss", the description with `pre-line`, and `#tag` pills (on panel background).
   - **Comments panel:**
     - header: chat icon, "Comments", the cassandra badge "Cassandra ·
       comments_by_video";
     - compose row: the current user's avatar + a textarea ("Add a comment as user
       #N") + a right-aligned primary "Comment" button. Posting calls
       `POST /videos/<id>/comments {user_id, body}`, reloads the list and toasts
       "Comment written to Cassandra".
     - list: `GET /videos/<id>/comments?limit=30`. Each comment shows: avatar,
       "@author" in bold, the muted time, the text, then small ghost action buttons:
       - like (thumb + count) → `POST /comments/<cid>/likes {user_id}`;
       - unlike (thumb icon flipped vertically) → `DELETE /comments/<cid>/likes/<uid>`;
       - Replies → `GET /comments/<cid>/replies`;
       - Reply (`prompt()`) → `POST /comments/<cid>/replies {user_id, body}`;
       - Delete (trash, only if `c.user_id === currentUser`, `confirm()` first) →
         `DELETE /comments/<cid>`.
     - A like/unlike pops its icon and bumps the count; toast "Cassandra LWT applied +
       counter updated", or "No change (LWT: row already in that state)".
     - Replies are indented under the comment, use 28px avatars and expand with an
       animation.
     - Empty state: "No comments yet. Be the first!"
   - **Up next** (right column): trending videos without the current one. Each item is
     a 168px thumbnail with its duration + the title (clamped to 2 lines) + the channel
     and compact views. The item background tints on hover and the image zooms.
4. `#/channel/<id>` **Channel**
   - Data: `GET /channels/<id>?user_id=`.
   - **Hero card:** 20px radius, panel background with two soft radial gradients in the
     channel's hue, a 72px avatar, the h1 name + the vitess badge "videos via
     consistent_lookup vindex", and a muted line "by @owner · country · created date".
   - **3 KPI tiles** (subscribers, videos, total views): count up; they lift on hover.
   - Then: the description, Playlists as tag pills ("title · n"), and a "Videos" grid.
5. `#/channels` **Top channels**
   - Data: `GET /channels?limit=60`.
   - Header with the vitess badge "yt_core.channels"; sub line "Ordered by the
     denormalized `subscribe_cnt` counter."
   - Table: rank #, channel (small avatar + link), subscribers, videos, total views.
6. `#/history` **Watch history**
   - Data: `GET /users/<uid>/history?limit=50`.
   - Cassandra badge "watch_history_by_user · one partition read". The sub line explains
     the partition key and clustering order.
   - Table: when (muted), video link, channel (avatar). Empty state uses the clock icon.
7. `#/liked` **Liked videos**
   - Data: `GET /users/<uid>/liked?limit=40`.
   - Vitess badge "ratings: scatter query, idx_ratings_user on each shard" + the ms badge.
   - Body: the grid, or an empty state.
8. `#/me` **Profile**
   - Data: `GET /users/<uid>`.
   - A hero like the channel's (avatar, @username, email · country · joined).
   - "My channels" as tag links; "Subscriptions (N)" as a table (channel, subscribers,
     since).
9. `#/upload` **Upload**
   - Data: `GET /users/<uid>` and `GET /categories`.
   - If the user has no channel, show an empty state telling them to pick another user.
   - Otherwise:
     - header + the vitess badge "sharded INSERT", and a sub line explaining the
       sequence id, the xxhash shard choice, the lookup row and the `video_cnt` update;
     - a form panel (max 680px), two-column rows: Channel / Category selects, Title
       (required), Description, Length in seconds (default 300) / Tags (hint "comma
       separated");
     - a primary Upload button with the upload icon. It calls `POST /videos`, toasts
       "Video N created" and navigates to the watch page.
10. `#/lab` **Lab – proofs for the demo**
    - Layout: a grid of cards, `repeat(auto-fit, minmax(440px,1fr))`, gap 18; one column
      on phones.
    - Each card has a 34px rounded icon tile (accent-soft background, accent icon), an
      h3, a spacer, tools on the right, an optional muted description and an `.out`
      area that fades in.
    - Cards:
      - **Databases** (db icon): `GET /lab/health` → a table of version strings in green,
        each with a coloured dot.
      - **Data volume** (layers): `GET /lab/stats` → a table grouped by Vitess /
        Cassandra / Redis with the row counts (count up), then Redis keys, memory, hit
        ratio (hits / misses) and "videos waiting for flush".
      - **Index benchmark** (bolt): the badge vitess "DROP / CREATE INDEX" + a primary
        Run button → `POST /lab/index-benchmark?runs=30`. It shows a bar chart (without
        index in orange, with index in green), a big green "N× faster" line with the row
        count and index build time, the two EXPLAIN lines (type/key/rows/Extra), and
        the DDL in a `<pre>`.
      - **Cache benchmark** (chart): the redis badge "cache-aside" + Run →
        `POST /lab/cache-benchmark?videos=50`. It shows three bars ((a) Vitess no cache,
        (b) cache miss, (c) cache hit in green), "N× faster on a hit", and the DB reads
        on a miss vs a hit. Then it refreshes the stats.
      - **Vitess query routing** (route): a `<select>` of examples (filled from the
        `examples` of `GET /lab/routing?example=by_video_id`) + Explain. It shows the
        label, the SQL in a `<pre>`, "Shards touched" as vitess badges, a table
        (#, keyspace, shard, query sent by VTGate), and a `<details>` with the
        VEXPLAIN PLAN JSON.
      - **Shard distribution** (grid): Refresh → `GET /lab/shards`. It shows a table with
        one column per shard (counts count up) and a muted note about xxhash and the
        co-located / reference tables.
      - **Integrity & ACID** (shield): the badge "FK · CHECK · ROLLBACK" + Run →
        `POST /lab/integrity-demo`. Each test row says "✔ protected" in green or
        "✘ NOT protected" in red, followed by a muted row with the MySQL error. For the
        transaction test, it also shows the before/after `subscribe_cnt`.
      - **Redis inspector** (layers): a video id input + Inspect + "Flush now"
        (`POST /lab/flush`, toast "Write-behind: N video(s) written to MySQL"). It shows
        `GET /lab/redis/<id>` as pretty JSON.
    - Bar chart rows: `150px label | rounded 12px track | right-aligned bold value`.

### 7. Responsive rules

- **≤1100px:** the watch page becomes a single column (up-next items use 200px thumbnails).
- **≤900px:**
  - the top bar wraps and the search moves to its own full-width row;
  - the sidebar becomes a sticky, frosted, horizontally scrolling row of chip links
    (hidden scrollbar; no labels, legend, tags or active bar);
  - main padding is 18×16;
  - the Lab is one column.
- **≤560px:**
  - h1 22px;
  - hide the "data-layer demo" pill;
  - the user select is max 130px;
  - the video grid is one column;
  - KPI tiles are smaller;
  - forms are one column;
  - the toast is full-width.
- There must never be horizontal page scroll at 375px width; wide tables scroll inside
  `.table-wrap`.

### 8. Quality bar

- Semantic HTML: `role="search"`, `aria-label` on icon-only controls, `aria-live` on
  the toast, and `aria-hidden` on SVGs.
- Visible keyboard focus everywhere (accent ring).
- Both themes must look intentional (check contrast of badges and muted text in dark mode).
- No console errors, no layout shift when images load (aspect-ratio boxes), and no
  animation longer than 1 s except the ambient ones (shimmer, ring, Ken-Burns).
- Keep the code readable: section comments (`// --- pages ---`), and small helpers
  (`badge`, `avatar`, `videoCard`, `commentHtml`, `labCard`, `bars`, `animate`,
  `setText`, `countUp`, `skeleton`, `empty`).
