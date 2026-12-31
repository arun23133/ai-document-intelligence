"""Deterministic document intelligence: classification, entity and
field extraction, extractive summarisation and TF-IDF search.

No ML model and no external calls: classification is TF-IDF cosine
similarity against labelled category prototypes plus keyword signals,
entities are validated regex patterns (dates must be real calendar
dates, amounts are parsed to numbers), and summaries are extractive —
sentences are copied from the document, never invented.
"""
import math
import re
from collections import Counter
from datetime import date

STOPWORDS = frozenset(
    "a an and are as at be by for from has have in is it its of on or "
    "that the this to was were will with".split())
_WORD_RE = re.compile(r"[a-z][a-z0-9+#.-]*")

CATEGORIES = ("invoice", "contract", "resume", "report", "email", "other")

# Labelled prototype text per category; TF-IDF vectors are built over
# these plus the document being classified.
_PROTOTYPES = {
    "invoice": "invoice number bill to billed amount due subtotal tax gst "
                "total payable payment terms quantity unit price vendor seller buyer",
    "contract": "agreement parties whereas hereby clause terms conditions "
                "effective date governing law termination liability obligations "
                "signed witness indemnify confidentiality",
    "resume": "experience skills education projects summary objective "
              "employment history achievements certifications languages "
              "engineer developer manager degree university",
    "report": "report findings analysis results data quarter growth "
              "conclusion recommendations methodology observations "
              "performance metrics summary trend",
    "email": "dear regards subject hello please find attached meeting "
             "thanks kindly let me know follow up sincerely",
}
_KEYWORDS = {
    "invoice": ("invoice", "bill to", "amount due", "subtotal", "gstin"),
    "contract": ("agreement", "whereas", "governing law", "hereby", "clause"),
    "resume": ("resume", "curriculum vitae", "work experience", "skills:"),
    "report": ("executive summary", "findings", "methodology", "quarterly report"),
    "email": ("dear ", "regards,", "subject:", "please find attached"),
}


def tokenize(text):
    return [t for t in _WORD_RE.findall(text.lower()) if t not in STOPWORDS]


def _tfidf_vectors(docs):
    """TF-IDF vectors (dict term->weight) for a list of token lists."""
    n = len(docs)
    df = Counter()
    for doc in docs:
        df.update(set(doc))
    vectors = []
    for doc in docs:
        tf = Counter(doc)
        total = max(len(doc), 1)
        vectors.append({term: (count / total) * (math.log((n + 1) / (df[term] + 1)) + 1)
                        for term, count in tf.items()})
    return vectors


def _cosine(a, b):
    if not a or not b:
        return 0.0
    dot = sum(w * b.get(term, 0.0) for term, w in a.items())
    norm = math.sqrt(sum(w * w for w in a.values())) * \
        math.sqrt(sum(w * w for w in b.values()))
    return dot / norm if norm else 0.0


def classify(text):
    """Return {category, confidence, scores} for a document."""
    lowered = text.lower()
    categories = list(_PROTOTYPES)
    docs = [tokenize(_PROTOTYPES[c]) for c in categories] + [tokenize(text)]
    vectors = _tfidf_vectors(docs)
    scores = {}
    for i, category in enumerate(categories):
        score = _cosine(vectors[-1], vectors[i])
        hits = sum(1 for kw in _KEYWORDS[category] if kw in lowered)
        scores[category] = round(score + 0.08 * hits, 4)
    best = max(scores, key=scores.get)
    total = sum(scores.values())
    if scores[best] < 0.05:
        return {"category": "other", "confidence": 0.0, "scores": scores}
    confidence = round(scores[best] / total, 4) if total else 0.0
    return {"category": best, "confidence": confidence, "scores": scores}


_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+\d{1,3}[\s-]?)?(?:\d[\s-]?){9}\d\b")
_AMOUNT_RE = re.compile(
    r"(₹|Rs\.?|INR|\$|USD|€|EUR)\s?([\d,]+(?:\.\d{1,2})?)")
# GSTIN-like and PAN-like identifiers: pattern matches only, labelled as
# such — a match is not proof the identifier is registered or valid.
_GSTIN_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_URL_RE = re.compile(r"https?://[^\s)>\]]+")
_PERCENT_RE = re.compile(r"\b\d+(?:\.\d+)?\s?%")
_DATE_RES = (
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), (0, 1, 2)),
    (re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b"), (2, 1, 0)),
)
_MONTHS = {m: i + 1 for i, m in enumerate(
    ("january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"))}
_MONTH_DATE_RE = re.compile(
    r"\b(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})\b|\b([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})\b")
_CURRENCY = {"₹": "INR", "rs": "INR", "rs.": "INR", "inr": "INR",
             "$": "USD", "usd": "USD", "€": "EUR", "eur": "EUR"}


def _valid_date(year, month, day):
    try:
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return None


def extract_dates(text):
    found = []
    for pattern, order in _DATE_RES:
        for m in pattern.finditer(text):
            parts = [m.group(i + 1) for i in order]
            iso = _valid_date(*parts)
            if iso:
                found.append({"raw": m.group(0), "iso": iso})
    for m in _MONTH_DATE_RE.finditer(text):
        if m.group(1):
            day, month, year = m.group(1), m.group(2).lower(), m.group(3)
        else:
            month, day, year = m.group(4).lower(), m.group(5), m.group(6)
        if month in _MONTHS:
            iso = _valid_date(year, _MONTHS[month], day)
            if iso:
                found.append({"raw": m.group(0), "iso": iso})
    seen, unique = set(), []
    for item in found:
        if item["iso"] not in seen:
            seen.add(item["iso"])
            unique.append(item)
    return sorted(unique, key=lambda d: d["iso"])


def extract_entities(text):
    phones = []
    for m in _PHONE_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 10 <= len(digits) <= 13 and m.group(0) not in phones:
            phones.append(m.group(0).strip())
    amounts = []
    for m in _AMOUNT_RE.finditer(text):
        value = float(m.group(2).replace(",", ""))
        if math.isfinite(value):
            amounts.append({"raw": m.group(0).strip(), "value": value,
                            "currency": _CURRENCY[m.group(1).lower()]})
    return {
        "emails": sorted(set(_EMAIL_RE.findall(text))),
        "phones": phones,
        "amounts": amounts,
        "dates": extract_dates(text),
        "gstin_like": sorted(set(_GSTIN_RE.findall(text))),
        "pan_like": sorted(set(p for p in _PAN_RE.findall(text)
                               if not any(p in g for g in _GSTIN_RE.findall(text)))),
        "urls": sorted({u.rstrip(".,;:") for u in _URL_RE.findall(text)}),
        "percentages": sorted(set(p.replace(" ", "")
                                  for p in _PERCENT_RE.findall(text))),
    }


_KV_RE = re.compile(r"^\s*([A-Za-z][A-Za-z /&()-]{1,40}?)\s*[:#]\s*(.+?)\s*$",
                    re.MULTILINE)


def extract_key_values(text):
    pairs = {}
    for key, value in _KV_RE.findall(text):
        key = re.sub(r"\s+", " ", key.strip().lower())
        if key not in pairs and len(value) <= 200:
            pairs[key] = value
    return pairs


def _amount_value(raw):
    if raw is None:
        return None
    match = _AMOUNT_RE.search(raw) or re.search(r"([\d,]+(?:\.\d{1,2})?)", raw)
    if not match:
        return None
    group = match.group(2) if match.re is _AMOUNT_RE else match.group(1)
    value = float(group.replace(",", ""))
    return value if math.isfinite(value) else None


def _first(kv, *keys):
    for key in keys:
        if kv.get(key):
            return kv[key]
    return None


def extract_invoice_fields(text, kv=None):
    kv = kv if kv is not None else extract_key_values(text)
    fields = {
        "invoice_number": _first(kv, "invoice number", "invoice no",
                                 "invoice #", "invoice id"),
        "invoice_date": _first(kv, "invoice date", "date"),
        "due_date": _first(kv, "due date", "payment due"),
        "vendor": _first(kv, "vendor", "seller", "from", "billed by"),
        "buyer": _first(kv, "bill to", "buyer", "billed to", "customer"),
        "subtotal": _amount_value(_first(kv, "subtotal", "sub total")),
        "tax": _amount_value(_first(kv, "tax", "gst", "gst amount", "vat")),
        "total": _amount_value(_first(kv, "total", "grand total",
                                      "amount due", "total due")),
    }
    total_raw = _first(kv, "total", "grand total", "amount due", "total due")
    match = _AMOUNT_RE.search(total_raw or "")
    fields["currency"] = _CURRENCY[match.group(1).lower()] if match else None
    return {k: v for k, v in fields.items() if v is not None}


SKILLS = ("python", "java", "javascript", "typescript", "react", "node.js",
          "sql", "postgresql", "mongodb", "aws", "docker", "kubernetes",
          "machine learning", "data analysis", "blockchain", "solidity",
          "web3", "sales", "business development", "marketing", "excel",
          "flutter", "android", "ios", "git", "linux", "rest api")


def extract_resume_fields(text, kv=None):
    kv = kv if kv is not None else extract_key_values(text)
    lowered = text.lower()
    skills = [s for s in SKILLS
              if re.search(r"(?<![a-z])" + re.escape(s) + r"(?![a-z])", lowered)]
    years = re.search(r"(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)\s+(?:of\s+)?experience",
                      lowered)
    fields = {"name": _first(kv, "name", "candidate"),
              "skills": skills,
              "years_experience": float(years.group(1)) if years else None,
              "education": _first(kv, "education", "degree")}
    return {k: v for k, v in fields.items() if v not in (None, [])}


def extract_contract_fields(text, kv=None):
    kv = kv if kv is not None else extract_key_values(text)
    fields = {"parties": _first(kv, "parties", "between"),
              "effective_date": _first(kv, "effective date", "start date"),
              "term": _first(kv, "term", "duration"),
              "governing_law": _first(kv, "governing law", "jurisdiction")}
    return {k: v for k, v in fields.items() if v is not None}


def extract_fields(category, text, kv=None):
    if category == "invoice":
        return extract_invoice_fields(text, kv)
    if category == "resume":
        return extract_resume_fields(text, kv)
    if category == "contract":
        return extract_contract_fields(text, kv)
    return {}


_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


def summarise(text, max_sentences=3):
    """Extractive summary: highest-scoring sentences, original order."""
    sentences = [s.strip() for s in _SENTENCE_RE.split(
        re.sub(r"\s+", " ", text)) if len(s.strip()) > 25]
    if not sentences:
        return ""
    if len(sentences) <= max_sentences:
        return " ".join(sentences)
    freq = Counter(tokenize(text))
    scored = []
    for i, sentence in enumerate(sentences):
        words = tokenize(sentence)
        score = sum(freq[w] for w in words) / max(len(words), 1)
        if i == 0:
            score *= 1.2  # lead sentence usually frames the document
        scored.append((score, i))
    chosen = sorted(i for _, i in sorted(scored, reverse=True)[:max_sentences])
    return " ".join(sentences[i] for i in chosen)


def search_documents(documents, query, limit=10):
    """TF-IDF ranked search over [{id, title, text, ...}] documents."""
    query_tokens = tokenize(query)
    if not query_tokens or not documents:
        return []
    docs = [tokenize(d["title"] + " " + d["text"]) for d in documents]
    vectors = _tfidf_vectors(docs + [query_tokens])
    results = []
    for doc, vector in zip(documents, vectors):
        score = _cosine(vector, vectors[-1])
        if score <= 0:
            continue
        snippet = _snippet(doc["text"], query_tokens)
        results.append({"id": doc["id"], "title": doc["title"],
                        "category": doc.get("category"),
                        "status": doc.get("status"),
                        "score": round(score, 4), "snippet": snippet})
    return sorted(results, key=lambda r: -r["score"])[:limit]


def _snippet(text, query_tokens, width=160):
    lowered = text.lower()
    positions = [lowered.find(t) for t in query_tokens if lowered.find(t) >= 0]
    if not positions:
        return re.sub(r"\s+", " ", text[:width]).strip()
    start = max(0, min(positions) - 60)
    return re.sub(r"\s+", " ", text[start:start + width]).strip()
