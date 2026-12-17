#!/usr/bin/env python3
"""Pull fresh regulator press releases and WARN layoff notices into data/auto.json,
write feed.xml, then make the meme of the day.

Standard library only, apart from the optional `warn-scraper` package for WARN notices.
Every source is fetched on its own; one failing source never stops the run.
"""
import csv, glob, html, json, os, re, subprocess, sys, tempfile, urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime, format_datetime
from xml.etree import ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
UA = "Mozilla/5.0 (compatible; HallOfShameholders/1.0; +https://github.com/MrPuffyCloud/hallofshame)"
SITE = "https://mrpuffycloud.github.io/hallofshame/"
KEEP_DAYS = 120

SOURCES = [
    # name, url, region, kind
    ("FTC", "https://www.ftc.gov/feeds/press-release.xml", "US", "rss"),
    ("DOJ", "https://www.justice.gov/api/v1/press_releases.json?pagesize=50&sort=date&direction=DESC", "US", "doj"),
    ("SEC", "https://www.sec.gov/news/pressreleases.rss", "US", "rss"),
    ("US Labor Dept", "https://www.dol.gov/rss/releases.xml", "US", "rss"),
    ("NLRB", "https://www.nlrb.gov/rss/rssPressReleases.xml", "US", "rss"),
    ("UK FCA", "https://www.fca.org.uk/news/rss.xml", "UK", "rss"),
    ("Competition Bureau Canada", "https://api.io.canada.ca/io-server/gc/news/en/v2?dept=competitionbureau&type=newsreleases&sort=publishedDate&orderBy=desc&pick=50&format=atom", "Canada", "atom"),
]
WARN_STATES = ["ca", "wa", "ny", "tx", "nj", "il"]
WARN_MIN = 100  # only notices affecting at least this many people

# What counts as corporate misconduct or a corporate penalty.
KEEP = re.compile(r"settle|penalt|fine[ds]?\b|agrees? to pay|ordered to pay|to pay \$|back wages|violat|deceptiv|"
                  r"fraud|antitrust|monopol|breach|unfair labor|charges? .*(compan|corp|inc)|misled|misleading|"
                  r"kickback|false claims|overcharg|junk fee|price.fixing|cartel|abuse of dominance", re.I)
CORP = re.compile(r"\b(inc|corp|corporation|company|co|llc|l\.l\.c|ltd|limited|plc|group|holdings|bank|"
                  r"technologies|systems|pharma\w*|health\w*|airlines?|motors|financial|capital|partners|"
                  r"international|industries|services|stores|markets|energy|brands|labs?|communications|"
                  r"insurance|securities|the [A-Z]\w+ Group)\b\.?", re.I)
WHO = re.compile(r"^(?:the\s+)?(.{2,80}?)\s+(?:and\s+(?:its|related|affiliates?).{0,40}?\s+)?"
                 r"(?:agrees?|agreed|to pay|will pay|pays?|paid|settles?|settled|ordered|charged|fined|"
                 r"admits?|pleads?|resolves?|must|owes?|reaches)\b", re.I)
AMOUNT = re.compile(r"((?:US|C|CA|A)?\$|€|£)\s?(\d[\d,]*(?:\.\d+)?)\s*(million|billion|thousand|M\b|B\b|bn\b)?", re.I)


def get(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def clean(s):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", s).strip()


def parse_date(s):
    if not s:
        return None
    s = s.strip()
    for f in (lambda x: parsedate_to_datetime(x),
              lambda x: datetime.fromisoformat(x.replace("Z", "+00:00")),
              lambda x: datetime.fromtimestamp(int(x), timezone.utc),
              lambda x: datetime.strptime(x[:10], "%Y-%m-%d"),
              lambda x: datetime.strptime(x, "%m/%d/%Y"),
              lambda x: datetime.strptime(x, "%A, %B %d, %Y - %H:%M")):
        try:
            d = f(s)
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except Exception:
            pass
    return None


def items_from_feed(raw, kind):
    if kind == "doj":
        for r in json.loads(raw).get("results", []):
            yield r.get("title"), r.get("url"), r.get("date") or r.get("created"), r.get("teaser") or r.get("body", "")[:600]
        return
    root = ET.fromstring(raw)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    if root.tag.endswith("feed"):
        for e in root.findall("a:entry", ns):
            link = e.find("a:link", ns)
            yield (e.findtext("a:title", "", ns), link.get("href") if link is not None else "",
                   e.findtext("a:published", "", ns) or e.findtext("a:updated", "", ns),
                   e.findtext("a:summary", "", ns) or e.findtext("a:content", "", ns))
    else:
        for e in root.iter("item"):
            yield e.findtext("title"), e.findtext("link"), e.findtext("pubDate") or e.findtext("{http://purl.org/dc/elements/1.1/}date"), e.findtext("description")


def money(text):
    best = None
    for m in AMOUNT.finditer(text or ""):
        cur, num, unit = m.group(1), float(m.group(2).replace(",", "")), (m.group(3) or "").lower()
        mult = {"billion": 1e9, "b": 1e9, "bn": 1e9, "million": 1e6, "m": 1e6, "thousand": 1e3}.get(unit, 1)
        v = num * mult
        if v >= 100000 and (best is None or v > best[0]):
            best = (v, cur.replace("US$", "$").replace("CA$", "C$"))
    if not best:
        return ""
    v, cur = best
    return f"{cur}{v/1e9:.2f}B".replace(".00B", "B") if v >= 1e9 else f"{cur}{v/1e6:.1f}M".replace(".0M", "M")


AGENCY_FIRST = re.compile(r"^(?:the\s+)?(?:SEC|FTC|FCA|CFPB|OSHA|NLRB|EEOC|Justice Department|Department of Justice|"
    r"U\.?S\.? Department of Labor|Department of Labor|Labor Department|Competition Bureau|Federal Trade Commission|"
    r"Commission|Regulator|Attorney General)\b.{0,40}?\b(?:charges|sues|fines|warns|penalizes|penalises|orders|"
    r"bans|censures|takes action against|obtains .{0,40}? against|secures .{0,60}? from|reaches .{0,40}? with|"
    r"settles with|recovers .{0,40}? from|cites|files (?:suit|complaint) against)\s+(.{2,80}?)"
    r"(?:\s+(?:with|for|over|to|about|in|after|on|that|regarding|concerning)\b|[,:;]|$)", re.I)
DESCRIPTOR = re.compile(r"^(?:(?:registered\s+)?investment advis[eo]rs?|broker-dealers?|former|wall street|"
    r"global|the|company|firm|bank|lender|retailer|employer|contractor|operator|staffing company)\s+", re.I)


def who(title):
    m = WHO.match(title or "") or AGENCY_FIRST.match(title or "")
    if not m:
        return ""
    name = m.group(1).strip(" ,.:;\"'")
    while DESCRIPTOR.match(name):
        name = DESCRIPTOR.sub("", name, count=1)
    name = re.sub(r"^[A-Z][\w.]*(?:[ -][A-Z][\w.]*)?-[Bb]ased\s+", "", name)
    name = re.split(r",?\s+(?:and|&)\s+(?:its\s+|their\s+)?(?:former\s+)?(?:CEO|CFO|COO|founders?|co-founders?|executives?|officers?|owners?|president|chairman|principals?|affiliates?|subsidiar\w+)\b", name, flags=re.I)[0].strip(" ,")
    if re.search(r"(?i)\b(co-?founders?|ceo|cfo|executives?|individuals?|officers?|employees?|owners?|residents?|brothers?|defendants?)\b", name):
        return ""
    # Only organisations: never a private individual.
    words = name.split()
    if len(words) > 9 or re.match(r"(?i)(former|ex-|man|woman|two|three|four|\d)", name):
        return ""
    if CORP.search(name) or "&" in name:
        return name
    if len(words) == 1 and name[:1].isupper() and len(name) > 2:
        return name  # a single brand name such as "Walgreens"
    return ""


def category(text):
    t = text.lower()
    if re.search(r"breach|privacy|personal data|data protection|cyber", t):
        return "breach"
    if re.search(r"wage|overtime|labor|labour|union|worker|osha|safety|child labor", t):
        return "labour"
    return "enforcement"


def status(text):
    t = text.lower()
    if re.search(r"settle|agrees? to pay|consent (decree|agreement|order)|resolve", t):
        return "settlement"
    if re.search(r"ordered|ruling|tribunal|court (finds|rules)|jury|verdict|fined|penalty notice|final notice", t):
        return "ruling"
    return "release"


def pull_regulators(report):
    out = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)
    for name, url, region, kind in SOURCES:
        n, seen, sample, why = 0, 0, [], {"old": 0, "nokw": 0, "noco": 0}
        try:
            for title, link, date, summ in items_from_feed(get(url), kind):
                title, summ = clean(title), clean(summ)
                d = parse_date(date)
                seen += 1
                if len(sample) < 4:
                    sample.append(f"{date} | {title[:90]}")
                if not title or not link or not d or d < cutoff or d > datetime.now(timezone.utc) + timedelta(days=1) or not link.startswith("http"):
                    why["old"] += 1
                    continue
                text = f"{title} {summ}"
                if not KEEP.search(text) or re.search(r"(?i)enters administration|named regional|appoint|grants? available|launch(es)? ", title):
                    why["nokw"] += 1
                    continue
                co = who(title)
                if not co:
                    why["noco"] += 1
                    continue
                out.append({"d": d.date().isoformat(), "co": co, "cat": category(text), "s": status(text),
                            "r": region, "agency": name, "h": title, "a": money(text), "u": link,
                            "auto": True})
                n += 1
            report.append({"name": name, "ok": True, "count": n, "seen": seen, "dropped": why, "sample": sample})
        except Exception as e:  # keep going
            report.append({"name": name, "ok": False, "error": str(e)[:160]})
    return out


def pull_warn(report):
    """WARN notices via the open-source warn-scraper package (Big Local News)."""
    out = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=60)
    now1 = datetime.now(timezone.utc) + timedelta(days=1)
    with tempfile.TemporaryDirectory() as tmp:
        for st in WARN_STATES:
            n = 0
            try:
                subprocess.run(["warn-scraper", st, "--data-dir", tmp], check=True, timeout=600,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                path = (glob.glob(os.path.join(tmp, "exports", f"{st}.csv")) or glob.glob(os.path.join(tmp, "**", f"{st}.csv"), recursive=True))[0]
                with open(path, newline="", encoding="utf-8", errors="replace") as f:
                    rows = list(csv.DictReader(f))
                if not rows:
                    raise ValueError("empty")
                cols = list(rows[0].keys())
                def pick(keys, avoid=()):
                    for k in keys:
                        for c in cols:
                            lc = c.lower()
                            if k in lc and not any(a in lc for a in avoid):
                                return c
                    return None
                c_co = pick(("company", "employer", "business", "organization"), ("address", "city"))
                c_n = pick(("employees affected", "number of employees", "affected", "employees", "workers", "number"), ("date", "type", "id"))
                c_d = pick(("notice date", "received", "date of notice", "notice", "warn date"), ("effective", "layoff date", "closure"))
                for r in rows:
                    d = parse_date((r.get(c_d) or "").strip())
                    try:
                        cnt = int(re.sub(r"[^\d]", "", r.get(c_n) or "") or 0)
                    except ValueError:
                        cnt = 0
                    co = clean(r.get(c_co))
                    if not d or d < cutoff or d > now1 or cnt < WARN_MIN or cnt > 50000 or not co:
                        continue
                    out.append({"d": d.date().isoformat(), "co": co.title() if co.isupper() else co, "cat": "layoffs",
                                "s": "disclosed", "r": "US", "agency": f"WARN notice · {st.upper()}",
                                "h": f"Files WARN notice for {cnt:,} layoffs in {st.upper()}", "a": f"{cnt:,} jobs",
                                "n": cnt, "u": "https://github.com/biglocalnews/warn-scraper", "auto": True})
                    n += 1
                report.append({"name": f"WARN {st.upper()}", "ok": True, "count": n})
            except Exception as e:
                report.append({"name": f"WARN {st.upper()}", "ok": False, "error": str(e)[:160]})
    return out


def write_feed(cur, auto, meme):
    rows = sorted(cur["cases"] + auto, key=lambda c: c["d"], reverse=True)[:40]
    rss = ET.Element("rss", version="2.0")
    ch = ET.SubElement(rss, "channel")
    for k, v in (("title", "The Hall of Shame-holders"), ("link", SITE),
                 ("description", "Honouring outstanding achievement in shareholder value: layoffs, fines, breaches and labour rulings, with sources.")):
        ET.SubElement(ch, k).text = v
    if meme:
        it = ET.SubElement(ch, "item")
        ET.SubElement(it, "title").text = f"Meme of the day: {meme.get('alt', '')}"
        ET.SubElement(it, "link").text = SITE + "#meme"
        ET.SubElement(it, "guid").text = SITE + "#meme-" + meme["date"]
    for c in rows:
        it = ET.SubElement(ch, "item")
        ET.SubElement(it, "title").text = f"{c['co']}: {c['h']}"
        ET.SubElement(it, "link").text = c["u"]
        ET.SubElement(it, "guid").text = c["u"] + "#" + c["d"]
        ET.SubElement(it, "description").text = (c.get("a") or "") + (" · auto-collected, unreviewed" if c.get("auto") else "")
        d = parse_date(c["d"]) or datetime.now(timezone.utc)
        ET.SubElement(it, "pubDate").text = format_datetime(d)
    ET.ElementTree(rss).write(os.path.join(ROOT, "feed.xml"), encoding="utf-8", xml_declaration=True)


def main():
    cur = json.load(open(os.path.join(DATA, "curated.json"), encoding="utf-8"))
    path = os.path.join(DATA, "auto.json")
    old = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"items": []}
    report = []
    fresh = pull_regulators(report) + pull_warn(report)
    seen, items = set(), []
    cutoff = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).date().isoformat()
    for it in sorted(fresh + old.get("items", []), key=lambda c: c["d"], reverse=True):
        key = it["u"] + "|" + it["co"] + "|" + it["d"]
        if key in seen or it["d"] < cutoff or it["d"] > datetime.now(timezone.utc).date().isoformat() or (it.get("n") or 0) > 50000:
            continue
        seen.add(key)
        items.append(it)
    json.dump({"updated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "sources": report, "items": items[:300]},
              open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    sys.path.insert(0, os.path.dirname(__file__))
    import meme
    m = meme.make(cur, items, force="--force-meme" in sys.argv)
    write_feed(cur, items, m)
    ok = sum(1 for r in report if r["ok"])
    print(f"{len(items)} auto items; {ok}/{len(report)} sources ok; meme {m['date'] if m else 'none'}")


if __name__ == "__main__":
    main()
