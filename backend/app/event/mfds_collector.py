import json
from pathlib import Path

import httpx
from fastapi import HTTPException

from app.core.config import settings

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
    if not isinstance(rows, list) or (total and not rows):
        raise ValueError("Invalid MFDS data")
    return rows, total


async def collect_mfds():
    key = settings.MFDS_API_KEY
    if key:
        try:
            async with httpx.AsyncClient(timeout=settings.MFDS_API_TIMEOUT_SECONDS) as client:
                records = []
                for page in range(1, 101):
                    response = await client.get(URL, params={
                        "serviceKey": key, "type": "json", "numOfRows": 100, "pageNo": page,
                    })
                    response.raise_for_status()
                    rows, total = unpack(response.json())
                    records.extend(rows)
                    if len(records) >= total:
                        return records, False, None
                raise HTTPException(502, "MFDS pagination limit exceeded")
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            pass  # Never expose request URLs containing the service key.
    if not settings.MFDS_MOCK_FALLBACK:
        raise HTTPException(502, "MFDS unavailable")
    sample = Path(__file__).with_name("mfds_recall_samples.json")
    return unpack(json.loads(sample.read_text(encoding="utf-8")))[0], True, (
        "식약처 조회 실패" if key else "식약처 API 키 미설정"
    )
