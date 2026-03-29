"""
books/tasks.py
Full pipeline orchestrator when admin adds a new book.
Called by books/signals.py via post_save signal.
"""

import logging
logger = logging.getLogger("books")


def process_new_book(book_id: int):
    from books.models import Book

    try:
        book = Book.objects.get(id=book_id)
    except Book.DoesNotExist:
        logger.error(f"process_new_book: book {book_id} not found")
        return

    logger.info(f"Processing pipeline started: '{book.title}'")

    # Step 1: PDF → BookPage rows
    _step_extract_pdf(book)

    # Step 2: BookEmbedding for recommendations
    _step_generate_embedding(book_id)

    # Step 3: Pinecone embeddings for chatbot RAG
    _step_pinecone_embed(book_id)

    logger.info(f"Processing pipeline complete: '{book.title}'")


def _step_extract_pdf(book):
    try:
        book.pdf_processing_status = "processing"
        book.save(update_fields=["pdf_processing_status"])

        from ai_models.pdf_processor import extract_and_store_pages
        pages = extract_and_store_pages(book)

        book.pdf_processing_status = "done"
        book.save(update_fields=["pdf_processing_status"])
        logger.info(f"PDF extracted: {pages} pages for '{book.title}'")

    except Exception as e:
        book.pdf_processing_status = "failed"
        book.save(update_fields=["pdf_processing_status"])
        logger.error(f"PDF extraction failed for '{book.title}': {e}")


def _step_generate_embedding(book_id: int):
    try:
        from ai_models.recommendation_engine import on_new_book_added
        on_new_book_added(book_id)
        logger.info(f"Recommendation embedding done for book {book_id}")
    except Exception as e:
        logger.error(f"Recommendation embedding failed for book {book_id}: {e}")


def _step_pinecone_embed(book_id: int):
    try:
        from chatbot.rag_pipeline import embed_book_to_pinecone
        embed_book_to_pinecone(book_id)
        logger.info(f"Pinecone embedding done for book {book_id}")
    except Exception as e:
        logger.error(f"Pinecone embedding failed for book {book_id}: {e}")
