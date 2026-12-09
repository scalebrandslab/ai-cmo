"""Export an audit as Markdown, printable HTML or PDF (PDF via the Playwright/Chromium already in the image)."""

from __future__ import annotations

import html
import re

from aicmo.sma.scoring import LABELS, WEIGHTS

PLATFORM_NAMES = {"linkedin": "LinkedIn", "x": "X", "reddit": "Reddit"}


def _fmt(value, suffix: str = "") -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        value = round(value, 2)
    return f"{value:,}{suffix}" if isinstance(value, (int, float)) else f"{value}{suffix}"


def _score(cat: dict) -> str:
    if cat.get("score") is None:
        return "not scored (insufficient data)"
    return f"{cat['score']}/100" + (" (provisional)" if cat.get("provisional") else "")


def to_markdown(audit: dict, project: dict) -> str:
    r = audit.get("result") or {}
    scores = r.get("scores") or {}
    overall = scores.get("overall") or {}
    lines = [
        f"# Social Media Audit — {project.get('brand_name')}",
        f"Period: last {r.get('range', {}).get('days')} days ({r.get('range', {}).get('start', '')[:10]} to "
        f"{r.get('range', {}).get('end', '')[:10]}) · Generated {audit.get('completed_at') or audit.get('created_at')}",
        "",
        f"## Overall score: {_fmt(overall.get('score'))}/100" + (" (provisional)" if overall.get("provisional") else ""),
        overall.get("explanation", ""),
        "",
        "| Category | Weight | Score | Why |",
        "|---|---|---|---|",
    ]
    for key in WEIGHTS:
        cat = (scores.get("categories") or {}).get(key) or {}
        lines.append(f"| {LABELS[key]} | {round(WEIGHTS[key] * 100)}% | {_score(cat)} | {' '.join(cat.get('reasons') or [])[:300]} |")
    comp = r.get("comparison")
    if comp and comp.get("score_delta") is not None:
        lines += ["", f"Change since previous audit ({str(comp.get('previous_date'))[:10]}): {comp['score_delta']:+d} points."]

    for p, item in (r.get("platforms") or {}).items():
        acc, content, eng, cons = item.get("account") or {}, item.get("content") or {}, item.get("engagement") or {}, item.get("consistency") or {}
        lines += ["", f"## {PLATFORM_NAMES.get(p, p)} — {item.get('handle')} (data: {item.get('source')})"]
        for e in item.get("errors") or []:
            lines.append(f"> ⚠ {e}")
        lines += [
            f"- Followers: {_fmt(acc.get('followers'))} · Total posts: {_fmt(acc.get('total_posts'))} · "
            f"Impressions: {_fmt(acc.get('impressions'))} · Reach: {_fmt(acc.get('reach'))} · Profile visits: {_fmt(acc.get('profile_visits'))}",
            f"- Posts in period: {_fmt(content.get('post_count'))} · Avg engagement/post: {_fmt(content.get('avg_engagement'))} · "
            f"Avg engagement rate: {_fmt(content.get('avg_engagement_rate'), '%')}",
            f"- Likes {_fmt(eng.get('likes'))} · Comments {_fmt(eng.get('comments'))} · Shares {_fmt(eng.get('shares'))} · Trend: {eng.get('trend') or 'n/a'}",
            f"- Posting: {_fmt(cons.get('avg_per_week'))}/week (recommended {_fmt(cons.get('recommended_per_week'))}) · "
            f"Longest gap: {_fmt(cons.get('longest_gap_days'), ' days')}",
            f"- Last synced: {item.get('synced_at') or 'n/a'}",
        ]
        if content.get("top_posts"):
            lines += ["", "**Top posts**", ""]
            lines += [f"1. {(x.get('text') or '')[:120]} — engagement {_fmt(x.get('engagement'))} ({x.get('url')})"
                      for x in content["top_posts"]]
        if content.get("formats"):
            lines += ["", "**Formats:** " + ", ".join(f"{f['format']} ({f['count']} posts, avg {f['avg_engagement']})"
                                                      for f in content["formats"])]

    if r.get("competitors"):
        lines += ["", "## Competitors (public data only)", "", "| Competitor | Platform | Posts/week | Avg engagement | Positioning |",
                  "|---|---|---|---|---|"]
        for c in r["competitors"]:
            s = c.get("summary") or {}
            lines.append(f"| {c.get('label') or c.get('handle')} | {PLATFORM_NAMES.get(c['platform'], c['platform'])} | "
                         f"{_fmt(s.get('avg_per_week'))} | {_fmt(s.get('avg_engagement'))} | {((c.get('ai') or {}).get('positioning') or '')[:150]} |")

    ai = r.get("ai")
    if ai:
        def section(title: str, items: list[str]) -> None:
            if items:
                lines.extend(["", f"## {title}", *[f"- {x}" for x in items]])

        section("Strengths", ai.get("strengths", []))
        section("Weaknesses", ai.get("weaknesses", []))
        section("Content improvements", ai.get("content_suggestions", []))
        section("Engagement improvements", ai.get("engagement_suggestions", []))
        if ai.get("content_pillars"):
            lines += ["", "## Content pillars", *[f"- **{x.get('name')}** — {x.get('why')}" for x in ai["content_pillars"]]]
        if ai.get("posting_schedule"):
            lines += ["", "## Posting schedule", *[
                f"- {PLATFORM_NAMES.get(x.get('platform'), x.get('platform'))}: {x.get('posts_per_week')}/week, "
                f"{', '.join(x.get('best_days') or [])}. {x.get('notes', '')}" for x in ai["posting_schedule"]]]
        if ai.get("recommendations"):
            lines += ["", "## Top 5 recommendations"]
            for i, x in enumerate(ai["recommendations"], 1):
                flag = " *(assumption)*" if x.get("assumption") else ""
                lines.append(f"{i}. **{x.get('title')}**{flag} — {x.get('detail')} _Evidence: {x.get('evidence', 'n/a')}_")
        if ai.get("plan_30_days"):
            lines += ["", "## 30-day plan"]
            for w in ai["plan_30_days"]:
                lines.append(f"- **Week {w.get('week')}: {w.get('focus')}** — " + "; ".join(w.get("actions") or []))
        section("Assumptions", ai.get("assumptions", []))
    elif r.get("ai_error"):
        lines += ["", f"_AI recommendations unavailable: {r['ai_error']}_"]
    lines += ["", "---", "Data sources: api = official API · public = publicly visible · manual = entered by you · "
              "ai = AI-generated analysis · unavailable = not accessible with current permissions."]
    return "\n".join(lines)


def to_html(audit: dict, project: dict) -> str:
    """Simple, print-friendly HTML rendering of the Markdown report."""
    md = to_markdown(audit, project)
    out, in_table, in_list = [], False, False
    for line in md.splitlines():
        esc = html.escape(line)
        esc = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc)
        esc = re.sub(r"(?<![\w/])_(.+?)_(?![\w/])", r"<em>\1</em>", esc)  # not inside URLs or handles
        if line.startswith("|"):
            cells = [c.strip() for c in esc.strip("|").split("|")]
            if set("".join(cells)) <= set("-"):
                continue
            if not in_table:
                out.append("<table>")
                in_table = True
                out.append("<tr>" + "".join(f"<th>{c}</th>" for c in cells) + "</tr>")
            else:
                out.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</table>")
            in_table = False
        is_item = line.startswith(("- ", "1. ")) or (line[:3].rstrip(".").isdigit() and ". " in line[:4])
        if is_item and not in_list:
            out.append("<ul>")
            in_list = True
        elif not is_item and in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("# "):
            out.append(f"<h1>{esc[2:]}</h1>")
        elif line.startswith("## "):
            out.append(f"<h2>{esc[3:]}</h2>")
        elif line.startswith("> "):
            out.append(f"<p class='warn'>{esc[5:]}</p>")
        elif is_item:
            out.append(f"<li>{esc.split(' ', 1)[1] if ' ' in esc else esc}</li>")
        elif line.strip() == "---":
            out.append("<hr>")
        elif line.strip():
            out.append(f"<p>{esc}</p>")
    if in_table:
        out.append("</table>")
    if in_list:
        out.append("</ul>")
    style = """body{font-family:Inter,Segoe UI,Arial,sans-serif;color:#0f172a;max-width:880px;margin:32px auto;padding:0 24px;font-size:13px;line-height:1.5}
h1{font-size:24px;margin-bottom:4px}h2{font-size:17px;margin-top:28px;border-bottom:1px solid #e2e8f0;padding-bottom:4px}
table{border-collapse:collapse;width:100%;margin:8px 0}th,td{border:1px solid #e2e8f0;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#f8fafc}.warn{color:#92400e;background:#fffbeb;padding:6px 10px;border-radius:6px}hr{border:0;border-top:1px solid #e2e8f0;margin:24px 0}"""
    return f"<!doctype html><html><head><meta charset='utf-8'><title>Social Media Audit</title><style>{style}</style></head><body>{''.join(out)}</body></html>"


async def to_pdf(audit: dict, project: dict) -> bytes:
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        try:
            page = await browser.new_page()
            await page.set_content(to_html(audit, project), wait_until="load")
            return await page.pdf(format="A4", print_background=True,
                                  margin={"top": "16mm", "bottom": "16mm", "left": "12mm", "right": "12mm"})
        finally:
            await browser.close()
