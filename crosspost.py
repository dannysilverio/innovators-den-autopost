"""Copies each new Den carousel to LinkedIn, Facebook, TikTok and Pinterest through Metricool (Danny's yes, Dec 28, 2026).

The daily scheduled task in Claude runs this, because Metricool is only reachable from there:
  python crosspost.py plan                      -> writes crosspost/plan.json: the exact posts still to schedule
  python crosspost.py done RUN_ID NETWORK ID    -> records one as scheduled so it never goes out twice
Only carousels the autopost really published since START and within MAX_AGE_H count. Instagram, Threads and
YouTube already get theirs from publish.py. Facebook is skipped on its own if publish.py posted it.
Pinterest gets a tall pin, and only for the Den's own stories (a pin has to link to a page on our site).
"""
import json, pathlib, re, sys, datetime as dt
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).parent
ET = ZoneInfo("America/New_York")
RAW = "https://raw.githubusercontent.com/dannysilverio/innovators-den-autopost/main/"
LOG, PLAN = ROOT / "crosspost/log.json", ROOT / "crosspost/plan.json"
START = dt.datetime(2026, 12, 28, 18, 0, tzinfo=ET)
MAX_AGE_H = 50          # covers one missed day; older than that is stale
MAX_PER_NETWORK = 3     # per daily run
SLOT = {"linkedin": (13, 45), "facebook": (15, 10), "tiktok": (18, 5), "pinterest": (20, 15)}   # first post of the day
TIKTOK_END = "assets/tiktok_follow.jpg"      # last slide on TikTok only: follow the Den, sign up at /join
TIKTOK_FOLLOW = "Follow for more New York stories."
GAP_MIN = 65            # between two posts on the same network
BOARDS = {"Food & Wine": "871094821616248272", "Food": "871094821616248272", "Dining": "871094821616248272",
          "Culture": "871094821616248275", "Travel": "871094821616248274", "Astrology": "871094821616248276",
          "Art": "871094821616248277", "Sports": "871094821616261418", "Music": "Music and Concerts",
          "Business Growth": "Business and Entrepreneurship", "Business": "Business and Entrepreneurship",
          "Health": "Health and Wellness", "Law": "Law and Your Rights", "Finance": "Money and Personal Finance",
          "Innovation": "Tech and Innovation", "Spotlight": "People to Know"}


def load(p, d): return json.loads(p.read_text()) if p.exists() else d
def clean(t): return re.sub(r"\s*[\u2014\u2013]\s*", ", ", (t or "").replace("*", "")).strip()


def with_follow(caption):
    """Puts the follow line after the question and before the hashtags."""
    if "follow" in caption.lower(): return caption
    i = caption.find("#")
    body, tags = (caption, "") if i < 0 else (caption[:i].rstrip(), caption[i:])
    return f"{body} {TIKTOK_FOLLOW} {tags}".strip()


def due(now):
    log = load(LOG, {})
    for e in load(ROOT / "posted.json", []):
        if e.get("dry_run") or not e.get("run_id") or not e.get("posted_at"): continue
        at = dt.datetime.fromisoformat(e["posted_at"])
        if at < START or (now - at).total_seconds() > MAX_AGE_H * 3600: continue
        if not any(isinstance(r, dict) and r.get("ok") for r in e.get("results", {}).values()): continue
        d = ROOT / "public" / e["run_id"]
        slides = sorted(d.glob("carousel_*.jpg"))
        if len(slides) < 2 or not (d / "post.json").exists(): continue
        post = json.loads((d / "post.json").read_text())
        if post.get("video_file"): continue   # reels are cross-posted by hand with their own captions
        yield e, post, slides, set(log.get(e["run_id"], {}))


def plan(now=None):
    now = now or dt.datetime.now(ET)
    out, used, notes = [], {}, []
    for e, post, slides, done in due(now):
        rid, title = e["run_id"], clean(post["title"])
        media = [RAW + str(s.relative_to(ROOT)) for s in slides]
        pc = post.get("platform_copy") or {}
        den = "/stories/" in (post.get("source_url") or "") and "theinnovatorsden.net" in post["source_url"]
        alt = [clean(post.get("hook")) + ". " + clean(post.get("dek"))] + [clean(s["text"]) for s in post["slides"]] + [clean(post.get("cta_line"))]
        alt = (alt + [title] * len(media))[:len(media)]
        for net in SLOT:
            if net in done or (net == "facebook" and (e["results"].get("facebook") or {}).get("ok")): continue
            if net == "pinterest" and not den: continue
            if used.get(net, 0) >= MAX_PER_NETWORK: notes.append(f"{net}: {title} waits for the next run"); continue
            h, m = SLOT[net]
            base = max(now.replace(hour=h, minute=m, second=0, microsecond=0), now + dt.timedelta(minutes=20))
            when = base + dt.timedelta(minutes=GAP_MIN * used.get(net, 0))
            if when.date() != now.date(): notes.append(f"{net}: {title} waits for the next run"); continue
            info = {"autoPublish": True, "draft": False, "shortener": False, "descendants": [], "firstCommentText": "",
                    "hasNotReadNotes": False, "media": media, "mediaAltText": alt, "providers": [{"network": net}],
                    "publicationDate": {"dateTime": when.strftime("%Y-%m-%dT%H:%M:%S"), "timezone": "America/New_York"}}
            if net == "linkedin":
                info["text"] = clean((pc.get("linkedin") or {}).get("text") or post["caption_linkedin"])
                info["linkedinData"] = {"type": "post", "previewIncluded": True, "publishImagesAsPDF": False}
            elif net == "facebook":
                info["text"] = clean(post["caption_facebook"]); info["facebookData"] = {"type": "POST"}
            elif net == "tiktok":
                info["text"] = with_follow(clean((pc.get("tiktok") or {}).get("caption") or post.get("caption_tiktok") or post["caption_reel"]))
                if (ROOT / TIKTOK_END).exists():
                    info["media"] = media + [RAW + TIKTOK_END]
                    info["mediaAltText"] = alt + ["Follow @theinnovatorsden on TikTok. Sign up free at theinnovatorsden.net/join"]
                info["tiktokData"] = {"privacyOption": "PUBLIC_TO_EVERYONE", "title": re.sub(r"\s+\S*$", "", title[:90]) if len(title) > 90 else title,
                                      "autoAddMusic": True, "photoCoverIndex": 0}
            else:
                slug = post["source_url"].split("?")[0].rstrip("/").rsplit("/", 1)[-1]
                img = ROOT / "pins/img" / f"{slug}.jpg"
                if not img.exists():
                    try:
                        import pin
                        pin.render(post["source_url"], img)
                    except (Exception, SystemExit) as x:
                        notes.append(f"pinterest: no pin for {title} ({x})"); continue
                info.update(media=[RAW + f"pins/img/{slug}.jpg"], mediaAltText=[alt[0]],
                            text=clean(f"{post.get('dek', '')} Read the full story on The Innovators Den."))
                info["pinterestData"] = {"boardId": BOARDS.get(post.get("topic"), "Guides and Best Lists"), "pinTitle": title[:100],
                                         "pinLink": post["source_url"], "pinNewFormat": True, "isAiGenerated": True, "isAiGeneratedPerson": False}
            out.append({"run_id": rid, "network": net, "title": title, "date": when.isoformat(timespec="seconds"), "info": info})
            used[net] = used.get(net, 0) + 1
    PLAN.write_text(json.dumps({"made_at": now.isoformat(timespec="minutes"), "notes": notes, "posts": out}, indent=1, ensure_ascii=False))
    print(f"{len(out)} post(s) to schedule"); [print(" ", p["date"][:16], p["network"], "|", p["title"]) for p in out]; [print("  note:", n) for n in notes]
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["done"]:
        rid, net, mid = sys.argv[2:5]
        log = load(LOG, {}); log.setdefault(rid, {})[net] = {"metricool_id": mid, "at": dt.datetime.now(ET).isoformat(timespec="minutes")}
        LOG.write_text(json.dumps(log, indent=1)); print("logged", rid, net)
    else:
        plan()
