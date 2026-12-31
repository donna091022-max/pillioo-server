import csv
from pathlib import Path


def match_mfds(event):
    filename = "mfds_demo.csv" if event.is_mock else "inventory.csv"
    rows = []
    with (Path(__file__).parent / "mock_data" / filename).open(encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            if not event.lot or row.get("lot") != event.lot:
                continue
            shared = [key for key in ("standard_code", "insurance_code")
                      if getattr(event, key) and row.get(key)]
            if shared and all(row[key] == getattr(event, key) for key in shared):
                rows.append({**row, "ndc": None, "quantity": int(row["quantity"]),
                             "days_remaining": int(row["days_remaining"])})
    return dict(matched=bool(rows), match_type="domestic_code" if rows else "no_match",
                match_confidence=float(bool(rows)), matched_rows=rows,
                needs_identity_review=not rows,
                identity_review_reason=None if rows else "국내 코드와 제조번호를 직접 확인하세요.")
