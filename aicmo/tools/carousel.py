"""Render LinkedIn carousel slides to a 1080x1350 portrait PDF (one slide per page)."""

from __future__ import annotations

import html
import re

_CSS = """
  :root { --bg:#0f1115; --fg:#f5f3ee; --muted:#a3a3a3; --accent:#ffb703; --cover-bg:#ffb703; --cover-fg:#0f1115; }
  @page { size: 1080px 1350px; margin: 0; }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { background: var(--bg); }
  body { font-family: Inter, "Segoe UI", Arial, Helvetica, sans-serif;
         -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  .slide { width:1080px; height:1350px; padding:110px 96px; display:flex; flex-direction:column;
           justify-content:center; background:var(--bg); color:var(--fg); position:relative;
           overflow:hidden; break-inside:avoid; }
  .slide + .slide { break-before: page; page-break-before: always; }
  .slide.cover, .slide.cta { background:var(--cover-bg); color:var(--cover-fg); }
  .kicker { font-size:30px; font-weight:600; letter-spacing:.08em; text-transform:uppercase;
            color:var(--muted); padding-bottom:36px; }
  .cover .kicker, .cta .kicker { color:var(--cover-fg); opacity:.7; }
  .title { font-size:80px; line-height:1.05; font-weight:800; letter-spacing:-0.02em; }
  .cover .title { font-size:96px; }
  .body { font-size:44px; line-height:1.35; font-weight:400; padding-top:44px; white-space:pre-line; }
  .hl { color:var(--accent); font-weight:800; }
  .cover .hl, .cta .hl { color:var(--cover-fg); text-decoration:underline; text-decoration-thickness:8px;
                         text-underline-offset:10px; }
  .footer { position:absolute; left:96px; right:96px; bottom:64px; display:flex;
            justify-content:space-between; font-size:28px; color:var(--muted); }
  .cover .footer, .cta .footer { color:var(--cover-fg); opacity:.75; }
"""


def _fmt(text: str) -> str:
    """Escape, then turn **phrase** into a highlighted span."""
    return re.sub(r"\*\*(.+?)\*\*", r'<span class="hl">\1</span>', html.escape(text or ""))


def render_carousel_html(slides: list[dict], brand_name: str, handle: str = "") -> str:
    total = len(slides)
    sections = []
    for i, slide in enumerate(slides):
        kind = slide.get("kind") if slide.get("kind") in ("cover", "body", "cta") else "body"
        kicker = f'<div class="kicker">{_fmt(slide.get("kicker", ""))}</div>' if slide.get("kicker") else ""
        body = f'<div class="body">{_fmt(slide.get("body", ""))}</div>' if slide.get("body") else ""
        counter = f"{i + 1}/{total} · swipe →" if i < total - 1 else f"{i + 1}/{total}"
        footer_left = html.escape(" · ".join(x for x in (brand_name, handle) if x))
        sections.append(
            f'<section class="slide {kind}">{kicker}<div class="title">{_fmt(slide.get("title", ""))}</div>{body}'
            f'<div class="footer"><span>{footer_left}</span><span>{counter}</span></div></section>'
        )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>LinkedIn Carousel</title>'
        f"<style>{_CSS}</style></head><body>{''.join(sections)}</body></html>"
    )


async def render_carousel_pdf(slides: list[dict], brand_name: str, handle: str = "") -> bytes:
    """Render with headless Chromium (Playwright is already used by the crawler)."""
    from playwright.async_api import async_playwright

    page_html = render_carousel_html(slides, brand_name, handle)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        try:
            page = await browser.new_page(viewport={"width": 1080, "height": 1350})
            await page.set_content(page_html, wait_until="load")
            return await page.pdf(width="1080px", height="1350px", print_background=True, prefer_css_page_size=True)
        finally:
            await browser.close()
