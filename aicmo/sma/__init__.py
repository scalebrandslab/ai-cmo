"""Social Media Audit module.

- ``metrics``  pure calculations on normalised posts (no I/O)
- ``scoring``  weighted 0-100 audit score with provisional handling (no I/O)
- ``fetchers`` official-API data collection for LinkedIn, X and Reddit
- ``linkedin`` LinkedIn OAuth connection (Community Management API)
- ``report``   Markdown / HTML export
- ``service``  orchestration: cache, fetch, analyse, AI recommendations, persist

Every number carries a provenance tag so the UI can show where it came from:
"api" (official API), "public" (publicly observable), "manual" (entered by the user),
"ai" (AI-generated analysis) or "unavailable".
"""

PLATFORMS: tuple[str, ...] = ("linkedin", "x", "reddit")
SOURCES: tuple[str, ...] = ("api", "public", "manual", "ai", "unavailable")
MAX_COMPETITORS = 5
RANGE_DAYS_ALLOWED: tuple[int, ...] = (7, 30, 90)
