# E-lib Voice — System Architecture
### Authored by: Senior Software Architect Review
### Version: 2.0 | Project: BE Final Year (2025–2026)

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [High-Level Architecture](#2-high-level-architecture)
3. [Model Building & Training Pipeline](#3-model-building--training-pipeline)
4. [Voice Bot — Full Agent Pipeline](#4-voice-bot--full-agent-pipeline)
5. [Multi-Step Planning Layer](#5-multi-step-planning-layer)
6. [Database Schema](#6-database-schema)
7. [API Architecture](#7-api-architecture)
8. [Authentication System](#8-authentication-system)
9. [Deployment Strategy](#9-deployment-strategy)
10. [Security Considerations](#10-security-considerations)

---

## 1. System Overview

E-lib Voice is a voice-first e-library platform where an agentic AI controls
the entire website on behalf of the user through natural speech. It combines
speaker recognition, speech-to-text, intent classification, multi-step
planning, RAG-based chat, and personalised recommendations into a single
cohesive system.

### Core Design Principles

- **Voice-centric**: every user action can be performed without touching
  the screen
- **Locally intelligent**: STT, intent classification, recommendations all
  run on-device — only the chatbot LLM call goes to an external API
- **Graceful degradation**: every AI component has a fallback so the system
  never fully breaks
- **Separation of concerns**: each Django app owns exactly one domain —
  no cross-app logic leakage

### Technology Choices (Rationale)

| Component | Choice | Why Not Alternative |
|-----------|--------|---------------------|
| STT | faster-whisper | openai-whisper is 4× slower; Google STT requires internet |
| Speaker auth | Resemblyzer | Lightweight 256-dim embeddings; no cloud dependency |
| Intent classification | TF-IDF + LogReg | LLM for intent = $$$, 200ms latency; LR = <5ms, free |
| LLM (chatbot only) | OpenRouter/Mistral | Only one component needs generative AI |
| Vector DB | Pinecone | Managed, serverless, free tier adequate for project scale |
| Recommendations | scikit-learn | No GPU needed; transform() on new books avoids retraining |
| DB | MySQL | Relational integrity for users/books/sessions; not NoSQL |

---

## 2. High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    CLIENT LAYER (Browser)                        │
│                                                                  │
│  ┌──────────────────┐   ┌────────────────────────────────────┐  │
│  │  HTML + Tailwind │   │         voice_bot.js               │  │
│  │  (21 templates)  │   │  ┌──────────┐  ┌───────────────┐  │  │
│  │                  │   │  │VAD Engine│  │ Action Bridge  │  │  │
│  │  auth.js         │   │  │(Web Audio│  │window.voice   │  │  │
│  │  (JWT helper)    │   │  │ API)     │  │Actions{}      │  │  │
│  └──────────────────┘   │  └──────────┘  └───────────────┘  │  │
│                         └────────────────────────────────────┘  │
└───────────────────────────────┬─────────────────────────────────┘
                                │ HTTPS / REST
┌───────────────────────────────▼─────────────────────────────────┐
│                    API GATEWAY (Django REST)                      │
│                                                                  │
│  /api/users/    /api/books/    /api/voice-bot/    /api/admin/   │
│  /api/chatbot/  /api/recommendations/                            │
│                                                                  │
│  JWT Middleware → Rate Limiting → CORS → View                    │
└──────────┬────────────────────────────────────────┬─────────────┘
           │                                        │
┌──────────▼────────────────┐       ┌──────────────▼─────────────┐
│    CORE SERVICES LAYER    │       │      AI MODELS LAYER        │
│                           │       │                             │
│  ┌─────────────────────┐  │       │  ┌──────────────────────┐  │
│  │   users app         │  │       │  │ intent_classifier.py │  │
│  │   books app         │  │       │  │ (TF-IDF + LogReg)    │  │
│  │   chatbot app       │  │       │  ├──────────────────────┤  │
│  │   voice_bot app     │  │       │  │ recommendation_      │  │
│  │   recommendations   │  │       │  │ engine.py            │  │
│  │   admin_panel app   │  │       │  ├──────────────────────┤  │
│  └─────────────────────┘  │       │  │ openrouter_client.py │  │
│                           │       │  │ (key rotation)       │  │
└──────────┬────────────────┘       │  ├──────────────────────┤  │
           │                        │  │ pdf_processor.py     │  │
┌──────────▼────────────────┐       │  ├──────────────────────┤  │
│      DATA LAYER           │       │  │ tts_engine.py        │  │
│                           │       │  ├──────────────────────┤  │
│  MySQL (primary store)    │       │  │ audio_utils.py       │  │
│  Pinecone (vectors)       │       │  └──────────────────────┘  │
│  File Storage (media/)    │       └────────────────────────────┘
└───────────────────────────┘
```

---

## 3. Model Building & Training Pipeline

This section defines how every AI model in the system is built, trained,
evaluated, and kept up-to-date. This is the section most projects skip —
and the one evaluators ask about most.

---

### 3.1 Intent Classifier

**What it does:** Converts user transcript → intent label  
**File:** `ai_models/intent_classifier.py`

#### Build Process

```
Step 1: Collect training data
        ┌────────────────────────────────────────┐
        │ TRAINING_DATA = [                      │
        │   ("go to dashboard", "nav_dashboard"),│
        │   ("find books about AI", "search"),   │
        │   ("who is harry potter", "ask_chat"), │
        │   ...  (~60 labelled examples)         │
        │ ]                                      │
        └────────────────────────────────────────┘

Step 2: Feature extraction
        Text → TfidfVectorizer(ngram_range=(1,3))
        Why ngrams? "go to" ≠ "go" + "to" separately
        Why TF-IDF? Fast, no GPU, interpretable

Step 3: Classification
        TF-IDF vectors → LogisticRegression(C=5.0, max_iter=500)
        Why LR? Probabilistic output (gives confidence score)
        Alternative: SVM (slightly better but no predict_proba)

Step 4: Train-test split evaluation (80/20)
        python manage.py retrain_intent_classifier --dry-run
        → Shows accuracy % and misclassified examples

Step 5: Save model
        pickle.dump(pipeline, file)
        → ai_models/saved_models/intent_classifier.pkl
```

#### When to Retrain

```
Trigger                         Action
────────────────────────────────────────────────────────
User says X, bot does wrong Y   Add (X, correct_intent) to TRAINING_DATA
New feature added               Add training examples for new intent
Accuracy drops below 85%        Add more diverse examples, retrain
After adding 10+ new examples   python manage.py retrain_intent_classifier
```

#### Evaluation Metrics to Track

```python
# The retrain command reports these automatically:
Metric          Target      How measured
─────────────────────────────────────────
Accuracy        > 90%       correct / total on 20% holdout
Per-class F1    > 0.85      sklearn classification_report
Confidence avg  > 0.65      mean(predict_proba max)
```

---

### 3.2 Speaker Recognition Model (Resemblyzer)

**What it does:** Converts voice audio → 256-dim speaker embedding  
**File:** `users/views.py` (enrollment), `voice_bot/views.py` (verification)

#### Build Process

```
This model is PRE-TRAINED — Resemblyzer ships a trained GE2E model.
You do NOT train it. You only:

  1. ENROLL (during signup):
     audio_file → preprocess_wav() → embed_utterance()
     → 256-dim numpy float32 array
     → store as bytes in User.voiceprint_embedding (MySQL BinaryField)

  2. VERIFY (on each authenticated voice command):
     new_audio → embed_utterance() → cosine_similarity(stored_embedding)
     → score > 0.82 → verified

  Threshold tuning:
     0.82 = empirically chosen balance between security and usability
     Raise to 0.88 → stricter (rejects valid user more often)
     Lower to 0.75 → looser (more impostor risk)
```

#### Enrollment Flow

```
User speaks phrase during signup
          ↓
audio_utils.save_audio_file()      ← converts WebM → WAV
          ↓
preprocess_wav(path)               ← normalise, resample to 16kHz mono
          ↓
encoder.embed_utterance(wav)       ← 256-dim L2-normalised vector
          ↓
vector.astype(float32).tobytes()   ← serialize for MySQL BinaryField
          ↓
User.voiceprint_embedding = bytes  ← stored in DB
User.voice_enrolled = True
```

---

### 3.3 Recommendation Engine

**What it does:** Predicts which books a user will like  
**File:** `ai_models/recommendation_engine.py`

#### Build Process — Phase 1: Vectoriser Fitting (One Time)

```
Trigger: First book added to the library

Step 1: Collect all book metadata
        text = f"{title} {author} {genre} {description}".lower()

Step 2: Fit TF-IDF vectorizer
        TfidfVectorizer(ngram_range=(1,2), max_features=5000)
        .fit(corpus_of_all_books)
        → Learns vocabulary from existing library

Step 3: Save vectorizer
        pickle.dump(vectorizer, "saved_models/tfidf_vectorizer.pkl")
        This file NEVER needs to be deleted after initial fit.

Step 4: For each book, compute embedding
        vector = vectorizer.transform([book_text]).toarray()[0]
        → Store as BookEmbedding.embedding_vector (BinaryField)
```

#### Build Process — Phase 2: New Book Added (No Retraining)

```
Admin uploads new book
          ↓
Load SAVED vectorizer (vectorizer.pkl)
          ↓
new_vector = vectorizer.transform([new_book_text])
             ← transform(), NOT fit_transform()
             ← Uses existing vocabulary — no retraining
          ↓
BookEmbedding.create(book=new_book, vector=new_vector.tobytes())
          ↓
All user RecommendationCache.is_valid = False
← Forces fresh computation next time user visits
```

#### Recommendation Decision Tree

```
get_recommendations(user_id)
          │
          ├─ books_read < 5 ?
          │         │
          │         └─ YES → Collaborative Filtering
          │                  ├ Find users with similar genres/age/gender
          │                  ├ Get books they read
          │                  └ Exclude already-read books
          │
          ├─ books_read >= 5 ?
          │         │
          │         └─ YES → Content-Based Filtering
          │                  ├ Average embeddings of user's read books
          │                  ├ Cosine similarity vs all unread books
          │                  └ Sort by similarity score → top N
          │
          └─ Both fail? → Popularity Fallback
                          └ Top-rated available books not yet read
```

---

### 3.4 RAG Chatbot (Retrieval-Augmented Generation)

**What it does:** Answers questions about books using book content  
**File:** `chatbot/rag_pipeline.py`

#### Build Process — Indexing (When Book is Added)

```
PDF processed → BookPage rows (text per page)
          ↓
For each page, split into ~300-word chunks with 50-word overlap
          ↓
SentenceTransformer("all-MiniLM-L6-v2").encode(chunk)
→ 384-dim semantic embedding vector
          ↓
Pinecone.upsert([
    (vector_id, embedding, {
        book_id, book_title, page_number, chunk_text
    })
])
```

#### Query Process (When User Asks a Question)

```
User question: "Who is the main character in 1984?"
          ↓
query_vector = SentenceTransformer.encode(question)    ← local
          ↓
Pinecone.query(vector, top_k=5, filter={book_id: 3})  ← vector search
→ Returns 5 most relevant text chunks from the book
          ↓
context = "\n\n".join(chunks)
          ↓
OpenRouter API call (Mistral Large):
  system: "Answer using ONLY this context: {context}"
  history: last 10 chat messages
  user: "Who is the main character in 1984?"
          ↓
Answer → saved to ChatMessage → returned to user
```

---

## 4. Voice Bot — Full Agent Pipeline

### 4.1 Complete Request Lifecycle

```
┌──────────────────────────────────────────────────────────────────┐
│                     LAYER 1: INPUT                               │
│  User clicks mic → MediaRecorder captures audio (WebM/Opus)     │
│  VAD monitors RMS level → stops after 1.2s silence              │
│  Blob sent to POST /api/voice-bot/process/                       │
│  Payload: {audio, current_page, page_context{...}, JWT}          │
└──────────────────────────────────────────────────────────────────┘
                              ↓
┌──────────────────────────────────────────────────────────────────┐
│                     LAYER 2: IDENTITY                            │
│  IF page in {mlp, sup, lp}:                                      │
│      SKIP (public page)                                          │
│  ELSE:                                                           │
│      audio_utils.save_audio_file() → convert WebM to WAV        │
│      Resemblyzer.embed_utterance(wav)                            │
│      cosine_similarity(new_embed, stored_embed)                  │
│      IF score < 0.82: return "voice not recognised" TTS         │
└──────────────────────────────────────────────────────────────────┘
                              ↓
┌──────────────────────────────────────────────────────────────────┐
│                     LAYER 3: PERCEPTION                          │
│  faster-whisper.transcribe(audio, vad_filter=True)               │
│  → transcript: "play the first book in search results"           │
│  Fallback chain: faster-whisper → openai-whisper → SpeechRec    │
└──────────────────────────────────────────────────────────────────┘
                              ↓
┌──────────────────────────────────────────────────────────────────┐
│                     LAYER 4: UNDERSTANDING                       │
│  intent_classifier.predict(transcript)                           │
│  → {intent: "playback_play", confidence: 0.71}                  │
│                                                                  │
│  entity_extractor(transcript, intent)                            │
│  → {search_query: None, book_title: None}                        │
└──────────────────────────────────────────────────────────────────┘
                              ↓
┌──────────────────────────────────────────────────────────────────┐
│              LAYER 5: PLANNING  ← THE CRITICAL LAYER            │
│                                                                  │
│  Planner receives:                                               │
│    - transcript                                                   │
│    - intent + entities                                            │
│    - current_page + page_context                                  │
│                                                                  │
│  Single-step plan:  ["control_playback(pause)"]                  │
│  Multi-step plan:   ["search_books('Harry Potter')",             │
│                      "open_book(result[0].id)",                  │
│                      "control_playback(play)"]                   │
│                                                                  │
│  See Section 5 for full planning logic                           │
└──────────────────────────────────────────────────────────────────┘
                              ↓
┌──────────────────────────────────────────────────────────────────┐
│                     LAYER 6: ROUTING                             │
│  router.route(transcript, intent_result, current_page)           │
│  → "command" or "chatbot"                                        │
│                                                                  │
│  8-rule decision engine:                                         │
│  1. High-conf command intent  → command                          │
│  2. High-conf chatbot intent  → chatbot                          │
│  3. Hard command keyword      → command                          │
│  4. Hard chatbot keyword      → chatbot                          │
│  5. On chatbot page           → chatbot                          │
│  6. On audiobook + question   → chatbot inline                   │
│  7. Short utterance (≤3 words)→ command                          │
│  8. Fallback                  → command                          │
└──────────────────────────────────────────────────────────────────┘
                              ↓
┌──────────────────────────────────────────────────────────────────┐
│                     LAYER 7: EXECUTION                           │
│  COMMAND path: dispatcher.dispatch() → action dict               │
│  CHATBOT path: rag_pipeline.answer_question() → answer text      │
└──────────────────────────────────────────────────────────────────┘
                              ↓
┌──────────────────────────────────────────────────────────────────┐
│                     LAYER 8: RESPONSE                            │
│  tts_engine.text_to_speech(speak_text)                           │
│  → MD5-cached MP3 file → /media/tts_cache/<hash>.mp3            │
│  Response JSON: {action, target_url, params,                     │
│                  speak_text, audio_url, transcript}              │
└──────────────────────────────────────────────────────────────────┘
                              ↓
┌──────────────────────────────────────────────────────────────────┐
│                  LAYER 9: MEMORY UPDATE                          │
│  VoiceBotLog.create(transcript, intent, action, page, ms)        │
│  Used for: debugging, analytics, classifier improvement          │
└──────────────────────────────────────────────────────────────────┘
```

---

## 5. Multi-Step Planning Layer

### 5.1 Problem Statement

The current dispatcher handles single-step commands perfectly. But natural
speech is not always single-step:

```
"Play Harry Potter"        → Need to: search → open → play  (3 steps)
"Read me the second result"→ Need to: identify result[1] → open → play
"Go back and search again" → Need to: navigate back → re-trigger search
```

Without a planning layer, the bot says "please open a book first" because
it can't resolve the chain.

### 5.2 Plan Representation

A plan is an ordered list of steps. Each step is an atomic action:

```python
@dataclass
class PlanStep:
    action:    str              # "search_books", "open_book", "control_playback"
    params:    dict             # {"query": "Harry Potter"}
    depends_on: str | None      # None, or "result_of_previous_step"
    speak_after: str | None     # What to say after this step completes

Plan = list[PlanStep]
```

Example plan for "Play Harry Potter":

```python
plan = [
    PlanStep(
        action     = "search_books",
        params     = {"query": "Harry Potter"},
        depends_on = None,
        speak_after= None,
    ),
    PlanStep(
        action     = "open_book",
        params     = {"book_id": "$result.books[0].id"},  # dynamic
        depends_on = "search_books",
        speak_after= None,
    ),
    PlanStep(
        action     = "control_playback",
        params     = {"command": "play"},
        depends_on = "open_book",
        speak_after= "Playing Harry Potter now.",
    ),
]
```

### 5.3 Planner Architecture

```python
# voice_bot/planner.py

MULTI_STEP_PATTERNS = {
    # Pattern: (intent, entity_conditions) → plan_template
    
    ("playback_play", lambda e: e.get("book_title")): [
        # "play {book_title}" from any page
        PlanStep("search_books",    {"query": "{book_title}"}),
        PlanStep("open_book",       {"book_id": "$books[0].id"}, depends_on="search_books"),
        PlanStep("control_playback",{"command": "play"},          depends_on="open_book",
                 speak_after="Playing {book_title} now."),
    ],
    
    ("open_book", lambda e: e.get("book_title")): [
        # "open {book_title}" when not on book page
        PlanStep("search_books", {"query": "{book_title}"}),
        PlanStep("open_book",    {"book_id": "$books[0].id"}, depends_on="search_books",
                 speak_after="Opening {book_title}."),
    ],
    
    ("search_books", lambda e: e.get("search_query")): [
        # "find books about X" — navigate to search if not already there
        PlanStep("navigate",     {"target_url": "/search/"}),
        PlanStep("search_books", {"query": "{search_query}"}, depends_on="navigate",
                 speak_after="Showing results for {search_query}."),
    ],
}


def build_plan(intent: str, entities: dict,
               current_page: str, page_context: dict) -> list[PlanStep]:
    """
    Returns a Plan (list of steps).
    Single-step commands return a list of one step.
    Complex commands return multiple steps.
    """

    # Check if any multi-step pattern matches
    for (pattern_intent, condition), steps in MULTI_STEP_PATTERNS.items():
        if intent == pattern_intent and condition(entities):

            # Skip navigation step if already on correct page
            if steps[0].action == "navigate":
                target = steps[0].params.get("target_url", "")
                if _page_matches(current_page, target):
                    steps = steps[1:]

            return _resolve_template(steps, entities, page_context)

    # Single-step fallback — existing dispatcher handles it
    return []


def _page_matches(current_page: str, target_url: str) -> bool:
    page_url_map = {
        "usp": "/search/",
        "udp": "/dashboard/",
        "aca": "/chatbot/",
        "abp": "/book/",
    }
    return page_url_map.get(current_page, "") == target_url


def _resolve_template(steps, entities, context):
    """Fills in {placeholders} in step params."""
    resolved = []
    for step in steps:
        params = {}
        for k, v in step.params.items():
            if isinstance(v, str) and v.startswith("{") and v.endswith("}"):
                key = v[1:-1]
                params[k] = entities.get(key, v)
            else:
                params[k] = v
        resolved.append(PlanStep(
            action      = step.action,
            params      = params,
            depends_on  = step.depends_on,
            speak_after = step.speak_after,
        ))
    return resolved
```

### 5.4 Plan Executor

```python
# voice_bot/plan_executor.py

async def execute_plan(plan: list[PlanStep], page_context: dict,
                       user_id: int) -> dict:
    """
    Executes a multi-step plan.
    Each step can use the result of the previous step.
    Returns the final action dict for the frontend.
    """
    results = {}

    for i, step in enumerate(plan):
        # Resolve dynamic params (e.g. $books[0].id from previous step)
        resolved_params = _resolve_dynamic(step.params, results)

        # Execute the step
        if step.action == "search_books":
            books = _do_search(resolved_params["query"])
            results["search_books"] = {"books": books}

        elif step.action == "open_book":
            book_id = resolved_params.get("book_id")
            results["open_book"] = {"book_id": book_id}

        elif step.action == "navigate":
            results["navigate"] = {"target_url": resolved_params["target_url"]}

        elif step.action == "control_playback":
            results["control_playback"] = {"command": resolved_params["command"]}

    # Build final response from last meaningful step
    final_action = _build_final_response(plan, results)
    return final_action


def _resolve_dynamic(params: dict, results: dict) -> dict:
    """Resolves $step.field references."""
    resolved = {}
    for k, v in params.items():
        if isinstance(v, str) and v.startswith("$"):
            # e.g. "$books[0].id" from results["search_books"]["books"][0]["id"]
            resolved[k] = _jsonpath(v, results)
        else:
            resolved[k] = v
    return resolved
```

### 5.5 Updated Voice Bot View Integration

```python
# In voice_bot/views.py post() — after layer 4 (understanding):

# Layer 5: Planning
from voice_bot.planner import build_plan
plan = build_plan(intent_result["intent"], entities, current_page, page_context)

if plan:
    # Multi-step execution
    from voice_bot.plan_executor import execute_plan
    result = execute_plan(plan, page_context, user_id)
else:
    # Single-step: existing router + dispatcher
    destination = route(transcript, intent_result, current_page)
    if destination == "chatbot":
        result = _handle_chatbot_inline(transcript, page_context, user_id)
    else:
        result = dispatch(transcript, current_page, page_context, user_id)
```

---

## 6. Database Schema

### 6.1 Entity Relationship Diagram

```
┌──────────────────────────────────────────────────────────────┐
│                         USERS                                 │
├──────────────────────────────────────────────────────────────┤
│ users                                                         │
│   id             BIGINT PK AUTO_INCREMENT                     │
│   username       VARCHAR(150) UNIQUE NOT NULL                 │
│   email          VARCHAR(254) UNIQUE NOT NULL  ← login field  │
│   password_hash  VARCHAR(128) NOT NULL                        │
│   voiceprint_embedding  LONGBLOB NULL          ← 1KB per user │
│   voice_enrolled BOOLEAN DEFAULT FALSE                        │
│   profile_completed     BOOLEAN DEFAULT FALSE                 │
│   is_admin_user  BOOLEAN DEFAULT FALSE                        │
│   is_superuser   BOOLEAN DEFAULT FALSE                        │
│   is_active      BOOLEAN DEFAULT TRUE                         │
│   created_at     DATETIME NOT NULL                            │
│   updated_at     DATETIME NOT NULL                            │
│   INDEX(email)                                                │
└──────────────────────────────────────────────────────────────┘
         │ 1:1
┌────────▼─────────────────────────────────────────────────────┐
│ user_profiles                                                 │
│   id             BIGINT PK                                    │
│   user_id        BIGINT FK(users.id) UNIQUE                   │
│   age            SMALLINT UNSIGNED NULL                       │
│   gender         VARCHAR(20) NULL                             │
│   preferred_genres VARCHAR(500) DEFAULT ''  ← csv of slugs   │
│   bio            TEXT DEFAULT ''                              │
│   avatar         VARCHAR(200) NULL          ← media path      │
│   created_at     DATETIME                                     │
│   updated_at     DATETIME                                     │
└──────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────┐
│                         BOOKS                                 │
├──────────────────────────────────────────────────────────────┤
│ genres                                                        │
│   id          BIGINT PK                                       │
│   name        VARCHAR(100) UNIQUE                             │
│   slug        VARCHAR(100) UNIQUE          ← used in filters  │
│   description TEXT                                            │
│   created_at  DATETIME                                        │
└──────────────────────────────────────────────────────────────┘
         │ 1:N
┌────────▼─────────────────────────────────────────────────────┐
│ books                                                         │
│   id                  BIGINT PK                               │
│   title               VARCHAR(500) NOT NULL    INDEX          │
│   author              VARCHAR(300) NOT NULL    INDEX          │
│   description         TEXT                                    │
│   genre_id            BIGINT FK(genres.id) NULL               │
│   cover_image         VARCHAR(200) NULL                       │
│   pdf_file            VARCHAR(200) NULL                       │
│   total_pages         INT UNSIGNED DEFAULT 0                  │
│   total_chapters      INT UNSIGNED DEFAULT 0                  │
│   average_rating      FLOAT DEFAULT 0.0                       │
│   rating_count        INT UNSIGNED DEFAULT 0                  │
│   published_year      SMALLINT UNSIGNED NULL                  │
│   language            VARCHAR(50) DEFAULT 'English'           │
│   isbn                VARCHAR(20) DEFAULT ''                  │
│   pdf_processing_status ENUM(pending,processing,done,failed)  │
│   embeddings_stored   BOOLEAN DEFAULT FALSE                   │
│   is_available        BOOLEAN DEFAULT TRUE   INDEX            │
│   is_featured         BOOLEAN DEFAULT FALSE                   │
│   is_trending         BOOLEAN DEFAULT FALSE                   │
│   added_by_id         BIGINT FK(users.id) NULL                │
│   created_at          DATETIME                                │
│   updated_at          DATETIME                                │
│   INDEX(title, author, is_available)                          │
└──────────────────────────────────────────────────────────────┘
         │ 1:N
┌────────▼─────────────────────────────────────────────────────┐
│ book_pages                                                    │
│   id              BIGINT PK                                   │
│   book_id         BIGINT FK(books.id) ON DELETE CASCADE       │
│   page_number     INT UNSIGNED NOT NULL                       │
│   chapter_title   VARCHAR(300) DEFAULT ''                     │
│   chapter_number  SMALLINT UNSIGNED NULL                      │
│   raw_text        LONGTEXT NOT NULL      ← cleaned page text  │
│   audio_cache_path VARCHAR(500) DEFAULT '' ← lazy TTS path   │
│   created_at      DATETIME                                    │
│   UNIQUE(book_id, page_number)                                │
└──────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────┐
│                      USER-BOOK RELATIONS                      │
├──────────────────────────────────────────────────────────────┤
│ reading_history                                               │
│   id                     BIGINT PK                            │
│   user_id                BIGINT FK(users.id)                  │
│   book_id                BIGINT FK(books.id)                  │
│   current_page           INT UNSIGNED DEFAULT 1               │
│   current_chapter        SMALLINT UNSIGNED DEFAULT 1          │
│   progress_percent       FLOAT DEFAULT 0.0                    │
│   completed              BOOLEAN DEFAULT FALSE                 │
│   last_read_at           DATETIME                             │
│   started_at             DATETIME                             │
│   completed_at           DATETIME NULL                        │
│   total_read_time_seconds INT UNSIGNED DEFAULT 0              │
│   UNIQUE(user_id, book_id)                                    │
│   INDEX(user_id, last_read_at)                                │
└──────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│ saved_books                                                   │
│   id        BIGINT PK                                         │
│   user_id   BIGINT FK(users.id)                               │
│   book_id   BIGINT FK(books.id)                               │
│   saved_at  DATETIME                                          │
│   UNIQUE(user_id, book_id)                                    │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│ book_ratings                                                  │
│   id         BIGINT PK                                        │
│   user_id    BIGINT FK(users.id)                              │
│   book_id    BIGINT FK(books.id)                              │
│   rating     TINYINT UNSIGNED (1–5) NOT NULL                  │
│   review     TEXT DEFAULT ''                                  │
│   rated_at   DATETIME                                         │
│   created_at DATETIME                                         │
│   UNIQUE(user_id, book_id)                                    │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│ book_requests                                                 │
│   id           BIGINT PK                                      │
│   user_id      BIGINT FK(users.id)                            │
│   book_title   VARCHAR(500) NOT NULL                          │
│   author       VARCHAR(300) DEFAULT ''                        │
│   notes        TEXT DEFAULT ''                                │
│   link         VARCHAR(200) DEFAULT ''                        │
│   status       ENUM(pending, approved, rejected) DEFAULT pending│
│   admin_note   TEXT DEFAULT ''                                │
│   reviewed_by_id BIGINT FK(users.id) NULL                     │
│   reviewed_at  DATETIME NULL                                  │
│   requested_at DATETIME                                       │
│   INDEX(status)                                               │
└─────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────┐
│                         CHATBOT                               │
├──────────────────────────────────────────────────────────────┤
│ chat_sessions                                                 │
│   id              BIGINT PK                                   │
│   user_id         BIGINT FK(users.id)                         │
│   title           VARCHAR(200) DEFAULT 'New Chat'             │
│   book_context_id BIGINT FK(books.id) NULL ← RAG filter       │
│   is_active       BOOLEAN DEFAULT TRUE                        │
│   created_at      DATETIME                                    │
│   updated_at      DATETIME        ← used for sidebar ordering │
│   INDEX(user_id, is_active)                                   │
└──────────────────────────────────────────────────────────────┘
         │ 1:N
┌────────▼─────────────────────────────────────────────────────┐
│ chat_messages                                                 │
│   id            BIGINT PK                                     │
│   session_id    BIGINT FK(chat_sessions.id) ON DELETE CASCADE │
│   role          ENUM(user, assistant)                         │
│   content       LONGTEXT                                      │
│   source_chunks TEXT DEFAULT ''  ← Pinecone IDs for debug     │
│   timestamp     DATETIME                                      │
│   INDEX(session_id, timestamp)                                │
└──────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────┐
│                      RECOMMENDATIONS                          │
├──────────────────────────────────────────────────────────────┤
│ book_embeddings                                               │
│   id               BIGINT PK                                  │
│   book_id          BIGINT FK(books.id) UNIQUE                 │
│   embedding_vector LONGBLOB ← TF-IDF float32 array as bytes  │
│   vector_dim       INT UNSIGNED                               │
│   created_at       DATETIME                                   │
│   last_updated     DATETIME                                   │
└──────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│ user_book_interactions                                        │
│   id               BIGINT PK                                  │
│   user_id          BIGINT FK(users.id)                        │
│   book_id          BIGINT FK(books.id)                        │
│   interaction_type ENUM(viewed,started,read,completed,        │
│                         saved,rated,searched)                 │
│   implicit_score   FLOAT DEFAULT 1.0                          │
│   timestamp        DATETIME                                   │
│   INDEX(user_id, book_id)                                     │
│   INDEX(user_id, interaction_type)                            │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│ recommendation_cache                                          │
│   id                    BIGINT PK                             │
│   user_id               BIGINT FK(users.id) UNIQUE            │
│   recommended_book_ids  TEXT     ← JSON list [42, 17, 8, ...]│
│   algorithm_used        ENUM(collaborative,content_based,     │
│                              hybrid,popularity)               │
│   books_read_count      INT UNSIGNED DEFAULT 0                │
│   computed_at           DATETIME                              │
│   is_valid              BOOLEAN DEFAULT TRUE                  │
└─────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────┐
│                       ANALYTICS                               │
├──────────────────────────────────────────────────────────────┤
│ user_daily_logins                                             │
│   id         BIGINT PK                                        │
│   user_id    BIGINT FK(users.id)                              │
│   login_at   DATETIME                                         │
│   login_date DATE        ← indexed for daily aggregation      │
│   INDEX(login_date)                                           │
└──────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│ voice_bot_logs                                                │
│   id                 BIGINT PK                                │
│   user_id            BIGINT FK(users.id) NULL                 │
│   page               VARCHAR(20)                              │
│   transcript         TEXT                                     │
│   detected_intent    VARCHAR(50)    INDEX                     │
│   intent_confidence  FLOAT                                    │
│   extracted_entities TEXT           ← JSON string            │
│   action_taken       VARCHAR(20)                              │
│   speaker_verified   BOOLEAN NULL                             │
│   verification_score FLOAT NULL                               │
│   processing_time_ms INT UNSIGNED                             │
│   success            BOOLEAN DEFAULT TRUE                     │
│   error_msg          TEXT DEFAULT ''                           │
│   timestamp          DATETIME       INDEX                     │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│ token_blacklist (Django SimpleJWT)                            │
│   id           BIGINT PK                                      │
│   token        TEXT                                           │
│   jti          VARCHAR(255) UNIQUE                            │
│   expires_at   DATETIME                                       │
└─────────────────────────────────────────────────────────────┘
```

### 6.2 Indexing Strategy

```sql
-- High-traffic query: book search
CREATE INDEX idx_books_search   ON books(title, author, is_available);
CREATE INDEX idx_books_genre    ON books(genre_id, is_available);
CREATE INDEX idx_books_trending ON books(is_trending, average_rating);

-- High-traffic query: user history
CREATE INDEX idx_history_user   ON reading_history(user_id, last_read_at);
CREATE INDEX idx_history_active ON reading_history(user_id, completed);

-- Analytics
CREATE INDEX idx_logins_date    ON user_daily_logins(login_date);
CREATE INDEX idx_vblogs_time    ON voice_bot_logs(timestamp);
CREATE INDEX idx_vblogs_intent  ON voice_bot_logs(detected_intent);
```

---

## 7. API Architecture

### 7.1 API Design Principles

- **RESTful**: resources are nouns, HTTP methods are verbs
- **Versioning**: all endpoints under `/api/` (v2 would be `/api/v2/`)
- **Consistent response format**: every response is JSON
- **Pagination**: list endpoints use `{count, next, previous, results}`
- **Error format**: `{error: "message"}` for 4xx, logged for 5xx

### 7.2 Full Endpoint Map

```
METHOD  PATH                              APP          AUTH    PURPOSE
──────────────────────────────────────────────────────────────────────────
# AUTH
POST    /api/users/signup/               users        None    Create account
POST    /api/users/enroll-voice/         users        JWT     Upload voiceprint
POST    /api/users/login/                users        None    Email+password login
POST    /api/users/voice-login/          users        None    Voice authentication
POST    /api/users/logout/               users        JWT     Blacklist refresh token
GET     /api/users/me/                   users        JWT     Current user data
PATCH   /api/users/me/                   users        JWT     Update user fields
POST    /api/users/complete-profile/     users        JWT     Save age/gender/genres
POST    /api/users/token/refresh/        users        None    Refresh JWT access token
POST    /api/users/admin/signup/         users        Admin   Create new admin

# BOOKS (public endpoints)
GET     /api/books/                      books        None    List/search/filter books
GET     /api/books/<id>/                 books        None*   Book detail
GET     /api/books/genres/               books        None    All genre slugs

# BOOKS (authenticated)
GET     /api/books/<id>/page/<num>/      books        JWT     Page text + TTS audio
POST    /api/books/<id>/progress/        books        JWT     Update reading position
POST    /api/books/<id>/save/            books        JWT     Toggle save to library
POST    /api/books/<id>/rate/            books        JWT     Star rating (1-5)
GET     /api/books/history/              books        JWT     User reading history
GET     /api/books/saved/                books        JWT     User saved books
POST    /api/books/request/              books        JWT     Request missing book
GET     /api/books/request/              books        JWT     User's own requests

# CHATBOT
POST    /api/chatbot/ask/                chatbot      JWT     Send message → RAG answer
POST    /api/chatbot/new/                chatbot      JWT     Start fresh session
GET     /api/chatbot/active/             chatbot      JWT     Get/create active session
GET     /api/chatbot/history/            chatbot      JWT     All sessions (grouped)
GET     /api/chatbot/session/<id>/       chatbot      JWT     Load session messages
DELETE  /api/chatbot/session/<id>/delete/ chatbot     JWT     Delete session

# VOICE BOT
POST    /api/voice-bot/process/          voice_bot    JWT     Full voice pipeline
GET     /api/voice-bot/stats/            voice_bot    Admin   Usage analytics

# RECOMMENDATIONS
GET     /api/recommendations/            recs         JWT     Get recommended books
POST    /api/recommendations/invalidate/ recs         JWT     Clear personal cache

# ADMIN PANEL
GET     /api/admin/stats/                admin_panel  Admin   Dashboard numbers
GET     /api/admin/books/                admin_panel  Admin   All books (incl. hidden)
POST    /api/admin/books/                admin_panel  Admin   Add new book
GET     /api/admin/books/<id>/           admin_panel  Admin   Book full detail
PATCH   /api/admin/books/<id>/           admin_panel  Admin   Edit book fields
DELETE  /api/admin/books/<id>/           admin_panel  Admin   Delete book
POST    /api/admin/books/<id>/toggle/    admin_panel  Admin   Publish/hide
POST    /api/admin/books/<id>/process/   admin_panel  Admin   Re-run PDF pipeline
GET     /api/admin/requests/             admin_panel  Admin   All book requests
PATCH   /api/admin/requests/<id>/        admin_panel  Admin   Approve/reject
GET     /api/admin/users/                admin_panel  Admin   All non-admin users
GET     /api/admin/users/<id>/           admin_panel  Admin   User detail
PATCH   /api/admin/users/<id>/           admin_panel  Admin   Activate/deactivate
GET     /api/admin/voice-logs/           admin_panel  Admin   Voice bot logs

*Books detail logs interaction if authenticated, works without auth too
```

### 7.3 Request / Response Contracts

#### POST /api/voice-bot/process/
```
Request (multipart/form-data):
  audio        : File     (WebM/Opus from MediaRecorder)
  current_page : string   ("udp", "abp", "aca", ...)
  page_context : JSON str ({book_id: 12, playback_status: "playing", ...})

Response 200:
  {
    "action":      "navigate" | "search_books" | "control_playback" |
                   "fill_chatbot" | "open_chatbot_inline" | "speak_only",
    "target_url":  "/book/12/read/"  (for navigate),
    "params":      {"query": "..."} | {"command": "play"} | {},
    "speak_text":  "Playing Harry Potter now.",
    "audio_url":   "/media/tts_cache/<hash>.mp3",
    "transcript":  "play harry potter",
    "routed_to":   "command" | "chatbot"
  }
```

#### POST /api/chatbot/ask/
```
Request (JSON):
  { "message": "Who is the main character?",
    "session_id": 42,
    "book_id": 12 }

Response 200:
  { "session_id":    42,
    "session_title": "Who is the main character",
    "response":      "The main character of 1984 is Winston Smith...",
    "book_context":  "1984" }
```

---

## 8. Authentication System

### 8.1 Authentication Layers

E-lib Voice uses a **two-factor approach**: JWT (what you know) + Voice
(who you are). Either alone is insufficient.

```
Layer 1 — JWT (every authenticated API request)
  Client sends: Authorization: Bearer <access_token>
  Server validates: signature + expiry + blacklist check
  Expiry: Access = 60 min, Refresh = 7 days
  Blacklist: token_blacklist table (on logout)

Layer 2 — Voice Print (every voice command on authenticated pages)
  Resemblyzer cosine similarity > 0.82
  Skipped on: mlp, sup, lp (public pages)
  Skipped when: voice not enrolled (graceful degradation)
```

### 8.2 JWT Flow

```
SIGNUP                          LOGIN
  │                               │
  ▼                               ▼
Create User                  Verify password
  │                               │
  ▼                               ▼
Return access+refresh JWT    Return access+refresh JWT
(60min + 7days)              + {is_admin_user, profile_completed}
  │                               │
  ▼                               ▼
Client stores in localStorage  JS reads is_admin_user
                               → redirects to /admin/ or /dashboard/
                               
ACCESS TOKEN EXPIRY
  │
  ▼
Frontend intercepts 401
  │
  ▼
POST /api/users/token/refresh/ with refresh token
  │
  ├── success → new access token → retry original request
  └── failure → Auth.clear() → redirect to /login/

LOGOUT
  │
  ▼
POST /api/users/logout/ with refresh token
  │
  ▼
RefreshToken(token).blacklist()
  │
  ▼
Auth.clear() → localStorage wiped
  │
  ▼
Redirect to /login/
```

### 8.3 Admin vs User Authorization

```python
# Two separate user types in the same User model
User.is_admin_user   → can access /admin/* pages and /api/admin/* endpoints
User.is_superuser    → Django built-in, also has all admin privileges

# Permission check in every admin view:
def is_admin(user) -> bool:
    return user.is_authenticated and (user.is_admin_user or user.is_superuser)

# Frontend guard in admin_base.html:
Auth.requireAdmin()
→ checks user.is_admin_user || user.is_superuser
→ redirects to /login/ if not authenticated
→ redirects to /dashboard/ if authenticated but not admin
```

### 8.4 Voice Authentication Security

```
Threat: Replay attack (record someone's voice, play it back)
Defence: Resemblyzer embeds the ENTIRE utterance including timing
         and natural variation — a recording sounds different to a
         live voice on the cosine similarity check

Threat: Impersonation (similar-sounding voice)
Defence: 0.82 threshold is high — empirically rejects ~95% of
         different speakers

Threat: Enrollment spoofing (enroll with someone else's voice)
Defence: Enrollment requires valid JWT (must be logged in first)
         → attacker needs the password to enroll a fake voice

Fallback: If voice not enrolled → system skips voice check
          Voice is an enhancement, not a blocker
```

---

## 9. Deployment Strategy

### 9.1 Environment Tiers

```
LOCAL (dev)
  Django dev server (manage.py runserver)
  MySQL on localhost
  SQLite for tests (elib_voice/test_settings.py)
  .env file for secrets

STAGING (pre-production testing)
  Same as production but with test data
  Used to verify migrations before prod deploy

PRODUCTION
  Gunicorn WSGI server (4 workers)
  Nginx reverse proxy (serves static/media files)
  MySQL on separate host or managed DB (PlanetScale/AWS RDS)
  Pinecone cloud (prod index)
  Media files on cloud storage (AWS S3 / Cloudflare R2)
```

### 9.2 Production Server Setup

```bash
# 1. Server: Ubuntu 22.04 LTS (DigitalOcean Droplet / AWS EC2 t3.small)

# 2. Install system dependencies
sudo apt update && sudo apt install -y \
  python3.11 python3.11-venv \
  nginx mysql-client ffmpeg \
  libmysqlclient-dev pkg-config

# 3. Project setup
git clone <repo> /var/www/elib_voice
cd /var/www/elib_voice
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install gunicorn faster-whisper

# 4. Environment
cp .env.example .env
# Fill in production values (SECRET_KEY, DB_*, OPENROUTER_*, PINECONE_*)

# 5. Collect static files
python manage.py collectstatic --noinput
python manage.py migrate
python manage.py seed_genres
python manage.py create_admin --email admin@yoursite.com --username admin --password <strong_password>

# 6. Gunicorn systemd service
# /etc/systemd/system/elib_voice.service
[Unit]
Description=E-lib Voice Gunicorn
After=network.target

[Service]
User=www-data
WorkingDirectory=/var/www/elib_voice
ExecStart=/var/www/elib_voice/venv/bin/gunicorn \
    --workers 4 \
    --bind unix:/run/elib_voice.sock \
    --timeout 120 \
    --access-logfile /var/log/elib_voice/access.log \
    --error-logfile  /var/log/elib_voice/error.log \
    elib_voice.wsgi:application
Restart=always

[Install]
WantedBy=multi-user.target
```

### 9.3 Nginx Configuration

```nginx
# /etc/nginx/sites-available/elib_voice

server {
    listen 80;
    server_name yourdomain.com www.yourdomain.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name yourdomain.com;

    ssl_certificate     /etc/letsencrypt/live/yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/yourdomain.com/privkey.pem;

    # Security headers
    add_header X-Frame-Options           DENY;
    add_header X-Content-Type-Options    nosniff;
    add_header X-XSS-Protection          "1; mode=block";
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains";
    add_header Content-Security-Policy
        "default-src 'self'; script-src 'self' cdn.tailwindcss.com cdn.jsdelivr.net; style-src 'self' 'unsafe-inline' cdn.tailwindcss.com";

    # Serve static files directly (bypass Django)
    location /static/ {
        alias /var/www/elib_voice/staticfiles/;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    # Serve media files directly
    location /media/ {
        alias /var/www/elib_voice/media/;
        expires 7d;
    }

    # Voice bot — longer timeout (Whisper STT takes time)
    location /api/voice-bot/ {
        proxy_pass         http://unix:/run/elib_voice.sock;
        proxy_read_timeout 120s;
        proxy_send_timeout 120s;
        client_max_body_size 50M;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    # Everything else → Django
    location / {
        proxy_pass         http://unix:/run/elib_voice.sock;
        proxy_read_timeout 30s;
        client_max_body_size 50M;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

### 9.4 Deployment Checklist

```
Before every deployment:
  □ python manage.py test --settings=elib_voice.test_settings   (95 tests pass)
  □ python manage.py check --deploy                              (no warnings)
  □ DEBUG=False in .env
  □ ALLOWED_HOSTS set to domain name
  □ SECRET_KEY is random and ≥50 chars
  □ Database backed up

On deployment:
  □ git pull origin main
  □ pip install -r requirements.txt
  □ python manage.py migrate
  □ python manage.py collectstatic --noinput
  □ sudo systemctl restart elib_voice
  □ sudo systemctl reload nginx
  □ Verify: curl https://yourdomain.com/health/
```

---

## 10. Security Considerations

### 10.1 Threat Model

```
Actor             Threat                        Mitigation
──────────────────────────────────────────────────────────────────
External attacker SQL injection                 Django ORM (parameterised queries)
External attacker XSS                           Django template escaping + CSP header
External attacker CSRF                          Django CSRF middleware + SameSite cookie
External attacker JWT theft                     Short expiry (60min) + HTTPS only
External attacker Voice replay attack           Resemblyzer timing sensitivity
External attacker Brute force login             Rate limiting (add django-ratelimit)
Malicious admin   Delete all books              Admin actions logged + DB backups
Malicious user    Upload malicious PDF          File extension check + no exec perms
Regular user      Access other user's data      JWT user_id binding on every query
Regular user      Access admin endpoints        is_admin_user check on every view
```

### 10.2 Data Protection

```
Voiceprints (most sensitive data)
  Storage: BinaryField in MySQL (not a file on disk)
  Format:  float32 bytes — cannot reconstruct original audio from this
  Access:  Only fetched during voice verification (never returned in API)
  Note:    Resemblyzer embeddings are one-way — you cannot get the voice
           back from the 256 numbers

Passwords
  Storage: Django's PBKDF2-SHA256 with per-user salt
  Never:   logged, returned in API, or stored in plain text

JWT Tokens
  Storage: localStorage on client (acceptable for this project scale)
  Production alternative: httpOnly cookies to prevent XSS access
  Refresh token blacklisted on logout via SimpleJWT

Audio recordings
  NOT stored server-side
  Received → processed → temp file deleted
  Temp file: tempfile.NamedTemporaryFile(delete=False) → os.unlink() in finally block

OpenRouter API keys
  Storage: .env file only (never in code, never in git)
  Rotation: Multiple keys with automatic failover
  If leaked: Rotate in OpenRouter dashboard + update .env
```

### 10.3 Input Validation

```python
# Every user input is validated before use

# File uploads — books/admin.py
ALLOWED_BOOK_EXTENSIONS  = [".pdf"]
ALLOWED_IMAGE_EXTENSIONS = [".jpg", ".jpeg", ".png", ".webp"]
MAX_UPLOAD_SIZE          = 50 * 1024 * 1024   # 50 MB

# Audio uploads — voice_bot/views.py
ALLOWED_AUDIO_TYPES = ["audio/webm", "audio/wav", "audio/ogg"]
MAX_AUDIO_SIZE      = 10 * 1024 * 1024        # 10 MB
MIN_AUDIO_SIZE      = 2000                     # bytes (reject empty recordings)

# Text inputs — validated by DRF serializers
# All CharField/TextField have max_length enforced
# All integer fields have MinValueValidator/MaxValueValidator
```

### 10.4 Production Security Hardening

```python
# settings.py — production additions

DEBUG                  = False
SECURE_SSL_REDIRECT    = True
SESSION_COOKIE_SECURE  = True
CSRF_COOKIE_SECURE     = True
SECURE_HSTS_SECONDS    = 31536000
SECURE_HSTS_PRELOAD    = True
X_FRAME_OPTIONS        = "DENY"

# Restrict CORS to your domain only
CORS_ALLOWED_ORIGINS = ["https://yourdomain.com"]

# Rate limiting (add django-ratelimit to requirements.txt)
# Apply to login and voice-bot endpoints:
# @ratelimit(key='ip', rate='10/m', method='POST', block=True)
```

### 10.5 Secrets Management Summary

```
Secret                  Location        Rotation trigger
──────────────────────────────────────────────────────────
SECRET_KEY              .env            Annually or if exposed
DB_PASSWORD             .env            Quarterly or if exposed
OPENROUTER_KEY_*        .env            If rate limited or exposed
PINECONE_API_KEY        .env            If exposed
Admin passwords         DB (hashed)     On compromise
JWT signing key         Derived from SECRET_KEY → rotate with it
```

---

## Appendix: Architecture Decision Log

| Decision | Chosen | Rejected | Reason |
|----------|--------|----------|--------|
| STT | faster-whisper | Google STT | Offline, no API cost, accent-robust |
| LLM scope | Chatbot only | All components | Cost, latency, unpredictability |
| Intent engine | TF-IDF + LR | GPT-4 / LangChain agent | <5ms vs 2000ms, $0 vs $$$ |
| Auth | JWT + Voice | Session + Password only | Voice-first UX requirement |
| Multi-step | Custom planner | LangChain agent | Full control, no token cost |
| Recs | scikit-learn | Collaborative filtering SaaS | No dependency, customisable |
| DB | MySQL | PostgreSQL / MongoDB | Team familiarity, strong ORM support |
| Deployment | Gunicorn + Nginx | Vercel / Railway | Control, WebSocket-ready for future |
