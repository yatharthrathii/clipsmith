"""Channel ka YouTube: saara read-only data ek JSON me (channel, videos, per-video analytics, retention, traffic)."""
import json, re, sys
from datetime import date, timedelta
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from studio import youtube as Y  # noqa: E402

D = "https://www.googleapis.com/youtube/v3/"
A = "https://youtubeanalytics.googleapis.com/v2/reports"
H = Y._hdr()
err = []


def get(url, **p):
    r = requests.get(url, headers=H, params=p, timeout=60)
    if r.status_code != 200:
        err.append({"url": url.split("/")[-1], "params": {k: v for k, v in p.items() if k != "ids"}, "code": r.status_code, "msg": r.text[:300]})
        return None
    return r.json()


def rep(**p):
    j = get(A, ids="channel==MINE", **p)
    if not j:
        return None
    cols = [c["name"] for c in j.get("columnHeaders", [])]
    return [dict(zip(cols, row)) for row in j.get("rows", [])]


def dur(s):
    m = re.match(r"PT(?:(\d+)M)?(?:(\d+)S)?", s or "")
    return int(m.group(1) or 0) * 60 + int(m.group(2) or 0) if m else None


ch = get(D + "channels", part="snippet,statistics,contentDetails", mine="true")["items"][0]
up = ch["contentDetails"]["relatedPlaylists"]["uploads"]
ids, tok = [], None
while True:
    j = get(D + "playlistItems", part="contentDetails", playlistId=up, maxResults=50, **({"pageToken": tok} if tok else {}))
    ids += [it["contentDetails"]["videoId"] for it in j.get("items", [])]
    tok = j.get("nextPageToken")
    if not tok:
        break

vids = []
for i in range(0, len(ids), 50):
    j = get(D + "videos", part="snippet,statistics,status,contentDetails", id=",".join(ids[i:i + 50]))
    for it in j.get("items", []):
        s, st = it.get("statistics", {}), it["status"]
        vids.append({"id": it["id"], "title": it["snippet"]["title"], "published": it["snippet"]["publishedAt"],
                     "privacy": st["privacyStatus"], "publishAt": st.get("publishAt"),
                     "sec": dur(it["contentDetails"]["duration"]), "views_pub": int(s.get("viewCount", 0)),
                     "likes_pub": int(s.get("likeCount", 0)), "comments_pub": int(s.get("commentCount", 0))})

start, end = "2026-10-01", date.today().isoformat()
metrics_try = ["views,engagedViews,averageViewDuration,averageViewPercentage,likes,shares,comments,subscribersGained",
               "views,averageViewDuration,averageViewPercentage,likes,shares,comments,subscribersGained"]
per = None
for m in metrics_try:
    per = rep(startDate=start, endDate=end, metrics=m, dimensions="video", sort="-views", maxResults=200)
    if per is not None:
        break
per = {r["video"]: r for r in (per or [])}

for v in vids:
    v["an"] = per.get(v["id"])
    if v["privacy"] != "public":
        continue
    tr = rep(startDate=start, endDate=end, metrics="views", dimensions="insightTrafficSourceType", filters=f"video=={v['id']}")
    v["traffic"] = {r["insightTrafficSourceType"]: r["views"] for r in (tr or [])}
    rt = rep(startDate=start, endDate=end, metrics="audienceWatchRatio,relativeRetentionPerformance",
             dimensions="elapsedVideoTimeRatio", filters=f"video=={v['id']}")
    v["retention"] = [[r["elapsedVideoTimeRatio"], r["audienceWatchRatio"], r.get("relativeRetentionPerformance")] for r in (rt or [])]
    dd = rep(startDate=start, endDate=end, metrics="views", dimensions="day", filters=f"video=={v['id']}", sort="day")
    v["daily"] = {r["day"]: r["views"] for r in (dd or []) if r["views"]}

out = {
    "pulled": end,
    "channel": {"title": ch["snippet"]["title"], **{k: int(x) for k, x in ch["statistics"].items() if str(x).isdigit()}},
    "daily": rep(startDate=start, endDate=end, metrics="views,averageViewPercentage,subscribersGained", dimensions="day", sort="day"),
    "traffic": rep(startDate=start, endDate=end, metrics="views", dimensions="insightTrafficSourceType"),
    "age_gender": rep(startDate=start, endDate=end, metrics="viewerPercentage", dimensions="ageGroup,gender"),
    "videos": vids, "errors": err,
}
p = ROOT / "stories" / (sys.argv[1] if len(sys.argv) > 1 else sys.exit("use: python -m studio.pull_xx <slug>")) / "reports" / f"yt_api_{end}.json"
p.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
print("saved", p, "| videos", len(vids), "| public", sum(v["privacy"] == "public" for v in vids), "| errors", len(err))
for e in err[:6]:
    print("ERR", e)
