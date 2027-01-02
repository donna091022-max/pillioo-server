from datetime import datetime
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer

DISCLAIMER = "본 자료는 공개 API(MFDS, openFDA) 기반 사전 스크리닝 및 변경 이력 추적 참고 자료이며 법적 자문이나 통관/적합성 보증이 아닙니다. 최종 규제 판단 및 책임은 담당 약사/의약품 유통 담당자에게 있습니다."
FONT = "NanumGothic"
pdfmetrics.registerFont(TTFont(FONT, str(Path(__file__).parent / "fonts/NanumGothic-Regular.ttf")))


def return_pdf(data):
    stream = BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=A4, leftMargin=48, rightMargin=48,
                            topMargin=68, bottomMargin=130, title="의약품 회수 반품 요청서")

    def decorate(canvas, _):
        canvas.saveState()
        canvas.setFont(FONT, 10)
        canvas.setFillColor(colors.HexColor("#12685f"))
        canvas.drawString(54, 794, "PILLIOO    /    약국 의약품 회수 관리")
        canvas.drawRightString(540, 794, data["ticket_id"])
        canvas.line(54, 782, 540, 782)
        canvas.line(54, 115, 540, 115)
        ref = data.get("source_snapshot")
        caption = "원문 스냅샷 미기록"
        if ref:
            caption = (f"{ref['source_name']} {'MOCK ' if ref['is_mock'] else ''}· {ref['fetched_at']} "
                       f"· v{ref['snapshot_version']} · SHA-256 {ref['payload_sha256'][:12]}")
        canvas.setFont(FONT, 9)
        canvas.drawString(54, 100, caption)
        footer = line(DISCLAIMER, 8.5)
        _, height = footer.wrap(486, 50)
        footer.drawOn(canvas, 54, 92 - height)
        canvas.drawString(54, 38, "반품 요청용   /   약사 승인본")
        canvas.drawRightString(540, 38, str(canvas.getPageNumber()))
        if data["is_mock"]:
            canvas.setFillColor(colors.HexColor("#b33723"))
            canvas.drawString(215, 38, "MOCK  ·  테스트용  /  실제 반품 불가")
            canvas.setFillAlpha(0.12)
            canvas.translate(295, 410)
            canvas.rotate(35)
            canvas.setFont(FONT, 48)
            canvas.drawCentredString(0, 0, "테스트용  MOCK")
        canvas.restoreState()

    def line(value, size=12, color="#17344b"):
        return Paragraph(escape(str(value)), ParagraphStyle(
            "ko", fontName=FONT, fontSize=size, leading=size*1.45,
            wordWrap="CJK", textColor=colors.HexColor(color), spaceAfter=5))

    approved = datetime.fromisoformat(data["approved_at"]).astimezone(ZoneInfo("Asia/Seoul"))
    story = [line("의약품 회수 반품 요청서", 24), Spacer(1, 12)]
    for key, value in [
        ("수신 도매상", data["wholesaler"]), ("요청 약국", data["pharmacy"]),
        ("품목명", data["drug_name"]), ("제조사", data["manufacturer"]),
        ("제조번호", data["lot"]), ("반품 수량", f'{data["quantity"]} {data["unit"]}'),
        ("회수 사유", data["reason_for_recall"]), ("공고 출처", data["source"].upper()),
        ("승인 약사", data["approved_by"]), ("승인 시각", approved.strftime("%Y-%m-%d %H:%M:%S KST")),
    ]:
        story.extend([line(key, 9, "#12685f"), line(value or "미제공"), Spacer(1, 5)])
    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return stream.getvalue()
