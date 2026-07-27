"""
chatbot/rag_pipeline.py

RAG Pipeline: Pinecone retrieval + OpenRouter (Mistral) generation.
This is the ONLY place OpenRouter is called in the entire project.

Embedding model: all-MiniLM-L6-v2  →  384-dimensional vectors
Pinecone index MUST be created with dimension=384, metric=cosine

To fix a wrong-dimension index:
  python manage.py recreate_pinecone_index
"""

import logging
logger = logging.getLogger("chatbot")

# ── IMPORTANT: This is the embedding dimension ────────────────
EMBEDDING_DIM = 384          # all-MiniLM-L6-v2 output size
EMBEDDING_MODEL = "all-MiniLM-L6-v2"

# ── Sentence Transformer (local, no API cost) ─────────────────
_embedder = None

def get_embedder():
    global _embedder
    if _embedder is None:
        try:
            from sentence_transformers import SentenceTransformer
            _embedder = SentenceTransformer(EMBEDDING_MODEL)
            logger.info(f"Sentence transformer loaded: {EMBEDDING_MODEL} (dim={EMBEDDING_DIM})")
        except ImportError:
            logger.warning("sentence-transformers not installed.")
    return _embedder


# ── Pinecone client ───────────────────────────────────────────
_pinecone_index = None

def get_pinecone_index():
    global _pinecone_index
    if _pinecone_index is None:
        try:
            from pinecone import Pinecone
            from django.conf import settings
            pc = Pinecone(api_key=settings.PINECONE_API_KEY)

            # Verify the index exists and has the correct dimension
            index_name = settings.PINECONE_INDEX_NAME
            index_info  = pc.describe_index(index_name)
            actual_dim  = index_info.dimension

            if actual_dim != EMBEDDING_DIM:
                logger.error(
                    f"Pinecone index '{index_name}' has dimension {actual_dim} "
                    f"but embedder produces {EMBEDDING_DIM} dimensions. "
                    f"Run: python manage.py recreate_pinecone_index"
                )
                return None

            _pinecone_index = pc.Index(index_name)
            logger.info(f"Pinecone index connected: {index_name} (dim={actual_dim})")
        except Exception as e:
            logger.warning(f"Pinecone not available: {e}")
    return _pinecone_index


# ── OpenRouter client (singleton) ─────────────────────────────
_openrouter_client = None

def get_openrouter_client():
    global _openrouter_client
    if _openrouter_client is None:
        from ai_models.openrouter_client import openrouter_client
        _openrouter_client = openrouter_client
    return _openrouter_client


# ── Embed book into Pinecone ──────────────────────────────────
def embed_book_to_pinecone(book_id: int):
    """
    Embeds all BookPage rows for a book into Pinecone.
    Called by books/tasks.py when admin uploads a book.
    
    Vector dimensions: 384 (all-MiniLM-L6-v2)
    Your Pinecone index MUST be created with dimension=384.
    """
    from books.models import Book, BookPage

    try:
        book     = Book.objects.get(id=book_id)
        pages    = BookPage.objects.filter(book=book)
        index    = get_pinecone_index()
        embedder = get_embedder()

        if not index or not embedder:
            logger.warning(
                "Pinecone/embedder not ready — skipping embed. "
                "Check your Pinecone index dimension (must be 384)."
            )
            return

        vectors = []
        for page in pages:
            if not page.raw_text.strip():
                continue

            chunks = _split_into_chunks(page.raw_text, chunk_size=300)
            for i, chunk in enumerate(chunks):
                vec_id    = f"book{book_id}_p{page.page_number}_c{i}"
                embedding = embedder.encode(chunk).tolist()

                # Sanity check dimension
                if len(embedding) != EMBEDDING_DIM:
                    logger.error(
                        f"Embedding dimension mismatch: got {len(embedding)}, "
                        f"expected {EMBEDDING_DIM}"
                    )
                    return

                vectors.append((
                    vec_id,
                    embedding,
                    {
                        "book_id":    book_id,
                        "book_title": book.title,
                        "page":       page.page_number,
                        "chapter":    page.chapter_title or "",
                        "text":       chunk,
                    }
                ))

            # Upsert in batches of 100
            if len(vectors) >= 100:
                index.upsert(vectors=vectors)
                vectors = []

        if vectors:
            index.upsert(vectors=vectors)

        book.embeddings_stored = True
        book.save(update_fields=["embeddings_stored"])
        logger.info(f"Pinecone embeddings stored for: '{book.title}'")

    except Exception as e:
        logger.error(f"embed_book_to_pinecone failed for book {book_id}: {e}")


def _split_into_chunks(text: str, chunk_size: int = 300) -> list:
    """Splits text into overlapping word chunks."""
    words  = text.split()
    chunks = []
    step   = chunk_size - 50   # 50-word overlap
    for i in range(0, len(words), step):
        chunk = " ".join(words[i: i + chunk_size])
        if chunk:
            chunks.append(chunk)
    return chunks


# ── Main RAG answer function ──────────────────────────────────
def answer_question(query: str, book_id: int = None,
                    chat_history: list = []) -> tuple:
    """
    Full RAG pipeline:
      1. Embed user query (384-dim)
      2. Retrieve top-K chunks from Pinecone
      3. Build context + chat history
      4. Call OpenRouter (Mistral) → get answer
    Returns: (answer_text, source_chunk_ids_csv)
    """

    context          = ""
    source_chunk_ids = []

    embedder = get_embedder()
    index    = get_pinecone_index()

    if embedder and index:
        try:
            query_vector = embedder.encode(query).tolist()
            filter_dict  = {"book_id": book_id} if book_id else {}

            results = index.query(
                vector=query_vector,
                top_k=8,                 # more context chunks for deeper answers
                filter=filter_dict,
                include_metadata=True
            )

            chunks           = [m.metadata.get("text", "") for m in results.matches]
            source_chunk_ids = [m.id for m in results.matches]
            context          = "\n\n".join(c for c in chunks if c)

        except Exception as e:
            logger.warning(f"Pinecone retrieval failed: {e}")
            context = _fallback_db_search(query, book_id)
    else:
        context = _fallback_db_search(query, book_id)

    # Build messages for LLM
    system_prompt = (
        "You are an expert literary analyst and AI book assistant for the E-lib Voice digital library. "
        "Your role is to provide DEEP, INSIGHTFUL analysis of books — not surface-level summaries.\n\n"

        "When answering:\n"
        "- Explore themes, motifs, symbolism, and underlying meaning\n"
        "- Analyse character psychology, motivations, and development arcs\n"
        "- Discuss narrative structure, writing style, and authorial intent\n"
        "- Draw connections between ideas across chapters\n"
        "- Offer critical perspectives and nuanced interpretations\n"
        "- Use clear **Markdown formatting**: bold key terms, use numbered lists for structured breakdowns, "
        "and use headers (##) to organise multi-part answers\n"
        "- Always ground your analysis in the actual text — quote or reference specific passages when relevant\n"
        "- If the question is about a concept from the book, explain HOW it appears in the text, "
        "not just WHAT it is\n\n"

        "Tone: scholarly yet accessible. Authoritative but engaging. "
        "Write as a professor who loves their subject.\n\n"
    )

    if context:
        system_prompt += f"## Retrieved Book Passages (use these as the primary source):\n\n{context}"
    else:
        system_prompt += (
            "No specific passages were retrieved. Draw on general literary knowledge but clearly note "
            "when you are speaking from general knowledge rather than the specific text."
        )

    messages = [
        {"role": "system", "content": system_prompt},
        *chat_history,
        {"role": "user",   "content": query},
    ]

    try:
        client = get_openrouter_client()
        answer = client.chat(messages=messages, max_tokens=2000, temperature=0.3)
        logger.debug(f"Chatbot answered: '{query[:60]}'")
        return answer, ",".join(source_chunk_ids)


    except Exception as e:
        logger.error(f"OpenRouter call failed: {e}")
        return (
            "I'm having trouble connecting to the AI service right now. "
            "Please try again in a moment."
        ), ""


def _fallback_db_search(query: str, book_id: int = None) -> str:
    """MySQL fallback when Pinecone is unavailable."""
    from books.models import BookPage
    from django.db.models import Q

    qs = BookPage.objects.filter(Q(raw_text__icontains=query))
    if book_id:
        qs = qs.filter(book_id=book_id)
    qs = qs[:5]
    return "\n\n".join([p.raw_text[:400] for p in qs])
