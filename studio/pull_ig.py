"""Channel ka Instagram: token jaanch + saari reels ka read-only data (token kabhi print nahi)."""
import json, os, sys
from datetime import date, datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
TOK = (os.environ.get("IG_ACCESS_TOKEN") or "").strip().strip('"').strip("'")
G = "https://graph.facebook.com/v21.0/"
err = []


def get(path, **p):
    p["access_token"] = TOK
    r = requests.get(G + path, params=p, timeout=60)
    j = r.json()
    if r.status_code != 200 or "error" in j:
        e = j.get("error", {})
        err.append({"path": path.split("?")[0], "metric": p.get("metric"), "msg": e.get("message", str(j))[:200]})
        return None
    return j


if not TOK:
    sys.exit("IG_ACCESS_TOKEN .env me nahi mila")


def extend_if_needed(days_left_min: float = 10) -> None:
    """META_APP_ID + META_APP_SECRET ho aur token kam bacha ho to 60 din wala bana ke .env ki EAA line badlo."""
    global TOK
    app_id = (os.environ.get("META_APP_ID") or "").strip()
    sec = (os.environ.get("META_APP_SECRET") or "").strip()
    d = requests.get(G + "debug_token", params={"input_token": TOK, "access_token": TOK}, timeout=30).json().get("data", {})
    exp = d.get("expires_at") or 0
    left = (exp - datetime.now(timezone.utc).timestamp()) / 86400 if exp else 999
    if left > days_left_min:
        return
    if not (app_id and sec):
        print(f"[token] {left:.1f} din bache; META_APP_ID/META_APP_SECRET .env me nahi, extend nahi hua")
        return
    r = requests.get(G + "oauth/access_token", params={"grant_type": "fb_exchange_token", "client_id": app_id,
                     "client_secret": sec, "fb_exchange_token": TOK}, timeout=30).json()
    new = r.get("access_token")
    if not new:
        print("[token] extend fail:", r.get("error", {}).get("message"))
        return
    import re
    env = ROOT / ".env"
    s = env.read_text(encoding="utf-8")
    s2, n = re.subn(r"(?m)^IG_ACCESS_TOKEN=EAA.*$", lambda m: "IG_ACCESS_TOKEN=" + new, s)
    if n != 1:
        print(f"[token] .env me EAA wali IG_ACCESS_TOKEN line {n} mili, kuch nahi badla")
        return
    env.write_text(s2, encoding="utf-8")
    TOK = new
    print("[token] 60 din wala token .env me likh diya")


extend_if_needed()

me = get("me", fields="id,name")
dbg = get("debug_token", input_token=TOK)
d = (dbg or {}).get("data", {})
exp = d.get("expires_at") or 0
print("token user:", (me or {}).get("name"), "| valid:", d.get("is_valid"), "| app:", d.get("application"),
      "| expires:", datetime.fromtimestamp(exp, timezone.utc).date() if exp else "never/unknown",
      "| scopes:", ",".join(d.get("scopes", [])))
gs = d.get("granular_scopes", [])
print("granular:", [(g["scope"], g.get("target_ids")) for g in gs])

acc = get("me/accounts", fields="name,instagram_business_account")
pages = (acc or {}).get("data", [])
print("pages:", [p["name"] for p in pages])
ig = next((p["instagram_business_account"]["id"] for p in pages if p.get("instagram_business_account")), None)
if not ig:
    sys.exit(f"IG account nahi mila. errors: {err}")
prof = get(ig, fields="username,followers_count,media_count")
print("ig:", prof)

media, nxt = [], None
while True:
    j = get(f"{ig}/media", fields="id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count",
            limit=50, **({"after": nxt} if nxt else {}))
    if not j:
        break
    media += j.get("data", [])
    nxt = j.get("paging", {}).get("cursors", {}).get("after") if j.get("paging", {}).get("next") else None
    if not nxt:
        break

METRICS = ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions",
           "ig_reels_avg_watch_time", "ig_reels_video_view_total_time", "follows", "profile_visits"]
for m in media:
    m["ins"] = {}
    for k in METRICS:  # ek-ek karke: koi metric na chale to baaki na rukein
        j = get(f"{m['id']}/insights", metric=k)
        if j and j.get("data"):
            v = j["data"][0].get("values", [{}])[0].get("value")
            if v is None:
                v = j["data"][0].get("total_value", {}).get("value")
            m["ins"][k] = v

out = {"pulled": date.today().isoformat(), "profile": prof, "token_expires": exp, "media": media, "errors": err}
p = ROOT / "stories" / (sys.argv[1] if len(sys.argv) > 1 else sys.exit("use: python -m studio.pull_xx <slug>")) / "reports" / f"ig_api_{date.today().isoformat()}.json"
p.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
print("saved", p, "| media", len(media), "| errors", len(err))
seen = set()
for e in err:
    key = (e["metric"], e["msg"][:60])
    if key not in seen:
        seen.add(key); print("ERR", e)
