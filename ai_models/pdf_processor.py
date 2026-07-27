"""
ai_models/pdf_processor.py
Phase 2 — PDF ingestion pipeline.
Extracts, cleans, and stores book pages from PDF files.
"""

import re
import logging
logger = logging.getLogger("books")


def extract_and_store_pages(book) -> int:
    """
    Extracts text page-by-page from a Book's PDF file.
    Stores each page as a BookPage row.
    Returns total pages processed.
    """
    from books.models import BookPage

    if not book.pdf_file:
        logger.warning(f"No PDF file for book: {book.title}")
        return 0

    try:
        import fitz   # PyMuPDF
    except ImportError:
        logger.error("PyMuPDF not installed. Run: pip install PyMuPDF")
        return 0

    pdf_path = book.pdf_file.path

    try:
        doc          = fitz.open(pdf_path)
        total_pages  = len(doc)
        chapter_num  = 0
        current_chapter = ""

        # Delete existing pages for this book (re-processing)
        BookPage.objects.filter(book=book).delete()

        pages_to_create = []

        from django.db import transaction
        with transaction.atomic():
            for page_num in range(total_pages):
                page = doc[page_num]
                raw  = page.get_text("text")

                if not raw.strip():
                    continue   # skip blank pages

                cleaned       = _clean_text(raw)
                chapter_title = _detect_chapter(cleaned)

                if chapter_title:
                    chapter_num    += 1
                    current_chapter = chapter_title

                pages_to_create.append(BookPage(
                    book           = book,
                    page_number    = page_num + 1,
                    raw_text       = cleaned,
                    chapter_title  = current_chapter,
                    chapter_number = chapter_num,
                ))

            # Batch insert for massive performance gains
            BookPage.objects.bulk_create(pages_to_create, batch_size=100)
            pages_created = len(pages_to_create)

        doc.close()

        # Update book metadata
        book.total_pages    = pages_created
        book.total_chapters = chapter_num
        book.save(update_fields=["total_pages", "total_chapters"])

        logger.info(f"Extracted {pages_created} pages from '{book.title}'")
        return pages_created

    except Exception as e:
        logger.error(f"PDF extraction failed for '{book.title}': {e}")
        return 0


def _clean_text(text: str) -> str:
    """Removes common PDF artifacts: headers, page numbers, excessive whitespace."""
    # Remove page numbers (standalone digits)
    text = re.sub(r'^\s*\d+\s*$', '', text, flags=re.MULTILINE)

    # Remove excessive whitespace / newlines
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r'[ \t]{2,}', ' ', text)

    # Remove hyphenation at line breaks (re-join words)
    text = re.sub(r'(\w)-\n(\w)', r'\1\2', text)

    return text.strip()


def _detect_chapter(text: str) -> str:
    """
    Detects chapter headings within the first 5 lines of a page.
    Returns chapter title or empty string.
    """
    lines = text.strip().split('\n')
    if not lines:
        return ""

    # Match patterns like: "Chapter 1", "CHAPTER ONE", "1. Title", "Part II", "Unit 1", "Lesson 1"
    patterns = [
        r'^chapter\s+\d+[:.\-\s]?',
        r'^chapter\s+(one|two|three|four|five|six|seven|eight|nine|ten)[:.\-\s]?',
        r'^\d+\.\s+[A-Z]',
        r'^(unit|lesson)\s+\d+[:.\-\s]?',
        r'^part\s+(i{1,3}|iv|v|vi|vii|viii|ix|x|\d+)[:.\-\s]?'
    ]

    # Scan the first few lines to bypass noise
    for line in lines[:5]:
        candidate = line.strip()
        for pattern in patterns:
            if re.match(pattern, candidate.lower()):
                return candidate[:200]

    return ""
