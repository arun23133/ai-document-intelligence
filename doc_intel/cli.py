import argparse
import json
import logging
import sys
from pathlib import Path

from .config import Config
from .demo_data import seed_demo
from .errors import DocIntelError
from .server import serve
from .service import DocumentService
from .store import JsonStore


def main(argv=None):
    logging.basicConfig(level=logging.INFO,
                        format="%(levelname)s %(name)s %(message)s")
    ap = argparse.ArgumentParser(prog="doc-intel",
                                 description="AI document intelligence platform")
    ap.add_argument("--data", help="JSON data file (default: DOCINTEL_DATA or data/documents.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", default=argparse.SUPPRESS,
                        help="JSON data file (default: DOCINTEL_DATA or data/documents.json)")
    sub.add_parser("demo", parents=[common],
                   help="seed labelled fictional demo documents and show analytics")
    s = sub.add_parser("serve", parents=[common], help="run REST API + web demo UI")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    s.add_argument("--seed-demo", action="store_true")
    sub.add_parser("analytics", parents=[common])
    lst = sub.add_parser("list", parents=[common], help="list documents")
    lst.add_argument("--status")
    lst.add_argument("--category")
    show = sub.add_parser("show", parents=[common], help="show one document in full")
    show.add_argument("doc_id")
    ing = sub.add_parser("ingest", parents=[common],
                         help="ingest a text file and process it")
    ing.add_argument("path")
    ing.add_argument("--title")
    proc = sub.add_parser("process", parents=[common],
                          help="process a pending document")
    proc.add_argument("doc_id")
    ver = sub.add_parser("verify", parents=[common],
                         help="mark a processed document verified")
    ver.add_argument("doc_id")
    ver.add_argument("--by", default="reviewer")
    srch = sub.add_parser("search", parents=[common],
                          help="TF-IDF ranked search over stored documents")
    srch.add_argument("query")
    an = sub.add_parser("analyse", parents=[common],
                        help="classify/extract a local text file without storing it")
    an.add_argument("path")
    args = ap.parse_args(argv)
    try:
        cfg = Config.from_env()
        if args.cmd == "serve":
            cfg = Config(host=args.host or cfg.host,
                         port=cfg.port if args.port is None else args.port,
                         data_path=args.data or cfg.data_path)
            serve(cfg, seed=args.seed_demo)
            return 0
        svc = DocumentService(JsonStore(args.data or cfg.data_path))
        if args.cmd == "demo":
            out = seed_demo(svc)
            if out.get("already_seeded"):
                print("Demo data already seeded in this data file; "
                      "use a fresh --data path to re-seed.")
            print("Demo documents (fictional):")
            for d in out.get("documents", []):
                print(f"  {d['id']} status={d['status']:<9} "
                      f"category={str(d['category']):<9} "
                      f"confidence={d['confidence']} title={d['title']}")
            print("\nAnalytics:")
            print(json.dumps(out["analytics"], indent=2))
        elif args.cmd == "analytics":
            print(json.dumps(svc.analytics(), indent=2))
        elif args.cmd == "list":
            print(json.dumps(svc.list_documents(args.status, args.category),
                             indent=2))
        elif args.cmd == "show":
            print(json.dumps(svc.get_document(args.doc_id), indent=2))
        elif args.cmd == "ingest":
            path = Path(args.path)
            doc = svc.ingest({"title": args.title or path.name,
                              "text": path.read_text(encoding="utf-8"),
                              "source": "cli", "auto_process": True})
            print(json.dumps({k: doc[k] for k in
                              ("id", "title", "status", "category",
                               "confidence", "fields", "summary")}, indent=2))
        elif args.cmd == "process":
            doc = svc.process(args.doc_id)
            print(json.dumps({"id": doc["id"], "status": doc["status"],
                              "category": doc["category"]}, indent=2))
        elif args.cmd == "verify":
            doc = svc.transition(args.doc_id,
                                 {"status": "verified", "by": args.by})
            print(json.dumps({"id": doc["id"], "status": doc["status"],
                              "verified_by": doc["verified_by"]}, indent=2))
        elif args.cmd == "search":
            print(json.dumps(svc.search(args.query), indent=2))
        elif args.cmd == "analyse":
            text = Path(args.path).read_text(encoding="utf-8")
            print(json.dumps(svc.analyse_text({"text": text}), indent=2))
        return 0
    except DocIntelError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
