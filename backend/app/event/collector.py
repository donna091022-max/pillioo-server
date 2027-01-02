# Event Collector (Full Implementation)
# openFDA API(Recall, Shortage, Label) 비동기 수집 모듈
# MVP 지원: 로컬 테스트 함수와 실제 API 연동 로직 통합

import os
import json
import httpx
from pathlib import Path
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
from app.event.source_page import SourcePage

# .env 파일 로드 (API 키 환경 변수 적용)
load_dotenv()

# openFDA API 엔드포인트
OPENFDA_RECALL_URL = "https://api.fda.gov/drug/enforcement.json"
OPENFDA_SHORTAGE_URL = "https://api.fda.gov/drug/shortages.json"
OPENFDA_LABEL_URL = "https://api.fda.gov/drug/label.json"

# API 키 설정 (없어도 기본 제한 내에서 호출 가능)
OPENFDA_API_KEY = os.getenv("OPENFDA_API_KEY")

# 샘플 데이터 경로 설정 (__file__ 기준)
SAMPLE_DATA_PATH = Path(__file__).parent.parent.parent.parent / "data" / "event" / "recall_samples.json"


# API 키가 있으면 파라미터에 추가해 호출 제한(Rate Limit)을 해제한다.
def _get_auth_params(base_params: dict) -> dict:
    params = base_params.copy()
    if OPENFDA_API_KEY:
        params["api_key"] = OPENFDA_API_KEY
    return params


async def _fetch(endpoint, params, pages):
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(endpoint, params=_get_auth_params(params))
            if response.status_code == 404:
                rows = []
            else:
                response.raise_for_status()
                rows = response.json()["results"]
                if not isinstance(rows, list):
                    raise ValueError("Invalid openFDA results")
            if pages is not None:
                pages.append(SourcePage.from_response(endpoint, params, response, rows))
            return rows
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            # HTTP exception text can contain the API key.
            return []


async def fetch_recall_events(limit: int = 10, days: int = 90, *, pages=None) -> list[dict]:
    today = datetime.now(timezone.utc)
    start = today - timedelta(days=days)
    query = f"report_date:[{start:%Y%m%d} TO {today:%Y%m%d}]"
    return await _fetch(OPENFDA_RECALL_URL, {"search": query, "limit": limit}, pages)


async def fetch_shortage_events(limit: int = 10, *, pages=None) -> list[dict]:
    return await _fetch(OPENFDA_SHORTAGE_URL, {"limit": limit}, pages)


async def fetch_label_events(limit: int = 10, *, pages=None) -> list[dict]:
    return await _fetch(OPENFDA_LABEL_URL, {"limit": limit}, pages)


# 로컬 샘플 JSON 파일에서 이벤트 목록을 로드한다. (MVP 테스트용)
def load_sample_events() -> list[dict]:
    if not SAMPLE_DATA_PATH.exists():
        raise FileNotFoundError(
            f"Sample data not found at {SAMPLE_DATA_PATH}. "
            "Please add recall_samples.json under data/event/."
        )

    with open(SAMPLE_DATA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


# 외부 데이터 자동 수집 메인 파이프라인 (주기적 실행용)
async def periodic_collect(*, pages=None):
    print("[Collector] 수동 openFDA 데이터 수집 시작...")
    
    recalls = await fetch_recall_events(pages=pages)
    shortages = await fetch_shortage_events(pages=pages)
    labels = await fetch_label_events(pages=pages)
    
    print(f"[Collector] 수집 완료: Recall {len(recalls)}건, Shortage {len(shortages)}건, Label {len(labels)}건")
    
    return {
        "recalls": recalls,
        "shortages": shortages,
        "labels": labels
    }

# --- 테스트 코드 ---
if __name__ == "__main__":
    import asyncio

    async def test_main():
        # 수집기 파이프라인 호출
        result = await periodic_collect()
        
        # 결과 출력 확인
        print("\n=== [테스트] 수집 데이터 확인 ===")
        print(f"Recall 첫 번째 샘플 데이터: {result['recalls'][:1]}")
        print(f"Shortage 첫 번째 샘플 데이터: {result['shortages'][:1]}")
        print(f"Label 첫 번째 샘플 데이터: {result['labels'][:1]}")

    # 비동기 함수 실행
    asyncio.run(test_main())