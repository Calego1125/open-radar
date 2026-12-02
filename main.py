"""Collect public AI sources and send one daily evidence-linked digest."""

import argparse
import calendar
import hashlib
import html
import json
import os
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo
from xml.etree import ElementTree

import feedparser
import requests

from publisher import build_mobile_card, send_to_feishu


ROOT = Path(__file__).parent
STATE = ROOT / "data" / "state.json"
OUTPUT = ROOT / "output"
EASTERN = ZoneInfo("America/New_York")
BEIJING = ZoneInfo("Asia/Shanghai")
KEYWORDS = (
    "ai", "llm", "model", "agent", "claude", "codex", "chatgpt", "gpt",
    "gemini", "grok", "deepseek", "kimi", "glm", "sora", "llama", "qwen",
    "openai", "anthropic", "deepmind", "copilot", "cursor", "nvidia",
    "machine learning", "inference", "reasoning", "neural", "transformer",
    "multimodal", "diffusion", "gpu", "chip", "robot", "open source",
    "open-source", "prompt", "benchmark", "experiment", "tutorial",
    "workflow", "implementation", "deploy", "人工智能", "大模型", "推理",
    "智能", "算力", "芯片", "机器人", "开源", "提示词", "实验", "复现", "部署",
)


def clean_url(url: str) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or not parts.netloc or parts.username:
        raise ValueError("item has no valid HTTPS link")
    query = urlencode([
        (key, value) for key, value in parse_qsl(parts.query)
        if not key.lower().startswith("utm_") and key.lower() not in {"ref", "source"}
    ])
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip("/"), query, ""))


def clean_text(value: str, limit: int = 800) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", value or ""))).strip()[:limit]


def event_key(item: dict) -> str:
    title = re.sub(r"\W+", "", item["title"].casefold())
    return f"title:{title}" if len(title) >= 10 else item["id"]


class ArticleMeta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self.description = ""
        self.published = ""
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self.in_title = True
        elif tag == "meta":
            if attrs.get("name") == "description":
                self.description = attrs.get("content", "")
            elif attrs.get("property") == "article:published_time":
                self.published = attrs.get("content", "")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


def fetch_anthropic_articles(source: dict, now: datetime) -> tuple[list[dict], int]:
    response = requests.get(source["url"], timeout=8)
    response.raise_for_status()
    root = ElementTree.fromstring(response.content)
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    pages = []
    for row in root.findall("s:url", ns):
        url = row.findtext("s:loc", namespaces=ns)
        modified = row.findtext("s:lastmod", namespaces=ns)
        if not url or not modified or not url.startswith("https://www.anthropic.com/") or not (
            "/news/" in url or "/research/" in url
        ):
            continue
        changed = datetime.fromisoformat(modified.replace("Z", "+00:00"))
        if now - timedelta(hours=72) <= changed <= now + timedelta(hours=1):
            pages.append((changed, url))
    items, failed = [], 0
    # shortcut: inspect only the 8 most recently modified articles; expand if the sitemap changes faster.
    for _, url in sorted(pages, reverse=True)[:8]:
        try:
            page = requests.get(url, timeout=8)
            page.raise_for_status()
        except requests.RequestException:
            failed += 1
            continue
        meta = ArticleMeta()
        meta.feed(page.text)
        if not meta.published or not meta.title:
            continue
        published = datetime.fromisoformat(meta.published.replace("Z", "+00:00"))
        if not now - timedelta(hours=72) <= published <= now + timedelta(hours=1):
            continue
        url = clean_url(url)
        items.append({
            "id": hashlib.sha256(url.encode()).hexdigest()[:20],
            "title": clean_text(meta.title.removesuffix(" \\ Anthropic"), 180),
            "summary": clean_text(meta.description), "url": url,
            "source": source["name"], "tier": source["tier"],
            "category": source["category"], "published_at": published.isoformat(),
        })
    if failed and not items:
        raise requests.RequestException("Anthropic article pages failed")
    return items, failed


def fetch_raw_news(sources: list[dict], now: datetime) -> tuple[list[dict], list[dict]]:
    items, health = [], []
    for source in sources:
        try:
            if source.get("type") == "anthropic_sitemap":
                found, partial = fetch_anthropic_articles(source, now)
                items.extend(found)
                health.append({"source": source["name"], "ok": True, "recent": len(found),
                               "partial_failed": partial})
                continue
            response = requests.get(
                source["url"], timeout=8,
                headers={"User-Agent": "NewOpenRadar/1.0 (personal news reader)"},
            )
            response.raise_for_status()
            feed = feedparser.parse(response.content)
            if not feed.entries and not feed.feed.get("title"):
                raise ValueError("invalid or empty feed")
            count = 0
            for entry in feed.entries[:30]:
                stamp = entry.get("published_parsed") or entry.get("updated_parsed")
                if not stamp:
                    continue
                published = datetime.fromtimestamp(calendar.timegm(stamp), timezone.utc)
                if not now - timedelta(hours=72) <= published <= now + timedelta(hours=1):
                    continue
                try:
                    url = clean_url(entry.get("link", ""))
                except ValueError:
                    continue
                title = clean_text(entry.get("title", ""), 180)
                if not title:
                    continue
                items.append({
                    "id": hashlib.sha256(url.encode()).hexdigest()[:20],
                    "title": title, "summary": clean_text(entry.get("summary", "")),
                    "url": url, "source": source["name"], "tier": source["tier"],
                    "category": source["category"], "published_at": published.isoformat(),
                })
                count += 1
            health.append({"source": source["name"], "ok": True, "recent": count})
        except (requests.RequestException, ElementTree.ParseError, ValueError, KeyError, TypeError) as exc:
            health.append({"source": source["name"], "ok": False, "error": type(exc).__name__})
    if not any(row["ok"] for row in health):
        raise RuntimeError("all sources failed; no briefing was sent")
    return items, health


def select_items(items: list[dict], processed_ids: dict, now: datetime,
                 limit: int = 5, per_category: int = 2) -> list[dict]:
    candidates = {}
    for item in items:
        key = event_key(item)
        published = datetime.fromisoformat(item["published_at"])
        if not now - timedelta(hours=72) <= published <= now + timedelta(hours=1):
            continue
        if item["id"] in processed_ids or (
            key in processed_ids and datetime.fromisoformat(processed_ids[key]) >= now - timedelta(hours=72)
        ):
            continue
        text = f'{item["title"]} {item["summary"]}'.casefold()
        hits = sum(
            bool(re.search(rf"\b{re.escape(word)}\b", text))
            if word.isascii() and len(word) <= 3 else word in text
            for word in KEYWORDS
        )
        if not hits:
            continue
        age = (now - published).total_seconds() / 3600
        method_hit = any(word in text for word in ("prompt", "benchmark", "experiment", "tutorial",
                                                   "workflow", "implementation", "提示词", "实验", "复现", "教程"))
        item["score"] = {"official": 5, "expert": 4}.get(item["tier"], 2) + min(hits, 4) + (
            3 if method_hit else 0
        ) + max(0, 3 - age / 24)
        if key not in candidates or item["score"] > candidates[key]["score"]:
            candidates[key] = item
    ranked = sorted(candidates.values(), key=lambda x: (x["score"], x["published_at"]), reverse=True)
    selected, categories = [], {}
    for item in ranked:
        if categories.get(item["category"], 0) >= per_category:
            continue
        selected.append(item)
        categories[item["category"]] = categories.get(item["category"], 0) + 1
        if len(selected) == limit:
            break
    return selected


def load_state() -> dict:
    if not STATE.exists():
        return {"processed_ids": {}, "pending": []}
    state = json.loads(STATE.read_text(encoding="utf-8"))
    state.setdefault("processed_ids", state.get("sent_ids", {}))
    state.setdefault("pending", [])
    if not isinstance(state["processed_ids"], dict) or not isinstance(state["pending"], list):
        raise ValueError("invalid data/state.json")
    for value in state["processed_ids"].values():
        datetime.fromisoformat(value)
    if state.get("collect_started_at"):
        datetime.fromisoformat(state["collect_started_at"])
    return state


def save_state(state: dict) -> None:
    STATE.parent.mkdir(exist_ok=True)
    temporary = STATE.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(STATE)


def write_preview(card: dict, items: list[dict], health: list[dict], slot: str) -> None:
    OUTPUT.mkdir(exist_ok=True)
    (OUTPUT / "card.json").write_text(
        json.dumps({"msg_type": "interactive", "card": card}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    lines = [f"# 全球 AI 科技雷达｜{slot}", "", f"来源健康：{sum(x['ok'] for x in health)}/{len(health)}", ""]
    lines += [f"- {row['source']}: {'OK' if row['ok'] else row['error']}"
              + (f" (partial failures: {row['partial_failed']})" if row.get("partial_failed") else "")
              for row in health]
    lines += ["", f"入选：{len(items)}", ""]
    for item in items:
        lines += [
            f"## {item.get('title_zh') or item.get('title')}", "",
            item.get("summary_zh") or item.get("summary") or "来源未提供摘要", "",
            f"值得看：{item['why_zh']}" if item.get("why_zh") else "",
            f"方法线索：{item['method_zh']}" if item.get("method_zh") else "",
            f"来源：{item['source']} · {item['published_at']} · {item['url']}", "",
        ]
    (OUTPUT / "report.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Global AI technology radar")
    parser.add_argument("--sample", action="store_true", help="render a fictional offline sample")
    parser.add_argument("--check-sources", action="store_true", help="check live sources without saving")
    parser.add_argument("--collect", action="store_true", help="collect into the daily candidate pool")
    parser.add_argument("--digest", action="store_true", help="send today's digest once")
    parser.add_argument("--dry-run", action="store_true", help="preview the pending digest without sending")
    args = parser.parse_args()
    if sum((args.sample, args.check_sources, args.collect, args.digest, args.dry_run)) != 1:
        parser.error("choose exactly one mode")
    now = datetime.now(timezone.utc)
    eastern = now.astimezone(EASTERN)
    slot = f"{now.astimezone(BEIJING):%Y-%m-%d}"
    if args.sample:
        sample = json.loads((ROOT / "fixtures" / "sample.json").read_text(encoding="utf-8"))
        items, health = sample["items"], sample["health"]
    else:
        state = load_state()
        if args.collect or args.check_sources:
            sources = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
            try:
                raw, health = fetch_raw_news(sources, now)
            except RuntimeError:
                if args.collect:
                    state["health"] = [{"source": "本次全部来源", "ok": False, "error": "all_failed"}]
                    save_state(state)
                raise
            if args.check_sources:
                for row in health:
                    print(f"{row['source']}: {'OK' if row['ok'] else row['error']} ({row.get('recent', 0)} recent)")
                print(f"Live sources: {sum(row['ok'] for row in health)}/{len(health)}; recent items: {len(raw)}")
                return
            state.setdefault("collect_started_at", (now - timedelta(hours=24)).isoformat())
            started = datetime.fromisoformat(state["collect_started_at"])
            raw = [item for item in raw if datetime.fromisoformat(item["published_at"]) >= started]
            state["pending"] = select_items(state["pending"] + raw, state["processed_ids"], now,
                                            limit=60, per_category=15)
            state["health"] = health
            save_state(state)
            print(f"Collected {len(raw)} items; pending {len(state['pending'])}; sources {sum(x['ok'] for x in health)}/{len(health)}")
            return
        if args.digest and state.get("last_digest_day") == slot:
            print(f"Digest already completed for {slot}; skipping.")
            return
        items = select_items(state["pending"], state["processed_ids"], now)
        health = state.get("health", [])
    card = build_mobile_card(items, eastern, now.astimezone(BEIJING), health)
    write_preview(card, items, health, slot)
    print(f"Preview: {OUTPUT / 'report.md'}; sources {sum(x['ok'] for x in health)}/{len(health)}; selected {len(items)}")
    if args.sample or args.dry_run:
        return
    if not items:
        print("No qualified items; no Feishu message sent.")
        return
    for name in ("FEISHU_WEBHOOK_URL", "FEISHU_SECRET"):
        if not os.getenv(name):
            raise RuntimeError(f"{name} is missing")
    send_to_feishu(card)
    for item in state["pending"]:
        state["processed_ids"][item["id"]] = now.isoformat()
        state["processed_ids"][event_key(item)] = now.isoformat()
    cutoff = now - timedelta(days=90)
    state["processed_ids"] = {
        key: value for key, value in state["processed_ids"].items()
        if datetime.fromisoformat(value) >= cutoff
    }
    state["pending"] = []
    state["last_digest_day"] = slot
    save_state(state)
    print(f"Digest completed for {slot}; sent {len(items)} items.")


if __name__ == "__main__":
    main()
