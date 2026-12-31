"""DocumentService: ingest, process, verify, search, analytics.

Workflow: ``pending`` -> ``processed`` (classification, entities,
fields and summary extracted) -> ``verified`` (a human checked the
extraction) or ``rejected``. Ingestion can auto-process, but the
pending state is real: nothing is extracted until processing runs.
All public methods serialise on the store lock and return copies.
"""
import copy
import logging
import math
from collections import Counter
from datetime import datetime, timezone

from .errors import ConflictError, NotFoundError, ValidationError
from .extract import (CATEGORIES, classify, extract_entities, extract_fields,
                      extract_key_values, search_documents, summarise)
from .store import JsonStore

log = logging.getLogger("doc_intel")
STATUSES = ("pending", "processed", "verified", "rejected")
TRANSITIONS = {
    "pending": {"processed", "rejected"},
    "processed": {"verified", "rejected"},
    "verified": set(),
    "rejected": {"pending"},
}
MAX_TEXT_CHARS = 200_000


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _require_str(value, field, max_len=500):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field} must be a non-empty string")
    if len(value) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters")
    return value.strip()


def _optional_str(value, field, max_len=500):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string")
    if len(value) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters")
    return value.strip()


def _require_int(value, field, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or int(value) != value \
            or not lo <= value <= hi:
        raise ValidationError(f"{field} must be an integer between {lo} and {hi}")
    return int(value)


class DocumentService:
    def __init__(self, store=None):
        self.store = store or JsonStore()

    # ingest + processing ------------------------------------------------
    def ingest(self, payload):
        if not isinstance(payload, dict):
            raise ValidationError("request body must be a JSON object")
        title = _require_str(payload.get("title"), "title", 200)
        text = payload.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValidationError("text must be a non-empty string")
        if len(text) > MAX_TEXT_CHARS:
            raise ValidationError(f"text exceeds {MAX_TEXT_CHARS} characters")
        source = _optional_str(payload.get("source"), "source", 200) or "manual"
        auto_process = payload.get("auto_process", False)
        if not isinstance(auto_process, bool):
            raise ValidationError("auto_process must be a boolean")
        sentences = _require_int(payload.get("summary_sentences", 3),
                                 "summary_sentences", 1, 10)
        with self.store.lock:
            doc_id = f"doc-{self.store.data['meta']['next_id']:04d}"
            self.store.data["meta"]["next_id"] += 1
            doc = {"id": doc_id, "title": title, "text": text,
                   "source": source, "status": "pending",
                   "category": None, "confidence": None, "scores": None,
                   "entities": None, "fields": None, "key_values": None,
                   "summary": None, "summary_sentences": sentences,
                   "verified_by": None, "history": [
                       {"status": "pending", "at": now_iso(), "by": source}],
                   "created_at": now_iso(), "updated_at": now_iso()}
            self.store.data["documents"][doc_id] = doc
            if auto_process:
                self._process_locked(doc)
            self.store.save()
            log.info("ingested %s status=%s category=%s", doc_id,
                     doc["status"], doc["category"])
            return copy.deepcopy(doc)

    def _process_locked(self, doc):
        result = classify(doc["text"])
        kv = extract_key_values(doc["text"])
        doc["category"] = result["category"]
        doc["confidence"] = result["confidence"]
        doc["scores"] = result["scores"]
        doc["entities"] = extract_entities(doc["text"])
        doc["key_values"] = kv
        doc["fields"] = extract_fields(result["category"], doc["text"], kv)
        doc["summary"] = summarise(doc["text"], doc["summary_sentences"])
        doc["status"] = "processed"
        doc["updated_at"] = now_iso()
        doc["history"].append({"status": "processed", "at": now_iso(),
                               "by": "doc-intel pipeline"})

    def process(self, doc_id):
        with self.store.lock:
            doc = self._get(doc_id)
            if doc["status"] != "pending":
                raise ConflictError(
                    f"only a pending document can be processed (status is {doc['status']})")
            self._process_locked(doc)
            self.store.save()
            return copy.deepcopy(doc)

    def transition(self, doc_id, payload):
        if not isinstance(payload, dict):
            raise ValidationError("request body must be a JSON object")
        target = payload.get("status")
        if target not in STATUSES:
            raise ValidationError(f"status must be one of {STATUSES}")
        actor = _optional_str(payload.get("by"), "by", 100) or "reviewer"
        with self.store.lock:
            doc = self._get(doc_id)
            if target == "processed":
                raise ValidationError(
                    "use the process action to move pending -> processed")
            if target not in TRANSITIONS[doc["status"]]:
                raise ConflictError(
                    f"cannot move {doc['status']} -> {target}")
            doc["status"] = target
            if target == "verified":
                doc["verified_by"] = actor
            if target == "pending":  # re-queue a rejected document
                doc["category"] = doc["confidence"] = doc["scores"] = None
                doc["entities"] = doc["fields"] = doc["key_values"] = None
                doc["summary"] = None
                doc["verified_by"] = None
            doc["updated_at"] = now_iso()
            doc["history"].append({"status": target, "at": now_iso(),
                                   "by": actor})
            self.store.save()
            return copy.deepcopy(doc)

    # reads --------------------------------------------------------------
    def _get(self, doc_id):
        doc = self.store.data["documents"].get(doc_id)
        if doc is None:
            raise NotFoundError(f"document {doc_id!r} not found")
        return doc

    def get_document(self, doc_id):
        with self.store.lock:
            return copy.deepcopy(self._get(_require_str(doc_id, "document id", 100)))

    def list_documents(self, status=None, category=None, limit=100):
        limit = _require_int(limit, "limit", 1, 500)
        if status is not None and status not in STATUSES:
            raise ValidationError(f"status must be one of {STATUSES}")
        if category is not None and category not in CATEGORIES:
            raise ValidationError(f"category must be one of {CATEGORIES}")
        with self.store.lock:
            docs = sorted(self.store.data["documents"].values(),
                          key=lambda d: d["created_at"], reverse=True)
            if status:
                docs = [d for d in docs if d["status"] == status]
            if category:
                docs = [d for d in docs if d["category"] == category]
            return [self._summary_view(d) for d in docs[:limit]]

    @staticmethod
    def _summary_view(doc):
        return {"id": doc["id"], "title": doc["title"],
                "status": doc["status"], "category": doc["category"],
                "confidence": doc["confidence"], "source": doc["source"],
                "summary": doc["summary"], "fields": doc["fields"],
                "created_at": doc["created_at"]}

    def search(self, query, limit=10, category=None, status=None):
        query = _require_str(query, "query", 500)
        limit = _require_int(limit, "limit", 1, 100)
        if category is not None and category not in CATEGORIES:
            raise ValidationError(f"category must be one of {CATEGORIES}")
        if status is not None and status not in STATUSES:
            raise ValidationError(f"status must be one of {STATUSES}")
        with self.store.lock:
            docs = list(self.store.data["documents"].values())
            if category:
                docs = [d for d in docs if d["category"] == category]
            if status:
                docs = [d for d in docs if d["status"] == status]
            return search_documents(copy.deepcopy(docs), query, limit)

    def analyse_text(self, payload):
        """Stateless classification + extraction for one text blob."""
        if not isinstance(payload, dict):
            raise ValidationError("request body must be a JSON object")
        text = payload.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValidationError("text must be a non-empty string")
        if len(text) > MAX_TEXT_CHARS:
            raise ValidationError(f"text exceeds {MAX_TEXT_CHARS} characters")
        sentences = _require_int(payload.get("summary_sentences", 3),
                                 "summary_sentences", 1, 10)
        result = classify(text)
        kv = extract_key_values(text)
        return {**result, "entities": extract_entities(text),
                "key_values": kv,
                "fields": extract_fields(result["category"], text, kv),
                "summary": summarise(text, sentences)}

    # analytics ----------------------------------------------------------
    def analytics(self):
        with self.store.lock:
            docs = list(self.store.data["documents"].values())
            by_status = Counter(d["status"] for d in docs)
            by_category = Counter(d["category"] for d in docs if d["category"])
            entity_counts = Counter()
            invoice_totals = Counter()
            confidences = []
            skills = Counter()
            for d in docs:
                if d["confidence"] is not None:
                    confidences.append(d["confidence"])
                if d["entities"]:
                    for kind, values in d["entities"].items():
                        entity_counts[kind] += len(values)
                if d["category"] == "invoice" and d["fields"] \
                        and d["fields"].get("total") is not None:
                    invoice_totals[d["fields"].get("currency") or "unknown"] \
                        += d["fields"]["total"]
                if d["category"] == "resume" and d["fields"]:
                    skills.update(d["fields"].get("skills", []))
            processed = sum(1 for d in docs if d["status"] != "pending")
            return {
                "documents": len(docs),
                "by_status": {s: by_status.get(s, 0) for s in STATUSES},
                "by_category": {c: by_category.get(c, 0) for c in CATEGORIES},
                "processed_rate": round(processed / len(docs), 4) if docs else 0,
                "verified_rate": round(by_status.get("verified", 0) / len(docs), 4)
                if docs else 0,
                "avg_confidence": round(sum(confidences) / len(confidences), 4)
                if confidences else 0,
                "entities_extracted": dict(entity_counts),
                "invoice_totals_by_currency": {
                    k: round(v, 2) for k, v in sorted(invoice_totals.items())},
                "top_skills": dict(skills.most_common(10)),
            }
