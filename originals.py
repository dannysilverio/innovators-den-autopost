"""Den originals watcher: every story published on theinnovatorsden.net gets its own carousel.

Each autopost run (every 2 hours, 9am to 9pm ET) asks the site for Den originals
(source "The Innovators Den"). Any live story from the last LOOKBACK_DAYS that has not had a
carousel yet is written up by Claude in the Den template and posted on that run, ahead of the
trend desk and the scheduled queue (one per run, so several new stories post 2 hours apart).

originals.json remembers which stories were handled, so nothing ever posts twice. Stories that
already had a hand-made carousel (same title in manual/queue, manual/done or posted.json) are
skipped and marked handled.
"""
import json, os, re, time, pathlib, datetime as dt, urllib.request, urllib.parse
from zoneinfo import ZoneInfo
import pick as P

ET = ZoneInfo("America/New_York")
SITE = os.environ.get("DEN_SITE", "https://theinnovatorsden.net").rstrip("/")
SEEN = P.ROOT / "originals.json"
BATCH = P.ROOT / "daily_batch.json"   # stories whose carousels go out one a day, in order
LOOKBACK_DAYS = int(os.environ.get("ORIGINALS_LOOKBACK_DAYS") or 7)
SOURCE = "The Innovators Den"

SUB_BRAND = {"Innovation": "BRAIN TRUST", "Art": "FRAME ROOM", "Culture": "THE STOOP", "Music": "TARIMA",
             "Business Growth": "THE MARGIN", "Business": "THE MARGIN", "Sports": "WALK-OFF",
             "Food & Wine": "BRINDIS", "Food": "BRINDIS", "Dining": "BRINDIS", "Health": "SECOND WIND",
             "Travel": "CARRY-ON CULTURE", "Astrology": "RISING SIGN", "Law": "COUNSEL HOUR",
             "Finance": "CAPITAL CIPHER", "Spotlight": "THE DEBUT"}


def norm(t):
    return re.sub(r"[^a-z0-9]+", " ", P.clean(t).lower()).strip()


def load_seen():
    return P.load(SEEN, {"seen": {}})


def fetch():
    q = urllib.parse.urlencode({"sourceName": SOURCE, "status": "approved", "includeContent": "1", "limit": 60})
    return P.get(f"{SITE}/api/articles?{q}")


def already_made():
    """Titles that already have a carousel (queued, done or posted)."""
    titles = {norm(e.get("title", "")) for e in P.load(P.POSTED, []) if not e.get("dry_run")}
    for d in ("queue", "done"):
        for f in (P.ROOT / "manual" / d).glob("*.json"):
            try: titles.add(norm(json.loads(f.read_text()).get("title", "")))
            except Exception: pass
    return titles - {""}


def live_at(a):
    for k in ("publishAt", "createdAt"):
        if a.get(k):
            try: return dt.datetime.fromisoformat(a[k].replace("Z", "+00:00"))
            except Exception: pass
    return None


def kind_of(a):
    """Evergreen stories are paced on purpose (Danny, Nov 26, 2026): lists go out ONE a week, on Wednesdays at 8:30am ET,
    and artist explainers at most one a day. Everything else keeps posting on the next run."""
    tags = str(a.get("tags") or "").lower()
    if "evergreen-list" in tags: return "list"
    if "artist-explainer" in tags: return "artist"
    return "story"


def week_of(now):
    y, w, _ = now.isocalendar()
    return f"{y}-W{w:02d}"


def list_window(now):
    """Wednesday 8:30am to noon ET. The 9am and 11am runs are the fallback if the 8:30 run is late."""
    return now.weekday() == 2 and (now.hour, now.minute) >= (8, 30) and now.hour < 12


def fetch_one(aid, tries=3):
    for n in range(tries):
        try: return P.get(f"{SITE}/api/articles/{aid}")
        except Exception:
            if n == tries - 1: raise
            time.sleep(10 * (n + 1))


def next_in_batch(state, made, now, now_et, say=print):
    """The day's carousel from daily_batch.json: (story or None, ids still waiting). One a day, in the file's order."""
    batch = P.load(BATCH, {}) or {}
    if batch.get("paused"):
        return None, {s["id"] for s in batch.get("stories", []) if s["id"] not in state["seen"]}
    left = [s for s in batch.get("stories", []) if s["id"] not in state["seen"] and norm(s["title"]) not in made]
    ids = {s["id"] for s in left}
    if not left:
        return None, ids
    if now_et.weekday() in batch.get("skip_weekdays", []):
        say(f"{len(left)} batch carousel(s) waiting: no batch post today")
        return None, ids
    if state.get("batch_day") == now_et.date().isoformat():
        say(f"{len(left)} batch carousel(s) waiting: one posts a day")
        return None, ids
    for s in left:
        try: a = fetch_one(s["id"])
        except Exception as e:
            say(f"batch story '{s['title']}' could not be loaded: {e}"); continue
        at = live_at(a)
        body = P.clean(a.get("content") or "")
        if a.get("status") not in (None, "approved") or not at or at > now or len(body) < 600:
            say(f"batch story '{s['title']}' is not live yet, trying the next one"); continue
        return {**a, "title": P.clean(a["title"]), "body": body[:14000], "_kind": "batch"}, ids
    return None, ids


def next_original(say=print):
    """Next live Den original that still needs a carousel. Returns (story, seen_state).
    Order: the weekly evergreen list when its Wednesday slot is open, then regular stories (oldest first),
    then the day's carousel from daily_batch.json, then one artist explainer a day. While the batch has stories
    left, the weekly list slot waits so two lists never land on the same day."""
    state = load_seen()
    seen = state.setdefault("seen", {})
    made = already_made()
    now = dt.datetime.now(dt.timezone.utc)
    now_et = dt.datetime.now(ET)
    batch_story, batch_ids = next_in_batch(state, made, now, now_et, say)
    expired = {norm(x) for x in (P.load(BATCH, {}) or {}).get("expired", [])}
    todo = {"list": [], "story": [], "artist": []}
    for a in fetch():
        if a.get("sourceName") != SOURCE or a.get("status") not in (None, "approved") or a["id"] in seen:
            continue
        if a["id"] in batch_ids or norm(a["title"]) in expired:
            continue   # in the daily batch, or its date has passed
        kind = kind_of(a)
        at = live_at(a)
        if not at or at > now or (kind == "story" and (now - at).days >= LOOKBACK_DAYS):
            continue   # evergreen stories wait in line for their slot, so they have no lookback limit
        if norm(a["title"]) in made:
            seen[a["id"]] = {"title": P.clean(a["title"]), "how": "already had a carousel",
                             "at": dt.datetime.now(ET).isoformat(timespec="minutes")}
            continue
        body = P.clean(a.get("content") or "")
        if len(body) < 600:
            say(f"original '{a['title']}' has no full text yet, will retry next run")
            continue
        todo[kind].append((at, {**a, "title": P.clean(a["title"]), "body": body[:14000], "_kind": kind}))
    for k in todo: todo[k].sort(key=lambda x: x[0])
    if todo["list"] and not batch_ids:
        if list_window(now_et) and state.get("evergreen_week") != week_of(now_et):
            return todo["list"][0][1], state
        say(f"{len(todo['list'])} evergreen list(s) waiting: one posts each Wednesday at 8:30am ET")
    if todo["story"]:
        return todo["story"][0][1], state
    if batch_story:
        return batch_story, state
    if todo["artist"]:
        if state.get("artist_day") != now_et.date().isoformat():
            return todo["artist"][0][1], state
        say(f"{len(todo['artist'])} artist explainer(s) waiting: one posts a day")
    return None, state


PROMPT = """You make Instagram carousels for The Innovators Den, a NYC media network for Black, Brown, Latino and underrepresented innovators. Tagline: "For Us. By Us."

This is one of the Den's OWN original stories, written by its founder and published on theinnovatorsden.net, bylined "By The Innovators Den". Turn it into a carousel (up to 10 slides total) plus captions that make people stop, swipe to the end and tap the link in bio for the full story.

Voice: keep the story's own voice. It is the Den's writing, so carry over its wordplay, metaphors, double and triple meanings and its strongest lines (you may reuse its exact phrases). Confident, culture-forward, NYC energy, warm, never corporate. The carousel must still tell the story COMPLETELY: someone who only swipes should get the whole arc.

Return ONLY valid JSON matching this schema:
{
 "hook": "cover headline, max 55 characters, the single most striking word or number wrapped in *asterisks*. Stop the scroll in under 2 seconds with the story's sharpest tension, image or line. Never a generic label",
 "dek": "one sentence, max 90 characters",
 "slides": [ {"label": "1-3 words", "text": "..."}, "... 3 to 8 story slides in the story's own order, the last one lands the meaning ..." ],
 "cta_line": "punchy closing line, max 40 characters, one phrase in *asterisks*",
 "question": "max 90 characters. ONE low-effort question specific to this story, answerable in 1 to 5 words (this-or-that, rate it, your experience, fill in the blank). Never 'Thoughts?'",
 "first_comment": "the Den's own first comment, max 150 characters: one extra detail from the story or a follow-up question. Conversational, no hashtags, no links",
 "photo_subjects": ["exact English Wikipedia article title of the main place, person or thing, best first", "up to 2 fallbacks"],
 "photo_caption": "max 70 characters naming what the cover image shows, only facts from the story",
{viral_schema}
 "caption_instagram": "120-180 words. First sentence restates the hook and naturally includes the 2-3 words people would search for this story. 3 short paragraphs in the story's voice. End with the question, then one share prompt naming who should get it, then 'Full story: link in bio.' then the hashtags list, #TheInnovatorsDen and the sub-brand hashtag (#{brand_tag}), 5 hashtags total at most (Instagram's hard cap)",
 "caption_reel": "40-80 words: keyword-rich first sentence, the 2 strongest moments, the question, the share prompt, the same hashtags",
 "caption_facebook": "80-130 words, conversational, ends with the question, then 'Read the full story: {url}'. No hashtags except #TheInnovatorsDen",
 "caption_linkedin": "120-200 words, a sharper angle for founders, operators and creatives, short paragraphs, end with the question, no URLs, 3 hashtags max"
}
Slide rules (the cover and closing slide are added automatically):
- 3 to 8 story slides, as many as the story needs. Every slide is a complete thought: no cliffhangers, no sentence split across slides, no "..." endings.
- Each slide "text" is 60 to 160 characters. Wrap 1-2 key phrases per slide in *asterisks*.
{viral_rules}
Hard rules:
- Use ONLY facts, names, numbers and quotes that are in the story. Never invent anything.
- Keep the story's hedges: a projection stays a projection ("projected", "expected"), an estimate stays an estimate, a belief stays a belief.
- Never use em dashes or en dashes anywhere. Use commas, periods or parentheses.
- If the story touches faith, spiritual practice, family or anyone's private life, stay as respectful and discreet as the story itself is. Do not add detail it does not give.
- No partisan political takes. No buzzwords (synergy, leverage, elevate, game-changer, revolutionize).

Sub-brand: {brand} (topic: {topic})
Story URL: {url}
Headline: {title}
Dek: {summary}
Story:
{body}
"""


import viral as V
PROMPT = PROMPT.replace("{viral_schema}", V.SCHEMA).replace("{viral_rules}", V.RULES)


CHECK = """You are the fact-checker for The Innovators Den. Below are a story and the carousel copy written from it. Check EVERY claim in the copy (hook, dek, slides, question, comments, titles and every caption) against the story, one by one: numbers, dates, prices, names, places, comparisons ("higher than", "past", "first", "only", "most") and causes.
A claim is wrong if the story does not say it, if it is only true for part of what it names (for example one city but not another), or if it drops a limit the story gives. Fix each wrong or overstated claim with the smallest rewording that makes it match the story, keeping the voice and the length limits. Leave correct lines exactly as they are.
Return ONLY the full corrected JSON, same keys, plus "fact_fixes": a list of short notes on what you changed (empty list if nothing).

STORY:
{body}

COPY:
{copy}
"""


def fact_check(c, story, ask):
    """Second read of the copy against the story. If it fails twice, nothing posts on this run (the caller retries later)."""
    prompt = CHECK.replace("{copy}", json.dumps(c, ensure_ascii=False)).replace("{body}", story["body"])
    for n in range(2):
        try:
            fixed = ask([{"role": "user", "content": prompt}])
            notes = fixed.pop("fact_fixes", [])
            missing = [k for k in c if k not in fixed]
            if missing or len(fixed["slides"]) < 3: raise ValueError(f"missing {missing}")
            if len(P.validate(fixed)) > len(P.validate(c)): raise ValueError(f"broke the format: {P.validate(fixed)}")
            print("fact check:", notes or "no changes")
            return fixed
        except Exception as e:
            print("fact check retry:", e)
    raise RuntimeError("fact check did not finish")


def write_copy(story):
    url = story.get("sourceUrl") or SITE
    brand = SUB_BRAND.get(story.get("topic"), "THE INNOVATORS DEN")
    tag = re.sub(r"[^A-Za-z]", "", brand.title())
    prompt = (PROMPT.replace("{brand_tag}", tag).replace("{brand}", brand).replace("{topic}", story.get("topic") or "")
              .replace("{url}", url).replace("{title}", story["title"]).replace("{summary}", P.clean(story.get("summary")))
              .replace("{body}", story["body"]))

    def ask(msgs):
        res = P.post_anthropic({"model": P.MODEL, "max_tokens": 16000, "messages": msgs})
        text = "".join(b.get("text", "") for b in res["content"] if b.get("type") == "text")
        return json.loads(text[text.find("{"): text.rfind("}") + 1])

    msgs = [{"role": "user", "content": prompt}]
    c = ask(msgs)
    probs = P.validate(c)
    if probs:
        print("revising copy:", probs)
        c2 = ask(msgs + [{"role": "assistant", "content": json.dumps(c)},
                         {"role": "user", "content": "Fix these problems and return the full corrected JSON only: " + "; ".join(probs)}])
        c = c2 if len(P.validate(c2)) < len(probs) else c
    c = fact_check(c, story, ask)
    c["slides"] = P.fit(c["slides"])
    c = P.scrub(c)
    for k in [k for k in c if k.startswith("caption_")]:
        c[k] = c[k].replace("*", "")
    c["kicker"] = brand
    return c


def story_photo(story, dest):
    """The story's own featured image from the site, used on the cover."""
    img = story.get("imageUrl")
    if not img: return None
    if story.get("_kind") == "batch":   # the 4:3 crop frames the lettering in the photo
        img = f"/api/assets/crops/{img.rsplit('/', 1)[-1].rsplit('.', 1)[0]}-4x3.jpg"
    url = img if img.startswith("http") else SITE + "/" + img.lstrip("/")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "den-autopost/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
        if len(data) < 5000: return None
        pathlib.Path(dest).write_bytes(data)
        ai = re.search(r"AI[- ]generated", story.get("content") or "", re.I)
        credit = "AI-generated illustration: The Innovators Den" if ai else "Image: The Innovators Den"
        return {"path": str(dest), "credit": credit, "subject": story["title"]}
    except Exception as e:
        print("story image download failed:", e)
        return None


def build_post(story, out_dir, say=print):
    copy = write_copy(story)
    post = {**copy, "story_id": "den-original-" + story["id"], "topic": story.get("topic") or "Culture",
            "title": story["title"], "source_name": SOURCE, "source_url": story.get("sourceUrl") or SITE,
            "credit_line": "By The Innovators Den", "writer": "claude", "mode": "original", "trend": None}
    ph = story_photo(story, out_dir / "photo.jpg")
    if not ph:
        try:
            from photo import find_photo
            ph = find_photo(copy.get("photo_subjects") or [], out_dir / "photo.jpg")
        except Exception as e:
            say(f"photo lookup failed: {e}")
    if ph:
        if story.get("_kind") == "batch": post["cover_style"] = "signage"
        ph["caption"] = copy.get("photo_caption") or ph["subject"]
        post["photo"] = ph
        say(f"cover photo: {ph['credit']}")
    return post


def mark(state, story, how):
    now = dt.datetime.now(ET)
    state.setdefault("seen", {})[story["id"]] = {"title": story["title"], "how": how,
                                                 "at": now.isoformat(timespec="minutes")}
    if story.get("_kind") == "list": state["evergreen_week"] = week_of(now)
    if story.get("_kind") == "batch": state["batch_day"] = now.date().isoformat()
    if story.get("_kind") == "artist": state["artist_day"] = now.date().isoformat()
    return state


if __name__ == "__main__":
    s, _ = next_original()
    print("next original:", s and s["title"])
