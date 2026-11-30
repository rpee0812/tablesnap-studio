import os
import re
import json
import html
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

TW_TZ = timezone(timedelta(hours=8))
HEADERS = {"User-Agent": "HoshiDeskRadarBot/1.0 (+https://rpee0812.github.io/tablesnap-studio/radar.html)"}

RSS_FEEDS = [
    ("Google News AI", "https://news.google.com/rss/search?q=OpenAI+OR+NVIDIA+OR+Anthropic+OR+%22AI+chip%22+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Chips", "https://news.google.com/rss/search?q=TSMC+OR+Broadcom+OR+AMD+OR+%22Apple+AI%22+lawsuit+OR+chip+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/technology-lab"),
]

ENTITIES = {
    "openai": 4, "nvidia": 4, "apple": 3, "google": 3, "anthropic": 4,
    "jensen huang": 4, "sam altman": 4, "tim cook": 3, "jony ive": 4,
    "tsmc": 4, "broadcom": 3, "amd": 3, "microsoft": 3, "meta": 3,
    "amazon": 2, "xai": 3, "deepseek": 4, "claude": 3, "gemini": 3,
    "chatgpt": 3, "gpt-": 3, "silicon valley": 2, "semiconductor": 3,
}

TRIGGERS = {
    "lawsuit": 5, "sues": 5, "countersues": 6, "sued": 5, "antitrust": 5,
    "monopoly": 5, "trade secret": 6, "ipo": 5, "billion": 3, "trillion": 4,
    "custom chip": 5, "asic": 4, "chip": 3, "secret": 4, "leaked": 5,
    "probe": 4, "investigation": 4, "ban": 4, "export": 3, "tariff": 3,
    "fired": 4, "resigns": 4, "ousted": 5, "breakthrough": 3, "war": 3,
    "backlash": 3, "agent": 2, "data center": 3, "deal": 2, "acquires": 3,
}


def fetch_url(url, timeout=15):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def clean_text(s):
    s = html.unescape(s or "")
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def score_headline(title):
    low = title.lower()
    score = 0
    hits = []
    for k, v in ENTITIES.items():
        if k in low:
            score += v
            hits.append(k.upper())
    for k, v in TRIGGERS.items():
        if k in low:
            score += v
            hits.append(k)
    return score, hits[:4]


def parse_rss(source_name, url):
    items = []
    try:
        raw = fetch_url(url)
        root = ET.fromstring(raw)
        # RSS 2.0
        for it in root.findall(".//item")[:20]:
            title = clean_text(it.findtext("title"))
            link = clean_text(it.findtext("link"))
            pub = clean_text(it.findtext("pubDate"))
            if title and link:
                items.append({"source": source_name, "title": title, "url": link, "pub": pub})
        # Atom
        ns = {"a": "http://www.w3.org/2005/Atom"}
        for ent in root.findall(".//a:entry", ns)[:20]:
            title = clean_text(ent.findtext("a:title", default="", namespaces=ns))
            link_el = ent.find("a:link", ns)
            link = link_el.attrib.get("href", "") if link_el is not None else ""
            pub = clean_text(ent.findtext("a:updated", default="", namespaces=ns))
            if title and link:
                items.append({"source": source_name, "title": title, "url": link, "pub": pub})
    except Exception as e:
        print(f"Feed warn [{source_name}]: {e}")
    return items


def parse_hn():
    items = []
    try:
        ids = json.loads(fetch_url("https://hacker-news.firebaseio.com/v0/topstories.json", timeout=12))[:35]
        for sid in ids:
            try:
                d = json.loads(fetch_url(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json", timeout=8))
                title = clean_text(d.get("title", ""))
                url = d.get("url") or f"https://news.ycombinator.com/item?id={sid}"
                pts = d.get("score", 0)
                sc, _ = score_headline(title)
                if sc >= 4 and pts >= 80:
                    items.append({"source": f"HN ({pts} pts)", "title": title, "url": url, "pub": ""})
            except Exception:
                continue
    except Exception as e:
        print(f"HN warn: {e}")
    return items


def dedupe_and_rank(all_items):
    seen = set()
    ranked = []
    for it in all_items:
        # Normalize first 48 alphanumeric chars to deduplicate near-identical headlines
        norm = re.sub(r"[^a-z0-9]", "", it["title"].lower())[:44]
        if not norm or norm in seen:
            continue
        seen.add(norm)
        sc, hits = score_headline(it["title"])
        if sc >= 5:
            tier = "S-TIER" if sc >= 11 else ("A-TIER" if sc >= 8 else "B-TIER")
            ranked.append({**it, "score": sc, "tier": tier, "hits": hits})
    ranked.sort(key=lambda x: x["score"], reverse=True)
    return ranked[:15]


def write_outputs(top_items, out_root):
    now_tw = datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M UTC+8")
    os.makedirs(os.path.join(out_root, "radar"), exist_ok=True)

    # 1. Ultra-compact Markdown for AI Agent (0-waste token reading!)
    md_lines = [
        f"# HoshiDesk Daily AI & Tech Breaking Radar",
        f"> Updated: **{now_tw}** | Sources: 6 Global Tech Feeds | Top {len(top_items)} Ranked",
        "",
        "| Tier | Score | Source | Headline | Signals |",
        "| :--- | :---: | :--- | :--- | :--- |",
    ]
    for it in top_items:
        safe_t = it["title"].replace("|", "-")
        sigs = ", ".join(it["hits"])
        md_lines.append(f"| **{it['tier']}** | {it['score']} | {it['source']} | [{safe_t}]({it['url']}) | `{sigs}` |")

    md_path = os.path.join(out_root, "radar", "latest.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")

    # 2. Clean Dark-Mode Mobile Web Dashboard (radar.html)
    cards = []
    for it in top_items:
        badge_col = "#f43f5e" if it["tier"] == "S-TIER" else ("#f59e0b" if it["tier"] == "A-TIER" else "#22d3ee")
        tags_html = "".join(f'<span class="tag">{html.escape(h)}</span>' for h in it["hits"])
        cards.append(
            f'<a class="card" href="{html.escape(it["url"])}" target="_blank" rel="noopener">'
            f'<div class="meta"><span class="badge" style="background:{badge_col}">{it["tier"]} ({it["score"]})</span>'
            f'<span class="src">{html.escape(it["source"])}</span></div>'
            f'<div class="title">{html.escape(it["title"])}</div>'
            f'<div class="tags">{tags_html}</div></a>'
        )

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>HoshiDesk AI &amp; Tech Breaking Radar</title>
<style>
  body{{margin:0;background:#0a0e16;color:#f4f8ff;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;padding:24px 16px;}}
  .wrap{{max-width:860px;margin:0 auto;}}
  header{{border-bottom:1px solid #243047;padding-bottom:16px;margin-bottom:20px;}}
  h1{{margin:0 0 6px;font-size:26px;color:#22d3ee;letter-spacing:.5px;}}
  .sub{{color:#94a3b8;font-size:14px;}}
  .card{{display:block;text-decoration:none;color:inherit;background:#121926;border:1px solid #243047;border-radius:12px;padding:16px;margin-bottom:12px;transition:border-color .15s;}}
  .card:hover{{border-color:#22d3ee;}}
  .meta{{display:flex;align-items:center;gap:10px;margin-bottom:8px;font-size:12px;}}
  .badge{{color:#090d16;font-weight:700;padding:3px 8px;border-radius:6px;}}
  .src{{color:#94a3b8;font-family:monospace;}}
  .title{{font-size:17px;font-weight:600;line-height:1.4;margin-bottom:8px;}}
  .tags{{display:flex;flex-wrap:wrap;gap:6px;}}
  .tag{{background:#1e293b;color:#cbd5e1;font-size:11px;padding:2px 8px;border-radius:4px;font-family:monospace;}}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>HOSHIDESK // DAILY AI &amp; TECH RADAR</h1>
    <div class="sub">Auto-updated twice daily via free GitHub Actions • Last run: {now_tw}</div>
  </header>
  {"".join(cards)}
</div>
</body>
</html>"""

    html_path = os.path.join(out_root, "radar.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_doc)

    print(f"Wrote {md_path} ({os.path.getsize(md_path)} bytes) & {html_path} ({os.path.getsize(html_path)} bytes)")


def main():
    out_root = os.environ.get("RADAR_OUT_ROOT", ".")
    all_items = []
    for name, url in RSS_FEEDS:
        all_items.extend(parse_rss(name, url))
    all_items.extend(parse_hn())
    top = dedupe_and_rank(all_items)
    write_outputs(top, out_root)
    print(f"Total fetched={len(all_items)}, ranked top={len(top)}")


if __name__ == "__main__":
    main()
