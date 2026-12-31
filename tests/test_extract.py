import unittest

from doc_intel.demo_data import CONTRACT, INVOICE, REPORT, RESUME
from doc_intel.extract import (classify, extract_entities, extract_fields,
                               extract_key_values, search_documents,
                               summarise)


class TestClassify(unittest.TestCase):
    def test_invoice(self):
        result = classify(INVOICE)
        self.assertEqual(result["category"], "invoice")
        self.assertGreater(result["confidence"], 0.5)

    def test_contract(self):
        self.assertEqual(classify(CONTRACT)["category"], "contract")

    def test_resume(self):
        self.assertEqual(classify(RESUME)["category"], "resume")

    def test_report(self):
        self.assertEqual(classify(REPORT)["category"], "report")

    def test_email(self):
        text = ("Subject: Meeting tomorrow\nDear team,\nPlease find attached "
                "the agenda. Let me know if the time works.\nRegards,\nDemo")
        self.assertEqual(classify(text)["category"], "email")

    def test_other_for_unrelated(self):
        result = classify("zebra quantum banana telescope purple")
        self.assertEqual(result["category"], "other")
        self.assertEqual(result["confidence"], 0.0)

    def test_scores_cover_categories(self):
        scores = classify(INVOICE)["scores"]
        self.assertEqual(set(scores),
                         {"invoice", "contract", "resume", "report", "email"})


class TestEntities(unittest.TestCase):
    def test_emails_phones_urls(self):
        e = extract_entities(
            "Mail a@b.example or visit https://example.com/x, call +91 9000000001")
        self.assertEqual(e["emails"], ["a@b.example"])
        self.assertEqual(e["urls"], ["https://example.com/x"])
        self.assertTrue(any("9000000001" in p for p in e["phones"]))

    def test_amounts_parsed_with_currency(self):
        e = extract_entities("Total ₹1,23,456.50 and $99.99 and Rs 500")
        values = {(a["currency"], a["value"]) for a in e["amounts"]}
        self.assertIn(("INR", 123456.50), values)
        self.assertIn(("USD", 99.99), values)
        self.assertIn(("INR", 500.0), values)

    def test_dates_multiple_formats(self):
        e = extract_entities("From 2026-12-01 to 31/12/2026, signed 5 January 2027")
        isos = [d["iso"] for d in e["dates"]]
        self.assertEqual(isos, ["2026-12-01", "2026-12-31", "2027-01-05"])

    def test_invalid_date_rejected(self):
        e = extract_entities("Deadline 2026-02-30 and 99/99/2026")
        self.assertEqual(e["dates"], [])

    def test_gstin_and_pan_like(self):
        e = extract_entities("GSTIN 27ABCDE1234F1Z5 PAN PQRST6789K")
        self.assertEqual(e["gstin_like"], ["27ABCDE1234F1Z5"])
        # PAN inside the GSTIN is not double-reported
        self.assertEqual(e["pan_like"], ["PQRST6789K"])

    def test_percentages(self):
        e = extract_entities("growth of 18% and margin 12.5 %")
        self.assertEqual(e["percentages"], ["12.5%", "18%"])


class TestFields(unittest.TestCase):
    def test_invoice_fields(self):
        fields = extract_fields("invoice", INVOICE)
        self.assertEqual(fields["invoice_number"], "INV-DEMO-2026-001")
        self.assertEqual(fields["total"], 99120.0)
        self.assertEqual(fields["subtotal"], 84000.0)
        self.assertEqual(fields["tax"], 15120.0)
        self.assertEqual(fields["currency"], "INR")
        self.assertEqual(fields["vendor"], "Demo Cloud Services Pvt Ltd")
        self.assertEqual(fields["buyer"], "Example Retail LLP")

    def test_resume_fields(self):
        fields = extract_fields("resume", RESUME)
        self.assertEqual(fields["name"], "Demo Candidate")
        self.assertEqual(fields["years_experience"], 5.0)
        self.assertIn("blockchain", fields["skills"])
        self.assertIn("business development", fields["skills"])

    def test_contract_fields(self):
        fields = extract_fields("contract", CONTRACT)
        self.assertEqual(fields["governing_law"], "India")
        self.assertEqual(fields["term"], "12 months")
        self.assertIn("Demo Cloud", fields["parties"])

    def test_key_values(self):
        kv = extract_key_values("Vendor: Acme\nTotal: ₹100\nno colon line")
        self.assertEqual(kv["vendor"], "Acme")
        self.assertNotIn("no colon line", kv)


class TestSummariseAndSearch(unittest.TestCase):
    TEXT = ("Revenue grew strongly this quarter as partner signings rose. "
            "The weather in the city was pleasant during the festival week. "
            "Revenue growth was driven by partner signings and renewals. "
            "A local bakery opened near the office last Tuesday morning. "
            "Partner revenue and signings will remain the focus next quarter.")

    def test_summary_is_extractive_and_bounded(self):
        summary = summarise(self.TEXT, max_sentences=2)
        sentences = [s for s in summary.split(". ") if s.strip()]
        self.assertLessEqual(len(sentences), 2)
        for sentence in sentences:
            self.assertIn(sentence.strip().rstrip("."), self.TEXT)

    def test_summary_short_text_unchanged(self):
        text = "One short sentence here for the summary test."
        self.assertEqual(summarise(text), text)

    def test_summary_empty(self):
        self.assertEqual(summarise("hi"), "")

    def test_search_ranking(self):
        docs = [
            {"id": "d1", "title": "Invoice", "category": "invoice",
             "status": "processed",
             "text": "invoice total amount due payment vendor billing"},
            {"id": "d2", "title": "Resume", "category": "resume",
             "status": "processed",
             "text": "python developer experience skills education"},
            {"id": "d3", "title": "Invoice 2", "category": "invoice",
             "status": "processed", "text": "invoice payment due date"},
        ]
        results = search_documents(docs, "invoice payment due")
        self.assertTrue(results)
        self.assertNotIn("d2", [r["id"] for r in results])
        scores = [r["score"] for r in results]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(all(r["snippet"] for r in results))

    def test_search_no_match(self):
        docs = [{"id": "d1", "title": "A", "text": "alpha beta gamma"}]
        self.assertEqual(search_documents(docs, "zebra"), [])


if __name__ == "__main__":
    unittest.main()
