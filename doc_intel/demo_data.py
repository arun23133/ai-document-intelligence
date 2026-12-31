"""Labelled fictional demo documents: invoice, contract, resume,
report and one left pending. Names, ids and amounts are invented."""

INVOICE = """TAX INVOICE (fictional demo document)
Invoice Number: INV-DEMO-2026-001
Invoice Date: 2026-12-01
Due Date: 2026-12-31
Vendor: Demo Cloud Services Pvt Ltd
Bill To: Example Retail LLP
GSTIN: 27ABCDE1234F1Z5
Contact: billing@demo-cloud.example, +91 9000000001
Subtotal: ₹84,000.00
GST: ₹15,120.00
Total: ₹99,120.00
Payment terms: net 30 days. Please pay the amount due before the due date.
"""

CONTRACT = """SERVICE AGREEMENT (fictional demo document)
Parties: Demo Cloud Services Pvt Ltd and Example Retail LLP
Effective Date: 1 January 2027
Term: 12 months
Governing Law: India
Whereas the parties wish to record the terms of this agreement, it is
hereby agreed that each clause below binds both parties. The provider
shall deliver the services described in the schedule and the client
shall pay the agreed fees on time. Either party may terminate this
agreement with thirty days written notice. Liability under this
contract is limited to the fees paid in the preceding three months.
Confidentiality obligations survive termination of this agreement.
"""

RESUME = """RESUME (fictional demo document)
Name: Demo Candidate
Email: demo.candidate@example.com
Phone: +91 9000000002
Summary: Business development manager with 5 years of experience in
Web3 and fintech partnerships across India and remote markets.
Skills: business development, sales, blockchain, web3, python, sql, excel
Education: MBA, Demo University
Achievements: closed partnership deals, built a partner pipeline and
led go-to-market launches for tokenisation products.
"""

REPORT = """QUARTERLY REPORT (fictional demo document)
Executive summary: revenue grew during the quarter as partner signings
increased across the region. The findings show growth of 18% in new
accounts and a steady improvement in retention metrics. Our analysis
of the data indicates that onboarding time fell while support tickets
also declined. The methodology combined transaction data with customer
interviews over the quarter. In conclusion, the recommendations are
to expand the partner programme and keep investing in onboarding.
"""

PENDING = """INVOICE (fictional demo document, left pending)
Invoice Number: INV-DEMO-2026-002
Vendor: Demo Design Studio
Bill To: Example Retail LLP
Total: ₹25,000.00
"""


def seed_demo(svc):
    if svc.store.data["meta"].get("demo_seeded"):
        return {"already_seeded": True, "analytics": svc.analytics(),
                "documents": []}
    invoice = svc.ingest({"title": "[demo] Demo Cloud invoice INV-DEMO-2026-001",
                          "text": INVOICE, "source": "demo-seed",
                          "auto_process": True})
    svc.transition(invoice["id"], {"status": "verified", "by": "demo-reviewer"})
    contract = svc.ingest({"title": "[demo] Service agreement",
                           "text": CONTRACT, "source": "demo-seed",
                           "auto_process": True})
    resume = svc.ingest({"title": "[demo] Candidate resume",
                         "text": RESUME, "source": "demo-seed",
                         "auto_process": True})
    report = svc.ingest({"title": "[demo] Quarterly report",
                         "text": REPORT, "source": "demo-seed",
                         "auto_process": True})
    pending = svc.ingest({"title": "[demo] Design studio invoice (pending)",
                          "text": PENDING, "source": "demo-seed"})
    svc.store.data["meta"]["demo_seeded"] = True
    svc.store.save()
    docs = [svc.get_document(d["id"])
            for d in (invoice, contract, resume, report, pending)]
    return {"already_seeded": False, "analytics": svc.analytics(),
            "documents": [{"id": d["id"], "title": d["title"],
                           "status": d["status"], "category": d["category"],
                           "confidence": d["confidence"],
                           "fields": d["fields"]} for d in docs]}
