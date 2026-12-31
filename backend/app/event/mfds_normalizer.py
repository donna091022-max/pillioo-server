import hashlib
import re
from datetime import datetime
from app.schemas.event import EventNormalized


def normalize_mfds(row, mock=False):
    def field(key):
        return str(row.get(key) or "").strip()

    name, maker = field("PRDUCT"), field("ENTRPS")
    date = field("RTRVL_CMMND_DT") or field("RECALL_COMMAND_DATE")
    ordered = datetime.strptime(re.sub(r"\D", "", date)[:8], "%Y%m%d").date() if date else None
    reason = field("RTRVL_RESN")
    code, insurance = field("STD_CD"), field("INSURANCE_CODE")
    product = field("ITEM_SEQ") or f"{maker}|{name}"
    notice = "|".join((product, str(ordered), reason))
    prefix = "MOCK-" if mock else "MFDS-"
    number = prefix + hashlib.sha256(notice.encode()).hexdigest()[:24]
    lots = [v.strip() for v in re.split(r"[,;，\n]", field("MNFCTUR_NO")) if v.strip()]
    for lot in dict.fromkeys(lots or [None]):
        yield EventNormalized(
            source="mfds", is_mock=mock, event_type="recall",
            event_id=f"{number}:{code or insurance}:{lot or ''}", recall_number=number,
            drug_name=name, product_description=name, manufacturer=maker or None,
            standard_code=code or None, insurance_code=insurance or None, lot=lot,
            status="회수·판매중지", recall_initiation_date=ordered, reason_for_recall=reason or None,
        )
