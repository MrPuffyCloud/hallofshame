"""Meme of the day: picks the newest case not yet memed, fills an original template
with its real numbers, and writes data/meme.json. The page draws the meme from that file."""
import hashlib, json, os, re
from datetime import datetime
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
TZ = ZoneInfo("America/Toronto")

# The hand-made launch memes; used when no fresh case fits a template.
LIBRARY = [
    {"template": "lock", "top1": "Nobody:", "top2": "Oracle at 6:02 a.m.:", "date_line": "Wednesday, March 31", "time": "6:02",
     "sender": "Oracle Leadership", "subject": "Exciting news about your future!",
     "body": "Today is your last day. Your laptop already knows. We're so excited for your next chapter…",
     "credit": "Oracle, March 2026", "src": "CIO", "url": "https://www.cio.com/article/4153113/oracle-cuts-up-to-30000-jobs-globally-putting-enterprise-support-and-roadmaps-at-risk.html",
     "alt": "Nobody: Oracle at 6:02 a.m.: an email saying today is your last day"},
    {"template": "memo", "l1": "The memo, paragraph 1", "p1": "\u201cOur business is strong.\u201d", "l2": "The memo, paragraph 2",
     "p2": "\u201cSo 40% of you are fired.\u201d", "credit": "Block, Feb 2026", "src": "Yahoo Finance",
     "url": "https://finance.yahoo.com/news/blocks-ai-driven-staff-purge-174137388.html",
     "alt": "Block's memo: our business is strong, so 40% of you are fired"},
    {"template": "starter", "credit": "Amazon, Oracle, Meta 2026", "src": "company filings",
     "url": "https://mrpuffycloud.github.io/hallofshame/#file-pay", "alt": "The 2026 CEO starter pack"},
]


def num_part(a):
    m = re.search(r"[\d.,]+\s*[MBK]?", a or "")
    return m.group(0).strip() if m else ""


def build(c):
    """Return a meme for case c, or None if no template fits it honestly."""
    co, a, cat, s = c["co"], (c.get("a") or "").strip(), c["cat"], c.get("s", "")
    if a.endswith("+"):
        a = "over " + a[:-1]
    if s == "cleared" or not a:
        return None
    if c.get("auto") and cat != "layoffs" and s not in ("settlement", "ruling"):
        return None  # an agency's charge is an allegation; its dollar figure is not a penalty
    seed = int(hashlib.md5((co + c["d"]).encode()).hexdigest(), 16)
    base = {"credit": f"{co}, {datetime.fromisoformat(c['d'][:10]).strftime('%b %Y') if len(c['d']) >= 10 else c['d']}",
            "src": c.get("agency") or (urlparse(c["u"]).hostname or "source").replace("www.", ""), "url": c["u"],
            "note": "Settlement, no admission of wrongdoing" if s == "settlement" else ("Claimed by attackers, unconfirmed" if s == "claimed" else "")}
    if cat == "layoffs":
        n = num_part(a)
        if not n or not re.search(r"\d", n):
            return None
        if seed % 2:
            return {**base, "template": "memo", "l1": "The all-hands, slide 1", "p1": "\u201cWe're one big family.\u201d",
                    "l2": "The all-hands, slide 2", "p2": f"\u201c{n} of you are now estranged.\u201d",
                    "alt": f"{co}: we're one big family; {n} of you are now estranged"}
        when = datetime.fromisoformat(c["d"][:10]) if len(c["d"]) >= 10 else datetime.now(TZ)
        return {**base, "template": "lock", "top1": "Nobody:", "top2": f"{co} HR, first thing Monday:",
                "date_line": when.strftime("%A, %B %-d"), "time": "7:58", "sender": f"{co} Leadership",
                "subject": "A quick, exciting update on your role", "body": f"Great news: you're free! {n} of you, actually. Please leave your badge at the desk.",
                "alt": f"Nobody: {co} HR first thing Monday: great news, you're free, {n} of you"}
    if cat == "breach":
        p2 = f"\u201c{a.upper()} DISAGREE.\u201d" if s != "claimed" else f"Attackers: \u201c{a.upper()}.\u201d"
        return {**base, "template": "memo", "l1": "The breach notice", "p1": "\u201cWe take your privacy very seriously.\u201d",
                "l2": "The fine print", "p2": p2, "alt": f"{co}: we take your privacy very seriously. {a}."}
    if cat == "labour":
        return {**base, "template": "memo", "l1": "The careers page", "p1": "\u201cOur people are our greatest asset.\u201d",
                "l2": "The labour department", "p2": f"\u201cThat asset is owed {a}.\u201d", "alt": f"{co}: our people are our greatest asset; they are owed {a}"}
    p2 = f"\u201cSeriously enough to pay {a}.\u201d" if s == "settlement" else f"The regulator: \u201cThat'll be {a}.\u201d"
    return {**base, "template": "memo", "l1": "The press statement", "p1": "\u201cWe take compliance very seriously.\u201d",
            "l2": "The bill", "p2": p2, "alt": f"{co}: we take compliance very seriously. {a}."}


def make(cur, auto, force=False):
    path, hist_path = os.path.join(DATA, "meme.json"), os.path.join(DATA, "meme-history.json")
    today = datetime.now(TZ).date().isoformat()
    old = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None
    if old and old.get("date") == today and not force:
        return old
    hist = json.load(open(hist_path, encoding="utf-8")) if os.path.exists(hist_path) else []
    used = {h["key"] for h in hist}
    pool = sorted(cur["cases"] + auto, key=lambda c: c["d"], reverse=True)
    meme = None
    for c in pool:
        key = f"{c['co']}|{c['d']}|{c['h']}"
        if key in used:
            continue
        m = build(c)
        if m:
            meme, hist = {**m, "key": key}, hist + [{"key": key, "date": today}]
            break
    if not meme:
        meme = dict(LIBRARY[datetime.now(TZ).toordinal() % len(LIBRARY)], key="library")
    meme["date"] = today
    json.dump(meme, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(hist[-400:], open(hist_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return meme
