import json
from pathlib import Path

import httpx
from fastapi import HTTPException

from app.core.config import settings
from app.event.source_page import SourcePage

URL = "https://apis.data.go.kr/1471000/MdcinRtrvlSleStpgeInfoService05/getMdcinRtrvlSleStpgeItem05"


def unpack(data):
    data = data.get("response", data)
    if str(data["header"]["resultCode"]) not in ("00", "0", "0000"):
        raise ValueError("MFDS service error")
    body = data["body"]
    rows = body.get("items") or []
    if isinstance(rows, dict):
        rows = rows.get("item", rows)
        if isinstance(rows, dict):
            rows = [rows]
    total = int(body.get("totalCount", len(rows)))
    if not isinstance(rows, list) or total < len(rows) or (total and not rows):
        raise ValueError("Invalid MFDS data")
    # The live JSON endpoint wraps each row as {"item": {...}}.
    rows = [row.get("item", row) if isinstance(row, dict) else row for row in rows]
    if any(not isinstance(row, dict) or not row.get("PRDUCT") for row in rows):
        raise ValueError("Invalid MFDS item")
    return rows, total


async def fetch_mfds_pages():
    key = (settings.MFDS_API_KEY or "").strip()
    if key:
        try:
            async with httpx.AsyncClient(timeout=settings.MFDS_API_TIMEOUT_SECONDS) as client:
                pages, count = [], 0
                for page in range(1, 101):
                    params = {
                        "serviceKey": key, "type": "json", "numOfRows": 100, "pageNo": page,
                    }
                    response = await client.get(URL, params=params)
                    response.raise_for_status()
                    rows, total = unpack(response.json())
                    pages.append(SourcePage.from_response(URL, params, response, rows))
                    count += len(rows)
                    if count >= total:
                        return pages, None
                raise HTTPException(502, "MFDS pagination limit exceeded")
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            pass  # Never expose request URLs containing the service key.
    if not settings.MFDS_MOCK_FALLBACK:
        raise HTTPException(502, "MFDS unavailable")
    sample = Path(__file__).with_name("mfds_recall_samples.json")
    body = sample.read_bytes()
    page = SourcePage("mock://mfds/" + sample.name, body, unpack(json.loads(body))[0], is_mock=True)
    return [page], (
        "식약처 조회 실패" if key else "식약처 API 키 미설정"
    )


async def collect_mfds():
    """Compatibility API for callers that only need the normalized collection envelope."""
    pages, warning = await fetch_mfds_pages()
    return [row for page in pages for row in page.rows], pages[0].is_mock, warning
