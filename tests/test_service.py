import math
import tempfile
import unittest
from pathlib import Path

from doc_intel import DocumentService
from doc_intel.demo_data import INVOICE, RESUME, seed_demo
from doc_intel.errors import ConflictError, NotFoundError, ValidationError
from doc_intel.store import JsonStore


class TestWorkflow(unittest.TestCase):
    def setUp(self):
        self.svc = DocumentService()

    def ingest(self, text=INVOICE, **kw):
        return self.svc.ingest({"title": "Doc", "text": text, **kw})

    def test_ingest_defaults_pending_unprocessed(self):
        doc = self.ingest()
        self.assertEqual(doc["status"], "pending")
        self.assertIsNone(doc["category"])
        self.assertIsNone(doc["entities"])

    def test_auto_process_extracts_everything(self):
        doc = self.ingest(auto_process=True)
        self.assertEqual(doc["status"], "processed")
        self.assertEqual(doc["category"], "invoice")
        self.assertEqual(doc["fields"]["total"], 99120.0)
        self.assertTrue(doc["summary"])
        self.assertTrue(doc["entities"]["emails"])

    def test_process_then_verify(self):
        doc = self.ingest()
        doc = self.svc.process(doc["id"])
        self.assertEqual(doc["status"], "processed")
        doc = self.svc.transition(doc["id"],
                                  {"status": "verified", "by": "checker-1"})
        self.assertEqual(doc["status"], "verified")
        self.assertEqual(doc["verified_by"], "checker-1")
        self.assertEqual([h["status"] for h in doc["history"]],
                         ["pending", "processed", "verified"])

    def test_verify_pending_conflict(self):
        doc = self.ingest()
        with self.assertRaises(ConflictError):
            self.svc.transition(doc["id"], {"status": "verified"})

    def test_process_twice_conflict(self):
        doc = self.ingest(auto_process=True)
        with self.assertRaises(ConflictError):
            self.svc.process(doc["id"])

    def test_reject_and_requeue_clears_extraction(self):
        doc = self.ingest(auto_process=True)
        doc = self.svc.transition(doc["id"], {"status": "rejected"})
        doc = self.svc.transition(doc["id"], {"status": "pending"})
        self.assertEqual(doc["status"], "pending")
        self.assertIsNone(doc["category"])
        doc = self.svc.process(doc["id"])
        self.assertEqual(doc["category"], "invoice")

    def test_verified_is_terminal(self):
        doc = self.ingest(auto_process=True)
        self.svc.transition(doc["id"], {"status": "verified"})
        with self.assertRaises(ConflictError):
            self.svc.transition(doc["id"], {"status": "rejected"})

    def test_transition_to_processed_must_use_process(self):
        doc = self.ingest()
        with self.assertRaises(ValidationError):
            self.svc.transition(doc["id"], {"status": "processed"})

    def test_list_filters(self):
        self.ingest(auto_process=True)
        self.ingest(RESUME, auto_process=True)
        self.ingest()
        self.assertEqual(len(self.svc.list_documents(status="pending")), 1)
        self.assertEqual(
            len(self.svc.list_documents(category="resume")), 1)
        self.assertEqual(len(self.svc.list_documents()), 3)

    def test_search_with_filters(self):
        self.ingest(auto_process=True)
        self.ingest(RESUME, auto_process=True)
        results = self.svc.search("invoice total due")
        self.assertEqual(results[0]["category"], "invoice")
        filtered = self.svc.search("experience skills", category="resume")
        self.assertTrue(all(r["category"] == "resume" for r in filtered))

    def test_analytics(self):
        seed_demo(self.svc)
        a = self.svc.analytics()
        self.assertEqual(a["documents"], 5)
        self.assertEqual(a["by_status"]["pending"], 1)
        self.assertEqual(a["by_status"]["verified"], 1)
        self.assertEqual(a["invoice_totals_by_currency"], {"INR": 99120.0})
        self.assertIn("blockchain", a["top_skills"])
        self.assertGreater(a["entities_extracted"]["emails"], 0)

    def test_analyse_text_stateless(self):
        result = self.svc.analyse_text({"text": INVOICE})
        self.assertEqual(result["category"], "invoice")
        self.assertEqual(self.svc.analytics()["documents"], 0)

    def test_get_missing(self):
        with self.assertRaises(NotFoundError):
            self.svc.get_document("doc-9999")


class TestValidation(unittest.TestCase):
    def setUp(self):
        self.svc = DocumentService()

    def test_missing_title_or_text(self):
        with self.assertRaises(ValidationError):
            self.svc.ingest({"text": "hello world document"})
        with self.assertRaises(ValidationError):
            self.svc.ingest({"title": "t", "text": "   "})
        with self.assertRaises(ValidationError):
            self.svc.ingest({"title": "t", "text": 123})

    def test_auto_process_must_be_bool(self):
        with self.assertRaises(ValidationError):
            self.svc.ingest({"title": "t", "text": "some text here",
                             "auto_process": "yes"})

    def test_bool_nan_inf_numbers_rejected(self):
        for bad in (True, math.nan, math.inf, 0, 99, "3"):
            with self.assertRaises(ValidationError):
                self.svc.ingest({"title": "t", "text": "some text here",
                                 "summary_sentences": bad})
        for bad in (True, math.nan, math.inf, 0, 501, "3"):
            with self.assertRaises(ValidationError):
                self.svc.list_documents(limit=bad)
        for bad in (True, math.nan, math.inf, 0, 101, "3"):
            with self.assertRaises(ValidationError):
                self.svc.search("invoice", limit=bad)

    def test_bad_status_category_query(self):
        with self.assertRaises(ValidationError):
            self.svc.list_documents(status="done")
        with self.assertRaises(ValidationError):
            self.svc.list_documents(category="passport")
        with self.assertRaises(ValidationError):
            self.svc.search("")

    def test_returned_doc_is_a_copy(self):
        doc = self.svc.ingest({"title": "t", "text": INVOICE,
                               "auto_process": True})
        doc["status"] = "verified"
        doc["fields"]["total"] = 1
        fresh = self.svc.get_document(doc["id"])
        self.assertEqual(fresh["status"], "processed")
        self.assertEqual(fresh["fields"]["total"], 99120.0)


class TestPersistenceAndDemo(unittest.TestCase):
    def test_persistence_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "docs.json")
            svc = DocumentService(JsonStore(path))
            doc = svc.ingest({"title": "t", "text": INVOICE,
                              "auto_process": True})
            reloaded = DocumentService(JsonStore(path))
            self.assertEqual(reloaded.get_document(doc["id"])["category"],
                             "invoice")
            nxt = reloaded.ingest({"title": "t2", "text": RESUME})
            self.assertNotEqual(nxt["id"], doc["id"])

    def test_corrupt_store_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("[1,2]", encoding="utf-8")
            with self.assertRaises(ValueError):
                JsonStore(str(path))

    def test_demo_seed_idempotent_and_labelled(self):
        svc = DocumentService()
        out = seed_demo(svc)
        self.assertEqual(len(out["documents"]), 5)
        categories = {d["category"] for d in out["documents"]}
        self.assertEqual(categories,
                         {"invoice", "contract", "resume", "report", None})
        self.assertTrue(seed_demo(svc)["already_seeded"])
        self.assertEqual(svc.analytics()["documents"], 5)
        for doc in svc.list_documents():
            self.assertIn("[demo]", doc["title"])


if __name__ == "__main__":
    unittest.main()
