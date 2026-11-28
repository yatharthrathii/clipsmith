"""YouTube Data API v3 + Analytics API, sirf `requests` se (koi google lib nahi).

Setup (ek baar):
  1. Google Cloud console -> project -> "YouTube Data API v3" + "YouTube Analytics API" enable.
  2. OAuth client (Desktop app) banao -> client_secret JSON download -> .secrets/client_secret.json
  3. `python -m studio yt auth`  (browser khulega, token .secrets/yt_token.json me save)
Note: Google app review ke bina (testing mode) uploads "private" lock ho sakte hain. Pehle test private upload karo.
Upload log: stories/<slug>/reports/uploads.json
"""
from __future__ import annotations

import http.server
import json
import os
import secrets
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from .config import SECRETS_DIR
from .story import Part, Story, save_part

# Default = sirf padhna (videos ki list + analytics). Token se kuch upload/badal/delete nahi ho sakta.
# Upload chahiye to CLIPSMITH_YT_UPLOAD=1 rakh ke `yt auth` dobara chalao.
READ_SCOPES = ["https://www.googleapis.com/auth/youtube.readonly",
               "https://www.googleapis.com/auth/yt-analytics.readonly"]
UPLOAD_SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
                 "https://www.googleapis.com/auth/youtube",
                 "https://www.googleapis.com/auth/yt-analytics.readonly"]
SCOPES = UPLOAD_SCOPES if os.environ.get("CLIPSMITH_YT_UPLOAD") == "1" else READ_SCOPES
CLIENT_SECRET = SECRETS_DIR / "client_secret.json"
TOKEN = SECRETS_DIR / "yt_token.json"
IST = timezone(timedelta(hours=5, minutes=30))


def configured() -> dict:
    return {"client_secret": CLIENT_SECRET.exists(), "token": TOKEN.exists()}


def _client() -> dict:
    if not CLIENT_SECRET.exists():
        raise RuntimeError(f"{CLIENT_SECRET} nahi mila. Google Cloud se OAuth Desktop client JSON yahan rakho.")
    data = json.loads(CLIENT_SECRET.read_text(encoding="utf-8"))
    return data.get("installed") or data.get("web") or data


def auth(port: int = 8765) -> None:
    c = _client()
    state = secrets.token_urlsafe(16)
    redirect = f"http://localhost:{port}/"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": c["client_id"], "redirect_uri": redirect, "response_type": "code",
        "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent", "state": state})
    got: dict = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h2>Ho gaya. Ye tab band kar do.</h2>".encode("utf-8"))

        def log_message(self, *a):  # noqa: D102
            pass

    srv = http.server.HTTPServer(("localhost", port), H)
    th = threading.Thread(target=srv.handle_request, daemon=True)
    th.start()
    print("Browser me Google login khul raha hai...")
    webbrowser.open(url)
    th.join(timeout=300)
    srv.server_close()
    if got.get("state") != state or "code" not in got:
        raise RuntimeError("OAuth code nahi mila (timeout ya cancel).")
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "code": got["code"], "client_id": c["client_id"], "client_secret": c["client_secret"],
        "redirect_uri": redirect, "grant_type": "authorization_code"}, timeout=30)
    r.raise_for_status()
    tok = r.json()
    tok["expires_at"] = time.time() + tok.get("expires_in", 3600) - 60
    TOKEN.write_text(json.dumps(tok, indent=2), encoding="utf-8")
    print(f"Token save: {TOKEN}")


def _token() -> str:
    if not TOKEN.exists():
        raise RuntimeError("Pehle `python -m studio yt auth` chalao.")
    tok = json.loads(TOKEN.read_text(encoding="utf-8"))
    if time.time() >= tok.get("expires_at", 0):
        c = _client()
        r = requests.post("https://oauth2.googleapis.com/token", data={
            "refresh_token": tok["refresh_token"], "client_id": c["client_id"],
            "client_secret": c["client_secret"], "grant_type": "refresh_token"}, timeout=30)
        r.raise_for_status()
        new = r.json()
        tok.update(new)
        tok["expires_at"] = time.time() + new.get("expires_in", 3600) - 60
        TOKEN.write_text(json.dumps(tok, indent=2), encoding="utf-8")
    return tok["access_token"]


def _hdr() -> dict:
    return {"Authorization": f"Bearer {_token()}"}


# ---------------------------------------------------------------- upload

def next_slot(story: Story, log: list[dict]) -> datetime:
    """Agla khaali din, story.upload.publish_hour_ist baje IST. Roz 1 max."""
    hour = story.upload.publish_hour_ist
    taken = {(u.get("publish_at") or "")[:10] for u in log}
    day = datetime.now(IST).replace(hour=hour, minute=0, second=0, microsecond=0)
    if day <= datetime.now(IST) + timedelta(hours=1):
        day += timedelta(days=1)
    while day.strftime("%Y-%m-%d") in taken:
        day += timedelta(days=1)
    return day


def upload_log_path(story: Story) -> Path:
    return story.path("reports", "uploads.json")


def load_upload_log(story: Story) -> list[dict]:
    p = upload_log_path(story)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def upload(story: Story, part: Part, video: Path, title: str, description: str,
           publish_at: datetime | None = None, privacy: str = "private",
           thumbnail: Path | None = None, tags: list[str] | None = None,
           progress=print) -> dict:
    """Resumable upload. publish_at diya to private + scheduled."""
    tok = json.loads(TOKEN.read_text(encoding="utf-8")) if TOKEN.exists() else {}
    if "youtube.upload" not in tok.get("scope", ""):
        raise RuntimeError("Token read-only hai. Upload ke liye CLIPSMITH_YT_UPLOAD=1 rakh ke `python -m studio yt auth` dobara chalao.")
    status = {"privacyStatus": "private" if publish_at else privacy,
              "selfDeclaredMadeForKids": part.upload.made_for_kids,
              "containsSyntheticMedia": part.upload.synthetic_label}
    if publish_at:
        status["publishAt"] = publish_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = {"snippet": {"title": title[:100], "description": description[:5000],
                        "tags": (tags or [h.lstrip("#") for h in story.upload.hashtags])[:30],
                        "categoryId": story.upload.category_id,
                        "defaultLanguage": story.upload.default_language,
                        "defaultAudioLanguage": story.upload.default_language},
            "status": status}
    size = video.stat().st_size
    r = requests.post("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                      headers={**_hdr(), "Content-Type": "application/json; charset=UTF-8",
                               "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"},
                      json=body, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"Upload init fail {r.status_code}: {r.text[:500]}")
    session = r.headers["Location"]
    progress(f"[yt] uploading {video.name} ({size / 1e6:.1f} MB)")
    with open(video, "rb") as f:
        r = requests.put(session, headers={**_hdr(), "Content-Type": "video/mp4",
                                           "Content-Length": str(size)}, data=f, timeout=1800)
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Upload fail {r.status_code}: {r.text[:500]}")
    vid = r.json()["id"]
    progress(f"[yt] video id {vid}")
    if thumbnail and thumbnail.exists():
        with open(thumbnail, "rb") as f:
            rt = requests.post(f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={vid}",
                               headers={**_hdr(), "Content-Type": "image/jpeg"}, data=f, timeout=120)
        if rt.status_code != 200:
            progress(f"[yt] thumbnail set fail: {rt.text[:200]} (Shorts pe custom thumbnail waise bhi limited hai)")
    if story.upload.playlist_id:
        rp = requests.post("https://www.googleapis.com/youtube/v3/playlistItems?part=snippet", headers=_hdr(),
                           json={"snippet": {"playlistId": story.upload.playlist_id,
                                             "resourceId": {"kind": "youtube#video", "videoId": vid}}}, timeout=30)
        if rp.status_code != 200:
            progress(f"[yt] playlist add fail: {rp.text[:200]}")
    entry = {"part": part.part, "video_id": vid, "title": title, "uploaded_at": datetime.now(IST).isoformat(),
             "publish_at": publish_at.isoformat() if publish_at else None, "privacy": status["privacyStatus"],
             "synthetic_label": part.upload.synthetic_label, "file": video.name}
    log = load_upload_log(story)
    log.append(entry)
    upload_log_path(story).parent.mkdir(parents=True, exist_ok=True)
    upload_log_path(story).write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    part.upload.video_id = vid
    part.upload.uploaded_at = entry["uploaded_at"]
    part.upload.publish_at = entry["publish_at"]
    part.upload.title, part.upload.description = title, description
    save_part(story, part)
    return entry


# ---------------------------------------------------------------- analytics

def video_stats(video_ids: list[str]) -> list[dict]:
    if not video_ids:
        return []
    r = requests.get("https://www.googleapis.com/youtube/v3/videos",
                     params={"part": "statistics,status,snippet", "id": ",".join(video_ids[:50])},
                     headers=_hdr(), timeout=30)
    r.raise_for_status()
    out = []
    for it in r.json().get("items", []):
        s = it.get("statistics", {})
        out.append({"id": it["id"], "title": it["snippet"]["title"], "privacy": it["status"]["privacyStatus"],
                    "views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                    "comments": int(s.get("commentCount", 0))})
    return out


def analytics(days: int = 28) -> dict:
    end = datetime.now(IST).date()
    start = end - timedelta(days=days)
    r = requests.get("https://youtubeanalytics.googleapis.com/v2/reports", headers=_hdr(), params={
        "ids": "channel==MINE", "startDate": start.isoformat(), "endDate": end.isoformat(),
        "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,subscribersLost,likes,comments",
        "dimensions": "day", "sort": "day"}, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"Analytics {r.status_code}: {r.text[:300]}")
    data = r.json()
    cols = [c["name"] for c in data.get("columnHeaders", [])]
    rows = [dict(zip(cols, row)) for row in data.get("rows", [])]
    tot = {k: sum(r.get(k, 0) for r in rows) for k in cols if k != "day"}
    return {"start": start.isoformat(), "end": end.isoformat(), "rows": rows, "totals": tot}


def daily_report(story: Story, days: int = 28) -> Path:
    log = load_upload_log(story)
    ids = [u["video_id"] for u in log if u.get("video_id")]
    stats = video_stats(ids)
    an = analytics(days)
    today = datetime.now(IST).strftime("%Y-%m-%d")
    out = [f"# {story.title} — YouTube report {today}", "",
           f"## Channel (last {days} din)", ""]
    t = an["totals"]
    out.append(f"- Views: {int(t.get('views', 0))}")
    out.append(f"- Watch time: {int(t.get('estimatedMinutesWatched', 0))} min (YPP long-form ke liye: {int(t.get('estimatedMinutesWatched', 0)) / 60:.1f} hrs)")
    out.append(f"- Subs: +{int(t.get('subscribersGained', 0))} / -{int(t.get('subscribersLost', 0))}")
    out.append(f"- Likes {int(t.get('likes', 0))}, comments {int(t.get('comments', 0))}")
    out += ["", "## Videos", "", "| Part | Views | Likes | Comments | Status |", "|---|---|---|---|---|"]
    by_id = {u["video_id"]: u for u in log if u.get("video_id")}
    for s in stats:
        u = by_id.get(s["id"], {})
        out.append(f"| P{u.get('part', '?')} | {s['views']} | {s['likes']} | {s['comments']} | {s['privacy']} |")
    out += ["", "## Last 7 din (day-wise views)", ""]
    for r in an["rows"][-7:]:
        out.append(f"- {r['day']}: {int(r.get('views', 0))} views, avg {int(r.get('averageViewDuration', 0))}s "
                   f"({r.get('averageViewPercentage', 0):.0f}%)")
    out += ["", "> Retention (averageViewPercentage) Shorts ka asli number hai. 70%+ = log poora dekh rahe hain. "
            "50% se neeche = pehle 3 sec aur pacing dekho."]
    d = story.path("reports")
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"yt_{today}.md"
    p.write_text("\n".join(out), encoding="utf-8")
    return p
