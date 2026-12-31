"""Factual notice transcription only. Never borrow evidence from US recalls."""
from app.rag.models import EvidenceChunk, EvidencePlan, EvidenceResult, EvidenceTarget, SufficiencyResult
from app.orchestration.service import SimpleDraftGenerator


class NoticeEvidence:
    def __init__(self, event):
        self.event = event

    def retrieve(self, *, query, context, top_k):
        event = self.event
        complete = bool(event.reason_for_recall and event.lot and event.recall_initiation_date)
        chunks = [EvidenceChunk(
            chunk_id=event.event_id, chunk_index=0, document_id=event.recall_number,
            document_type="recall_notice", event_type="recall", section="recall_notice",
            source_path="MFDS MOCK" if event.is_mock else "https://www.data.go.kr/data/15059114/openapi.do",
            content=f"{event.product_description} / {event.lot} / {event.reason_for_recall}",
            score=1.0, drug_name=event.drug_name, lot=event.lot, recall_number=event.recall_number,
        )] if complete else []
        required = ["recall_notice"]
        return EvidenceResult(
            query=query, context=context, chunks=chunks,
            plan=EvidencePlan(event_type="recall", targets=[EvidenceTarget("recall_notice")]),
            sufficiency=SufficiencyResult(
                required_document_types=required, found_document_types=required if complete else [],
                missing_document_types=[] if complete else required, weak_document_types=[],
                coverage_score=float(complete), evidence_status="sufficient" if complete else "insufficient",
                needs_evidence_review=not complete, citations_ready=complete,
            ),
        )


class NoticeDraft(SimpleDraftGenerator):
    def generate(self, *, state, evidence_result):
        draft = super().generate(state=state, evidence_result=evidence_result)
        event = state.event_normalized
        title = ("[테스트용] " if event.is_mock else "") + "식약처 회수·판매중지 공고 검토"
        action = "약사가 공고 원문, 제조번호 및 실제 재고를 확인해 주세요."
        return draft.model_copy(update=dict(
            title=title, summary=f"{event.recall_initiation_date} · {event.drug_name} · {event.reason_for_recall}",
            recommended_review_action=action,
            citations=[c.model_copy(update={"sentence": action}) for c in draft.citations],
        ))
