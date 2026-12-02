"""
End-to-end tests against the RUNNING stack (docker compose up + seed).
Skipped automatically when the API is not reachable.

    docker compose exec app pytest -q tests/test_live_stack.py
    # or from the host:  API_URL=http://localhost:8000 pytest -q tests/test_live_stack.py
"""
import os
import uuid

import httpx
import pytest

API = os.getenv("API_URL", "http://localhost:8000") + "/api"

try:
    httpx.get(API + "/lab/health", timeout=3)
    REACHABLE = True
except Exception:  # noqa: BLE001
    REACHABLE = False

pytestmark = pytest.mark.skipif(not REACHABLE, reason="stack not running")


@pytest.fixture(scope="module")
def c():
    with httpx.Client(base_url=API, timeout=120) as client:
        yield client


@pytest.fixture(scope="module")
def sample(c):
    vids = c.get("/videos/trending?limit=5&nocache=true").json()["videos"]
    assert vids, "database is empty: run python -m scripts.seed"
    user = c.get("/users?limit=1").json()[0]
    return {"video": vids[0], "user_id": user["user_id"]}


def test_health(c):
    h = c.get("/lab/health").json()
    assert not any(str(v).startswith("DOWN") for v in h.values()), h


def test_seeded(c):
    s = c.get("/lab/stats").json()
    assert s["vitess"]["yt_core.users"] > 0
    assert s["vitess"]["yt_videos.ratings"] > 1000
    assert s["cassandra"]["comments_by_video"] > 0


def test_trending_cache(c):
    c.get("/videos/trending?limit=7&nocache=true")
    assert c.get("/videos/trending?limit=7").json()["source"] == "cache"


def test_video_cache_miss_then_hit(c, sample):
    vid = sample["video"]["video_id"]
    c.patch(f"/videos/{vid}", json={"video_name": sample["video"]["video_name"]})  # invalidates
    first = c.get(f"/videos/{vid}").json()
    second = c.get(f"/videos/{vid}").json()
    assert first["source"] == "db" and second["source"] == "cache"
    assert second["metadata"]["channel_name"]


def test_missing_video_404(c):
    assert c.get("/videos/999999999").status_code == 404


def test_view_counted_once_per_session(c, sample):
    vid, uid = sample["video"]["video_id"], sample["user_id"]
    sid = uuid.uuid4().hex
    a = c.post(f"/videos/{vid}/view", json={"user_id": uid, "session_id": sid}).json()
    b = c.post(f"/videos/{vid}/view", json={"user_id": uid, "session_id": sid}).json()
    assert a["counted"] is True and b["counted"] is False
    assert b["views"] == a["views"]
    hist = c.get(f"/users/{uid}/history?limit=3").json()
    assert hist and hist[0]["video_id"] == vid


def test_like_idempotent_and_unlike(c, sample):
    vid, uid = sample["video"]["video_id"], sample["user_id"]
    c.delete(f"/videos/{vid}/like/{uid}")                          # clean start
    base = c.get(f"/videos/{vid}").json()["likes"]
    r1 = c.post(f"/videos/{vid}/like", json={"user_id": uid}).json()
    r2 = c.post(f"/videos/{vid}/like", json={"user_id": uid}).json()
    assert r1["applied"] and r1["likes"] == base + 1
    assert not r2["applied"] and r2["likes"] == base + 1
    r3 = c.delete(f"/videos/{vid}/like/{uid}").json()
    assert r3["applied"] and r3["likes"] == base


def test_like_unknown_user_rejected(c, sample):
    vid = sample["video"]["video_id"]
    assert c.post(f"/videos/{vid}/like", json={"user_id": 987654321}).status_code == 404


def test_flush_persists_counters(c, sample):
    vid = sample["video"]["video_id"]
    c.post(f"/videos/{vid}/view", json={"user_id": sample["user_id"],
                                         "session_id": uuid.uuid4().hex})
    c.post("/lab/flush")
    info = c.get(f"/lab/redis/{vid}").json()
    redis_views = int(info[f"video:{{{vid}}}:stats"]["views"])
    assert info["mysql_persisted"]["view_cnt"] == redis_views


def test_subscribe_transaction(c, sample):
    uid, ch = sample["user_id"], sample["video"]["channel_id"]
    c.delete(f"/channels/{ch}/subscribe/{uid}")
    before = c.get(f"/channels/{ch}").json()["subscribe_cnt"]
    r = c.post(f"/channels/{ch}/subscribe", json={"user_id": uid})
    assert r.status_code == 200 and r.json()["subscribe_cnt"] == before + 1
    assert c.post(f"/channels/{ch}/subscribe", json={"user_id": uid}).status_code == 409
    assert c.delete(f"/channels/{ch}/subscribe/{uid}").json()["subscribe_cnt"] == before


def test_subscribe_fk_violation(c, sample):
    r = c.post("/channels/999999999/subscribe", json={"user_id": sample["user_id"]})
    assert r.status_code == 409 and "foreign key" in r.text


def test_comments_flow(c, sample):
    vid, uid = sample["video"]["video_id"], sample["user_id"]
    cm = c.post(f"/videos/{vid}/comments", json={"user_id": uid, "body": "e2e test"}).json()
    cid = cm["comment_id"]
    listed = c.get(f"/videos/{vid}/comments?limit=50").json()
    assert any(x["comment_id"] == cid for x in listed)
    c.post(f"/comments/{cid}/replies", json={"user_id": uid, "body": "reply"})
    assert len(c.get(f"/comments/{cid}/replies").json()) == 1
    l1 = c.post(f"/comments/{cid}/likes", json={"user_id": uid}).json()
    l2 = c.post(f"/comments/{cid}/likes", json={"user_id": uid}).json()
    assert l1["likes"] == 1 and l2["likes"] == 1 and l2["changed"] is False
    rc = c.post(f"/comments/{cid}/likes/recount").json()
    assert rc["counter"] == rc["recounted"] == 1
    assert c.delete(f"/comments/{cid}/likes/{uid}").json()["likes"] == 0
    assert c.delete(f"/comments/{cid}").status_code == 204
    assert c.get(f"/comments/{cid}/replies").json() == []


def test_upload_and_channel_lookup(c, sample):
    u = c.get(f"/users/{sample['user_id']}").json()
    if not u["channels"]:
        ch = c.get("/channels?limit=1").json()[0]["channel_id"]
    else:
        ch = u["channels"][0]["channel_id"]
    before = c.get(f"/channels/{ch}").json()["video_cnt"]
    r = c.post("/videos", json={"channel_id": ch, "category_id": 1, "video_name": "E2E upload",
                                "description": "created by test", "vid_length": 42,
                                "tags": ["e2e", "vitess"]})
    assert r.status_code == 201, r.text
    vid = r.json()["video_id"]
    page = c.get(f"/channels/{ch}").json()
    assert page["video_cnt"] == before + 1
    assert any(v["video_id"] == vid for v in page["videos"])
    assert sorted(c.get(f"/videos/{vid}").json()["metadata"]["tags"]) == ["e2e", "vitess"]


def test_routing(c):
    one = c.get("/lab/routing?example=by_video_id").json()
    assert len(one["shards_touched"]) == 1, one
    scatter = c.get("/lab/routing?example=scatter_trending").json()
    assert len(scatter["shards_touched"]) == 2, scatter


def test_shards_balanced(c):
    s = c.get("/lab/shards").json()
    assert s["-80"]["videos"] > 0 and s["80-"]["videos"] > 0
    assert s["-80"]["categories"] == s["80-"]["categories"] == 10


def test_integrity_demo(c):
    for t in c.post("/lab/integrity-demo").json():
        assert t.get("rejected", t.get("rolled_back")) is True, t


def test_index_benchmark(c):
    r = c.post("/lab/index-benchmark?runs=20").json()
    assert r["without_index"]["explain"]["key"] in (None, "PRIMARY")
    assert r["with_index"]["explain"]["key"] == "idx_ratings_user"
    assert r["speedup"] > 1


def test_search_benchmark(c):
    r = c.post("/lab/search-benchmark?runs=1").json()
    p, f = r["prefix"], r["fulltext"]
    assert p["without_index"]["explain"]["key"] in (None, "PRIMARY")
    assert p["with_index"]["explain"]["key"] == "idx_videos_name"
    assert f["fulltext_index"]["explain"]["type"] == "fulltext"
    assert f["like_scan"]["explain"]["type"] == "ALL"
    assert p["speedup"] > 1 and f["speedup"] > 1


def test_viral_simulation(c):
    r = c.post("/lab/viral-simulation?views=300&comments=40").json()
    v = r["views"]
    assert r["video"]["vitess_shard"] in ("-80", "80-")
    assert 1 <= v["mysql_writes"] <= 3   # 1 per flush, not 1 per view
    assert v["mysql_view_cnt_after_flush"] >= v["mysql_view_cnt_before"] + 300
    assert r["page_reads"]["mysql_reads"] == 0
    parts = r["comments"]["partitions"]
    assert sum(p["rows"] for p in parts) >= 40
    assert sum(1 for p in parts if p["rows"]) > 1   # spread, not one hot partition


def test_cache_benchmark(c):
    r = c.post("/lab/cache-benchmark?videos=20").json()
    assert r["c_cache_hit"]["db_reads"] == 0
    assert r["b_cache_miss"]["db_reads"] == 20
