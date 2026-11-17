from __future__ import annotations

import json
import sys
from pathlib import Path

from pypdf import PdfReader


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) not in {2, 3}:
        raise SystemExit("usage: pdf_text_extraction.py INPUT.pdf [MAX_PAGES]")
    path = Path(sys.argv[1])
    max_pages = int(sys.argv[2]) if len(sys.argv) == 3 else None
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from backend.crawlers.portal_worker import pdf_publication_date

    publication_date = pdf_publication_date(path.read_bytes())
    reader = PdfReader(str(path))
    pages = []
    for index, page in enumerate(reader.pages, start=1):
        if max_pages is not None and index > max_pages:
            break
        text = (page.extract_text() or "").strip()
        if text:
            pages.append(f"[Page {index}]\n{text}")
    print(
        json.dumps(
            {
                "page_count": len(reader.pages),
                "publication_date": publication_date,
                "document_title": str((reader.metadata or {}).get("/Title", "")),
                "text": "\n\n".join(pages),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
