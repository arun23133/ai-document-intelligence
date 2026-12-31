"""Run document intelligence over labelled DEMO (fictional) documents.
Usage: python examples/demo.py"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from doc_intel import DocumentService
from doc_intel.demo_data import seed_demo
svc = DocumentService()
out = seed_demo(svc)
for d in out["documents"]:
    print(f"{d['id']} status={d['status']:<9} category={str(d['category']):<9} "
          f"confidence={d['confidence']}")
print(json.dumps(out["analytics"], indent=2))
