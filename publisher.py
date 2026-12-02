"""Feishu Card 2.0 rendering and delivery."""

import base64
import hashlib
import hmac
import os
import re
import time
from datetime import datetime

import requests


def gen_sign(secret: str, timestamp: str) -> str:
    digest = hmac.new(f"{timestamp}\n{secret}".encode(), digestmod=hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


def escape_md(value: str) -> str:
    return re.sub(r"([\\*_\[\]()<>])", r"\\\1", value)


def build_mobile_card(items: list[dict], eastern: datetime, beijing: datetime, health: list[dict]) -> dict:
    healthy = sum(row["ok"] for row in health)
    elements = [{
        "tag": "markdown",
        "content": f"**{eastern:%Y-%m-%d %H:%M} 美东 · {beijing:%m-%d %H:%M} 北京**\n"
                   f"本期 {len(items)} 条 · 来源覆盖 {healthy}/{len(health)}",
    }]
    for index, item in enumerate(items, 1):
        label = {"official": "发布方原文", "expert": "作者原文"}.get(item["tier"], "社区发现")
        published = datetime.fromisoformat(item["published_at"]).astimezone(eastern.tzinfo)
        title = item.get("title_zh") or item["title"]
        summary = item.get("summary_zh") or item.get("summary") or "来源未提供摘要，请查看原文。"
        elements.append({"tag": "hr"})
        elements.append({
            "tag": "markdown",
            "content": (
                f"**{index:02d} · {escape_md(item['category'])} · {label}**\n"
                f"**{escape_md(title)}**\n"
                f"{escape_md(summary[:240])}\n"
                + (f"**为什么看：** {escape_md(item['why_zh'])}\n" if item.get("why_zh") else "")
                + (f"**方法线索：** {escape_md(item['method_zh'])}\n" if item.get("method_zh") else "")
                + f"{escape_md(item['source'])} · {published:%m-%d %H:%M} ET · "
                f"[查看原文]({item['url'].replace(')', '%29')})"
            ),
        })
    if not items:
        elements.append({"tag": "markdown", "content": "本期没有符合条件的新事件。来源状态见运行报告。"})
    failures = [f"{row['source']}（采集失败）"
                for row in health if not row["ok"]]
    failures += [f"{row['source']}（部分文章失败 {row['partial_failed']}）"
                 for row in health if row.get("partial_failed")]
    if failures:
        elements.append({"tag": "hr"})
        elements.append({"tag": "markdown", "content": f"**未覆盖来源：** {escape_md('、'.join(failures))}"})
    return {
        "schema": "2.0",
        "config": {"update_multi": False},
        "header": {"template": "blue", "title": {"tag": "plain_text", "content": "全球 AI 科技雷达｜每日精选"}},
        "body": {"direction": "vertical", "elements": elements},
    }


def send_to_feishu(card: dict) -> None:
    timestamp = str(int(time.time()))
    try:
        response = requests.post(
            os.environ["FEISHU_WEBHOOK_URL"],
            json={
                "timestamp": timestamp,
                "sign": gen_sign(os.environ["FEISHU_SECRET"], timestamp),
                "msg_type": "interactive",
                "card": card,
            },
            timeout=15,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"Feishu request failed ({type(exc).__name__})") from None
    if response.status_code != 200:
        raise RuntimeError(f"Feishu HTTP {response.status_code}")
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("Feishu returned a non-JSON response") from exc
    if result.get("code") != 0:
        raise RuntimeError(f"Feishu rejected the card (code {result.get('code')})")
