"""AI document intelligence (stdlib only): classification, extraction,
summarisation and TF-IDF search over text documents."""
from .extract import classify, extract_entities, summarise
from .service import DocumentService

__version__ = "1.0.0"
__all__ = ["DocumentService", "classify", "extract_entities", "summarise",
           "__version__"]
