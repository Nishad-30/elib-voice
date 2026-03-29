# E-lib Voice — Architecture Stress-Test Report
### Role: Senior Architect / Security Engineer / Systems Analyst
### Method: 6-Prompt Adversarial Review
### Verdict: Honest. No sugar-coating.

---

## PROMPT 1 — Schema Stress Test
### 10,000 Daily Active Users Simulation

---

### Step 1: Schema Analysis — Current State

The existing schema has 14 tables. Here is an honest assessment of each.

**SOLID tables (no changes needed):**
```
users               ← clean, indexed on email, binary voiceprint is correct
user_profiles       ← 1:1 with users, lazy-loaded, fine
genres              ← lookup table, low write, high read, perfect
book_ratings        ← UNIQUE(user_id, book_id) prevents duplicates, correct
saved_books         ← same as above
token_blacklist     ← managed by SimpleJWT, not your problem
```

**PROBLEMATIC tables (need attention):**

```
1. book_pages
   Problem: raw_text is LONGTEXT per page.
   A 400-page book = 400 rows × avg 2KB text = 800KB per book.
   At 1,000 books = 800MB in a single table.
   No full-text index defined.
   
   Risk: SELECT WHERE raw_text LIKE '%query%' will TABLE SCAN.
   
   Fix needed:
     ALTER TABLE book_pages ADD FULLTEXT INDEX ft_raw_text(raw_text);
     Or better: move raw_text retrieval to Pinecone entirely.
     MySQL stores it, Pinecone searches it.

2. recommendation_cache
   Problem: recommended_book_ids is a TEXT column storing JSON "[42,17,8]"
   This is denormalized data that requires application-level parsing.
   No expiry enforcement at DB level — is_valid=False is application-enforced.
   
   Risk: If cache invalidation logic has a bug, users get stale recs forever.
   No DB-level TTL exists.
   
   Fix needed:
     ADD COLUMN expires_at DATETIME NOT NULL DEFAULT (NOW() + INTERVAL 24 HOUR);
     ADD INDEX(user_id, expires_at);
     Cron job: DELETE FROM recommendation_cache WHERE expires_at < NOW();

3. user_book_interactions
   Problem: "Multiple interactions per (user, book)" — no UNIQUE constraint.
   At 10k DAU, each user views 5 books/day = 50,000 rows/day.
   30 days = 1.5 million rows. No partition strategy.
   
   Risk: The collaborative filtering query does a full GROUP BY across this table.
   At 1.5M rows, that is a 200ms+ query without proper indexing.
   
   Fix needed:
     PARTITION BY RANGE (YEAR(timestamp)) — yearly partitions
     Composite index: (user_id, interaction_type, timestamp)
     Summarise into daily aggregates — add user_book_interaction_summary table.

4. voice_bot_logs
   Problem: Logs every single voice command. No retention policy.
   At 10k DAU × 10 commands/day = 100,000 rows/day.
   1 year = 36.5 million rows.
   
   Risk: This table becomes the largest table in the DB and slows analytics queries.
   
   Fix needed:
     Partition by month.
     Archive rows older than 90 days to cold storage (CSV export + delete).
     Separate analytics DB or time-series store (InfluxDB/TimescaleDB) for logs.

5. chat_messages
   Problem: content is LONGTEXT. Long conversations can be MBs per session.
   No archive strategy — old sessions stay in hot storage forever.
   
   Fix needed:
     Archive sessions older than 6 months to a separate archive table.
     Keep only recent 3 months in chat_messages for fast queries.
```

---

### Step 2: 10,000 DAU Bottleneck Simulation

```
Simulating peak hour: 2,000 concurrent users, 8:00–9:00 PM

Request type          Volume/hour    Current behavior       Problem?
─────────────────────────────────────────────────────────────────────
GET /api/books/       80,000         DB query every time    YES — no cache
GET /api/recs/        20,000         Full cosine similarity YES — O(n books)
POST /voice-bot/      60,000         Whisper STT per req    YES — CPU bound
GET /book/X/page/Y/   40,000         TTS gen if not cached  SOMETIMES
POST /chatbot/ask/    10,000         OpenRouter API call    YES — external dep
GET /admin/stats/     200            Aggregation query      NO — low volume
```

**Bottleneck #1 — The STT CPU Wall (CRITICAL)**
```
Whisper "base" model: ~2-3 seconds per transcription on CPU.
60,000 voice commands/hour ÷ 3600 seconds = 16.7 requests/second.
One CPU core handles ~0.3 requests/second with Whisper.
You need ~56 CPU cores just for STT at peak.

This is architecturally broken at scale.
Django processes requests synchronously — one Whisper call blocks a worker.
With 4 Gunicorn workers: you handle 1.2 voice requests/second maximum.

Fix (for this project scale — up to ~500 DAU):
  4 workers is fine. Whisper runs on the server CPU.
  
Fix (for production 10k DAU):
  Move STT to a dedicated async queue (Celery + Redis).
  Use faster-whisper with GPU (NVIDIA T4 on GCP = 10× faster).
  Or use a cloud STT API (Google/Deepgram) with rate limiting.
```

**Bottleneck #2 — Book List Has No Cache**
```
GET /api/books/ runs a MySQL query on every request.
At 80,000 requests/hour, the books table is queried constantly for
data that changes maybe once a day (when admin adds a book).

Fix:
  Add Redis cache with 5-minute TTL for the book list.
  
  from django.core.cache import cache
  
  def get(self, request):
      cache_key = f"book_list:{request.query_params}"
      cached    = cache.get(cache_key)
      if cached:
          return Response(cached)
      # ... existing query ...
      cache.set(cache_key, data, timeout=300)
      return Response(data)
  
  Invalidate on book add/edit: cache.delete_pattern("book_list:*")
```

**Bottleneck #3 — Recommendation Cosine Similarity is O(n)**
```
Content-based filtering computes cosine_similarity(user_vector, ALL book vectors).
At 1,000 books: fine (milliseconds).
At 10,000 books: 10,000 numpy dot products per recommendation request.
At 20,000 concurrent users requesting recs: O(20,000 × 10,000) = 200M ops.

Fix:
  The RecommendationCache already mitigates this — it's only recomputed
  when the cache is invalid. This is the correct design.
  
  Additional fix: Use Pinecone for recommendation similarity too.
  Store book embeddings in Pinecone, query top-K similar books directly.
  This reduces O(n) to O(log n) with approximate nearest neighbour search.
```

**Bottleneck #4 — OpenRouter is a Single Point of Failure**
```
All chatbot requests go through OpenRouter. If OpenRouter is down:
  - Chatbot is completely unavailable
  - No fallback exists
  - Users get an error with no explanation

Fix:
  1. Circuit breaker pattern — after 3 consecutive failures, return
     cached responses or a graceful "service unavailable" message
  2. Exponential backoff on retry (already partially done)
  3. Fallback to a smaller local model (llama.cpp with a 7B model)
     for degraded-mode responses
```

**Bottleneck #5 — Write Amplification on Book Add**
```
When admin adds a book, this fires simultaneously:
  1. PDF extraction → creates N BookPage rows (400 rows for 400-page book)
  2. Pinecone upsert → N × chunks vectors (400 × 4 = 1,600 vectors)
  3. TF-IDF embedding → writes BookEmbedding row
  4. Invalidates ALL user recommendation caches
  5. Saves to MySQL with signal + task chain

All of this happens SYNCHRONOUSLY in the same HTTP request.
A 400-page book upload can take 30-60 seconds and block the worker.

Fix:
  Make all post-save processing asynchronous with Celery.
  The HTTP response returns immediately after the book row is saved.
  Background worker handles PDF extraction, embeddings, Pinecone.
```

---

### Step 3: Schema Improvements for Scale

```sql
-- IMPROVEMENT 1: Full-text search on book_pages
ALTER TABLE book_pages ADD FULLTEXT INDEX ft_pages (raw_text, chapter_title);

-- IMPROVEMENT 2: Expiry on recommendation cache
ALTER TABLE recommendation_cache 
  ADD COLUMN expires_at DATETIME 
  GENERATED ALWAYS AS (computed_at + INTERVAL 24 HOUR) STORED;
ALTER TABLE recommendation_cache ADD INDEX (user_id, expires_at);

-- IMPROVEMENT 3: Partition voice_bot_logs by month
ALTER TABLE voice_bot_logs PARTITION BY RANGE (MONTH(timestamp)) (
  PARTITION p_jan VALUES LESS THAN (2),
  PARTITION p_feb VALUES LESS THAN (3),
  -- ... etc
  PARTITION p_future VALUES LESS THAN MAXVALUE
);

-- IMPROVEMENT 4: Interaction summary table to replace raw scans
CREATE TABLE user_interaction_summary (
  id           BIGINT PRIMARY KEY AUTO_INCREMENT,
  user_id      BIGINT NOT NULL,
  book_id      BIGINT NOT NULL,
  view_count   INT UNSIGNED DEFAULT 0,
  read_minutes INT UNSIGNED DEFAULT 0,
  completed    BOOLEAN DEFAULT FALSE,
  last_updated DATE NOT NULL,
  UNIQUE KEY (user_id, book_id),
  INDEX (user_id, last_updated)
);
-- Populated by nightly aggregation job

-- IMPROVEMENT 5: Archive old chat sessions
CREATE TABLE chat_messages_archive LIKE chat_messages;
-- Monthly cron: move sessions older than 3 months here
```

---

## PROMPT 2 — Security Blind Spot Audit

**Stack:** Django REST + MySQL + Pinecone + OpenRouter + JWT + Resemblyzer  
**Deployment:** Gunicorn + Nginx + Ubuntu

---

### Vulnerability 1 — JWT in localStorage (MEDIUM risk)

```
Problem:
  Auth.js stores the JWT access token in localStorage.
  localStorage is accessible to ANY JavaScript running on the page.
  An XSS attack (even a tiny one in any CDN script) can steal the token.
  
  Current CDN dependencies that are XSS attack surface:
    - https://cdn.tailwindcss.com      (loaded on every page)
    - https://cdn.jsdelivr.net/...      (Chart.js on admin page)
  
  If either CDN is compromised → attacker reads localStorage → steals JWT.

Mitigation:
  Short-term (current project): Accept the risk. XSS from trusted CDNs is
  very low probability for a student project.
  
  Production fix: Move tokens to httpOnly SameSite=Strict cookies.
  The browser sends them automatically, JS cannot read them.
  
  # Django setting
  SESSION_COOKIE_HTTPONLY = True
  SESSION_COOKIE_SAMESITE = "Strict"
  CSRF_COOKIE_HTTPONLY    = True
```

### Vulnerability 2 — No Rate Limiting on Voice Endpoint (HIGH risk)

```
Problem:
  POST /api/voice-bot/process/ accepts audio files.
  No rate limiting exists on this endpoint.
  
  Attack: Script sends 1,000 audio files/minute to:
    a) Exhaust Gunicorn workers (all blocked on Whisper)
    b) Consume OpenRouter API credits (if chatbot queries)
    c) Fill disk with temp audio files if cleanup fails
  
  Whisper STT on CPU is expensive. 1,000 fake requests = server down.

Mitigation:
  pip install django-ratelimit
  
  @ratelimit(key='user', rate='20/m', method='POST', block=True)
  def post(self, request):
      ...
  
  Also limit by IP for unauthenticated requests:
  @ratelimit(key='ip', rate='5/m', method='POST', block=True)
  
  Add to Nginx as first line of defence:
  limit_req_zone $binary_remote_addr zone=voicebot:10m rate=10r/m;
  limit_req zone=voicebot burst=5 nodelay;
```

### Vulnerability 3 — Audio Temp File Leak (MEDIUM risk)

```
Problem:
  audio_utils.save_audio_file() saves to tempfile.NamedTemporaryFile.
  If an exception occurs BEFORE the finally: os.unlink() call,
  the file stays on disk permanently.
  
  In _verify_speaker(), there's a try/finally but if the import of
  resemblyzer fails midway through, the temp path may not be set yet.
  
  Accumulated temp files = disk exhaustion = server crash.

Mitigation:
  Use context manager pattern:
  
  import contextlib
  
  @contextlib.contextmanager
  def temp_audio_file(audio_file):
      path = save_audio_file(audio_file)
      try:
          yield path
      finally:
          with contextlib.suppress(FileNotFoundError, OSError):
              os.unlink(path)
  
  # Usage:
  with temp_audio_file(audio_file) as path:
      wav = preprocess_wav(path)
  # File always deleted, even if exception occurs
  
  Also: add a cron job to clean temp files older than 1 hour:
  find /tmp -name "*.wav" -mmin +60 -delete
  find /tmp -name "*.webm" -mmin +60 -delete
```

### Vulnerability 4 — Pinecone API Key Exposure Risk (LOW-MEDIUM)

```
Problem:
  Pinecone API key is in .env. If .env is accidentally committed to git,
  or if the server is compromised, attacker gets:
    - Read access to ALL book embeddings
    - Write access to corrupt the vector index
    - Ability to poison the chatbot's RAG results
  
  Poisoning attack: attacker upserts malicious vectors that cause the
  chatbot to return harmful content when certain questions are asked.

Mitigation:
  1. Namespace all vectors: use pinecone_index.namespace("production")
     This isolates prod data from test data.
  2. Use a separate Pinecone API key with read-only permissions for
     the query path, write key only for the indexing pipeline.
  3. Validate vector dimensions before upsert (reject if wrong shape).
  4. Add .env to .gitignore (already done, verify with: git check-ignore .env)
```

### Vulnerability 5 — Admin Role Escalation (MEDIUM risk)

```
Problem:
  The AdminSignupView allows any existing admin to create new admins.
  There is no audit log of WHO created which admin account.
  
  If a regular user somehow gets an admin JWT (via JWT theft or a bug),
  they could create themselves a permanent admin account.
  
  Also: is_admin_user is checked in Python, not at DB level.
  A bug in one view that skips the check exposes all admin data.

Mitigation:
  1. Log all admin account creations:
     logger.warning(f"Admin {request.user.email} created new admin: {body['email']}")
     Send email notification to all existing admins.
  
  2. Require superuser (not just admin) to create new admins:
     if not request.user.is_superuser:
         return Response({"error": "Only superusers can create admins."}, 403)
  
  3. Add a AdminActionLog model to track every destructive admin action:
     (book delete, user deactivate, request approve/reject)
```

### Vulnerability 6 — No Input Sanitisation on PDF Upload (MEDIUM risk)

```
Problem:
  Admin uploads a PDF. The code opens it with PyMuPDF:
    doc = fitz.open(book.pdf_file.path)
  
  PyMuPDF has had CVEs for malformed PDF parsing.
  A crafted PDF could potentially exploit parser vulnerabilities.
  
  Also: no validation that uploaded file is actually a PDF.
  Django's FileField accepts any content type if the extension matches.

Mitigation:
  1. Validate file magic bytes (not just extension):
     import magic
     file_type = magic.from_buffer(file.read(1024), mime=True)
     if file_type != "application/pdf":
         raise ValidationError("File is not a valid PDF")
  
  2. Scan with ClamAV before processing (for production):
     subprocess.run(["clamscan", "--no-summary", path], check=True)
  
  3. Process PDFs in an isolated subprocess or container to limit
     blast radius if a parser exploit succeeds.
  
  4. Keep PyMuPDF updated:
     pip install --upgrade PyMuPDF
```

### Vulnerability 7 — OpenRouter Key Exhaustion Attack (HIGH risk)

```
Problem:
  Any authenticated user can call the chatbot endpoint.
  Each call costs ~$0.002 in API credits (Mistral Large pricing).
  
  A malicious user writes a script to call /api/chatbot/ask/ in a loop.
  1,000 requests = $2 in OpenRouter credits burned.
  100,000 requests = $200 in credits burned overnight.
  
  There is NO per-user chatbot rate limit.

Mitigation:
  1. Per-user rate limit: 50 chatbot messages per hour max.
  2. Per-session message limit: warn after 30 messages, cap at 50.
  3. Track monthly usage per user in a ChatUsage model.
  4. Set OpenRouter hard spend limits in the OpenRouter dashboard.
  5. Alert when daily spend exceeds threshold.
```

---

## PROMPT 3 — Vendor Lock-In & Migration Audit

### At 100,000 Users — What Becomes Hard to Replace?

---

### Lock-in #1 — Pinecone (HIGH lock-in risk)

```
Current dependency:
  All book embeddings are stored in Pinecone's proprietary format.
  All RAG queries are Pinecone-specific API calls.
  If Pinecone raises prices 10× or shuts down a tier:
    - All chatbot functionality breaks immediately
    - You have no local copy of which chunks map to which vectors
    - Re-indexing everything costs weeks of processing time

Migration challenge:
  Pinecone exports raw vectors, but metadata (book_id, page_no, text)
  would need to be re-associated manually.
  At 1M vectors (1,000 books × 1,000 chunks), that is significant work.

Design to reduce lock-in (implement now):
  1. Always store the source_chunks reference in ChatMessage.
     This means you can reconstruct what was retrieved.
  
  2. Keep BookPage.raw_text in MySQL.
     This is your ground truth — Pinecone is just an index.
     If Pinecone disappears, the _fallback_db_search() already exists.
  
  3. Abstract the vector store behind an interface:
  
     class VectorStore(ABC):
         def upsert(self, vectors): pass
         def query(self, vector, top_k, filter): pass
     
     class PineconeStore(VectorStore): ...
     class ChromaStore(VectorStore): ...  # local alternative
     class QdrantStore(VectorStore): ...  # self-hosted alternative
     
     VECTOR_STORE = PineconeStore()  # swappable in settings.py
  
  Migration path to Chroma (self-hosted, free):
    pip install chromadb
    Takes 1 day to re-index all books locally.
    Zero ongoing cost.
```

### Lock-in #2 — OpenRouter / Mistral (MEDIUM lock-in risk)

```
Current dependency:
  The chatbot makes HTTP calls to OpenRouter's /v1/chat/completions.
  The prompt format is OpenAI-compatible.

Good news: OpenAI-compatible format is a de facto standard.
  Switching to: Groq, Together AI, Ollama, direct Mistral API —
  requires only changing the base_url and api_key. Zero code change.

Migration challenge:
  If you switch to a local model (Ollama + Mistral 7B):
    - Response quality drops noticeably
    - Inference speed depends on your GPU
    - But cost drops to $0

Lock-in risk is LOW because the abstraction already exists in
openrouter_client.py. The interface is clean.
```

### Lock-in #3 — MySQL (LOW lock-in risk)

```
Current dependency:
  Django ORM abstracts all SQL. Switching to PostgreSQL requires:
    pip install psycopg2
    Change ENGINE in settings.py
    Run migrations (Django generates them for you)
  
  Estimated migration effort: 2 hours for a developer.
  
  Data portability: Django's dumpdata/loaddata works across DB engines
  for all standard field types.
  
  Only risk: MySQL-specific fields (LONGBLOB for voiceprints).
  PostgreSQL uses BYTEA instead. Django handles this automatically.
```

### Lock-in #4 — Resemblyzer (MEDIUM lock-in risk)

```
Current dependency:
  All voiceprints are 256-dim float32 arrays from the GE2E model.
  These are model-specific — you cannot use Resemblyzer embeddings
  with a different speaker model.
  
  If Resemblyzer becomes unmaintained (it's already slow to update):
    - New Python versions may break it
    - You cannot compare old embeddings to new model embeddings
    - All users would need to re-enroll
  
  Migration challenge at 100k users:
    100,000 users × forced re-enrollment = massive support burden.

Design to reduce risk:
  Store the model version with each voiceprint:
  
  ALTER TABLE users ADD COLUMN voiceprint_model VARCHAR(50) DEFAULT 'resemblyzer-v1';
  
  This allows you to run old + new model in parallel during migration,
  matching users to the correct verifier until all re-enroll.
```

---

## PROMPT 4 — Cost Explosion Simulation

### Stack: 1 Gunicorn Server + MySQL + Pinecone + OpenRouter + gTTS

---

### At 100 DAU

```
Component         Usage                  Cost
──────────────────────────────────────────────
Server (t3.small) Always on              $15/month
MySQL (local)     ~10MB/day writes       $0 (on same server)
Pinecone (free)   <100k vectors          $0
OpenRouter        100 users × 5 chats × $0.002 = $1/day  → $30/month
gTTS              Cached aggressively    $0
Storage (media/)  ~100MB/month           $0 (local disk)
──────────────────────────────────────────────
TOTAL                                   ~$45/month
```

### At 1,000 DAU

```
Component         Usage                  Cost
──────────────────────────────────────────────
Server (t3.medium)4 CPU, 4GB RAM        $30/month
MySQL (RDS t3.small) Managed DB         $25/month
Pinecone (starter)500k vectors, 5GB     $70/month
OpenRouter        1k × 5 × $0.002       $300/month ← cost driver
gTTS              Cached, minimal       $5/month (bandwidth)
Storage (S3)      ~5GB PDFs + audio     $1.50/month
──────────────────────────────────────────────
TOTAL                                   ~$430/month

COST DRIVER: OpenRouter API calls.
OpenRouter at 1k DAU costs more than all infrastructure combined.
```

### At 10,000 DAU

```
Component         Usage                  Cost
──────────────────────────────────────────────
Server (c5.xlarge)4 CPU, 8GB RAM × 2    $280/month
Load balancer     AWS ALB               $20/month
MySQL (RDS m5.large) 4CPU, 8GB          $140/month
Redis (t3.small)  Cache layer           $30/month
Pinecone (standard)5M vectors           $700/month ← explodes here
OpenRouter        10k × 5 × $0.002      $3,000/month ← dominant cost
Storage (S3)      ~50GB                 $15/month
CDN (CloudFront)  Static assets         $20/month
──────────────────────────────────────────────
TOTAL                                   ~$4,200/month ($50,400/year)

OpenRouter is 71% of the total cost.
Pinecone is 17%.
Everything else is 12%.
```

### Cost Explosion Risks

```
Risk #1 — Chatbot abuse
  If 1% of users send 500 messages/day (power users or bots):
  100 users × 500 messages × $0.002 = $100/day extra → $3,000/month spike
  
  Mitigation: Hard cap 100 chatbot messages/user/day.
  Add ChatUsage model, check before every /api/chatbot/ask/ call.

Risk #2 — Pinecone vector count
  Each book = ~1,000 chunks = 1,000 vectors.
  1,000 books × 1,000 vectors = 1M vectors → Pinecone Standard plan ($70/month)
  10,000 books = 10M vectors → Pinecone Enterprise ($700+/month)
  
  Mitigation: Self-host Qdrant (free) at >5,000 books.
  One-time migration, then $0 ongoing for the vector store.

Risk #3 — TTS audio regeneration
  gTTS is free but has rate limits (Google-backed, unofficial).
  At 10k DAU with 100 TTS calls/user/day = 1M TTS calls/day.
  Google will block the IP address.
  
  Mitigation (already partially in place):
  The MD5 cache means the SAME text is only generated once ever.
  But novel TTS (unique bot responses) still hits gTTS.
  
  Production fix: Switch to Coqui TTS (free, self-hosted, better quality).
  One-time setup, then $0 per call.

Risk #4 — Whisper STT processing cost
  At 10k DAU, with 4 Gunicorn workers and synchronous Whisper:
  System is CPU-saturated. Upgrade path = more servers = more cost.
  
  Mitigation: 
  Async STT queue (Celery + Redis) allows horizontal scaling.
  STT workers are separate from web workers.
  Scale STT workers independently based on queue depth.
```

### Cost Optimisation Priority Order

```
Priority 1 — IMPLEMENT NOW (free savings):
  ✓ Cache book list in Redis (eliminates 80k DB queries/hour at 10k DAU)
  ✓ Cap chatbot messages per user per day
  ✓ Aggressive TTS caching (already done with MD5)

Priority 2 — At 500+ DAU:
  ✓ Switch Pinecone to self-hosted Qdrant
    Saves $70-700/month depending on book count

Priority 3 — At 2,000+ DAU:
  ✓ Switch gTTS to Coqui TTS (self-hosted)
    Eliminates rate-limit risk, saves bandwidth

Priority 4 — At 5,000+ DAU:
  ✓ Move STT to dedicated async workers with Celery
  ✓ Consider switching chatbot to a smaller local model (Mistral 7B via Ollama)
    at $0/call vs $0.002/call
    Saves ~$2,500/month at 10k DAU but quality drops
```

---

## PROMPT 5 — Failure Mode Simulation

### Sudden Traffic Spike: 100 concurrent to 2,000 concurrent in 60 seconds

---

### What Fails First: The Voice Bot

```
Timeline of a traffic spike:

T+0s:   Normal load. 4 Gunicorn workers handling requests.
T+1s:   Traffic spikes. 100 voice requests arrive simultaneously.
T+2s:   All 4 Gunicorn workers are blocked — each running Whisper STT.
         Whisper takes 2-3 seconds per audio file.
T+3s:   New requests queue up. Django request queue fills.
T+5s:   Queue limit reached. Nginx returns 502 Bad Gateway to users.
T+8s:   Whisper finishes batch. Workers free for 0.1 seconds.
T+9s:   Next batch of queued requests fills workers again.

Result: The site appears DOWN to all users, even those trying to
        just browse books (non-voice requests are also queued).
```

### What Slows Down Second: MySQL Connection Pool

```
Django default: 1 DB connection per Gunicorn worker (persistent).
4 workers = 4 connections. Fine normally.

Under spike:
  Each request opens transactions. Long-running Whisper + DB ops
  hold connections open. MySQL's default max_connections = 151.
  
  If you scale to 20 Gunicorn workers to handle voice load:
  20 workers × potential connection overhead = connection exhaustion.
  
  Symptom: "Too many connections" MySQL error.
  All API calls fail, including non-voice ones.
  
  Fix:
    pip install django-db-connection-pool
    # Or use pgBouncer equivalent for MySQL: ProxySQL
    # This pools connections so 100 Django workers share 20 DB connections
```

### What Data Becomes Inconsistent: Recommendation Cache

```
Scenario: Admin adds 5 books during a traffic spike.
  
  Each book addition triggers:
    RecommendationCache.objects.all().update(is_valid=False)
  
  This is a full-table UPDATE during peak load.
  Under spike, this UPDATE acquires a table-level lock in MySQL.
  
  Result: All SELECT queries on recommendation_cache are blocked
          for the duration of the UPDATE.
  
  If 2,000 users hit /api/recommendations/ simultaneously and the
  table is locked: they all wait. Then they all retry. Load spike
  becomes a thundering herd on the DB.
  
  Fix: Use Redis for cache invalidation instead of MySQL UPDATE.
    cache.delete_pattern("rec_cache:*")
    
    # On recommendation request:
    cache_key = f"rec_cache:{user_id}"
    result = cache.get(cache_key)
    if not result:
        result = compute_recommendations(user_id)
        cache.set(cache_key, result, timeout=86400)
```

### What Monitoring Must Exist

```
Metric                        Alert threshold      Tool
──────────────────────────────────────────────────────────────────
Gunicorn worker queue depth   > 10 requests        Prometheus + Grafana
Whisper processing time       > 5 seconds          Custom middleware log
MySQL connection count        > 80% of max_conn     MySQL slow query log
OpenRouter API latency        > 3 seconds           requests timeout log
Pinecone query latency        > 500ms              Pinecone console
Disk usage (media/ + tmp/)    > 80%                df -h cron alert
Error rate (5xx responses)    > 1%                 Nginx error log
TTS cache miss rate           > 50%                Custom counter
Voice bot success rate        < 90%                VoiceBotLog queries
```

### Architectural Safeguards to Add

```
Safeguard 1 — Circuit Breaker for STT
  If Whisper fails 3 times in a row → return SpeechRecognition fallback.
  If SpeechRecognition fails → return "Please try again" with TTS.
  Never let a single failing component cascade to a 500 error.

Safeguard 2 — Request Timeout Enforcement
  All voice bot requests must complete in < 15 seconds.
  If STT + intent + dispatch > 15s → return timeout response.
  
  import signal
  signal.alarm(15)  # SIGALRM after 15 seconds

Safeguard 3 — Graceful Degradation Mode
  If DB connection fails: return cached book list from Redis.
  If Pinecone fails: use _fallback_db_search() (already implemented).
  If OpenRouter fails: return "AI service temporarily unavailable".
  If Whisper fails: fall through to SpeechRecognition (already implemented).
  
  The system should NEVER return a raw 500 to the user.
  Every failure path should have a user-friendly fallback message via TTS.

Safeguard 4 — Health Check Endpoint
  GET /health/ currently returns {"status": "ok"}.
  This is not enough. A real health check must verify:
  
  {
    "status": "ok" | "degraded" | "down",
    "db": "connected" | "error",
    "pinecone": "connected" | "error",
    "stt_model": "loaded" | "not_loaded",
    "disk_usage_pct": 45,
    "worker_queue_depth": 2
  }
  
  Load balancers use this to remove unhealthy instances.
```

---

## PROMPT 6 — Completion vs Stability Check

### Does E-lib Voice Optimise for Feature Completion or Long-Term Stability?

**Honest verdict: 70% feature completion, 30% stability.**

---

### Hidden Technical Debt (Be Ready to Address in Viva)

```
Debt #1 — Synchronous Everything
  Severity: HIGH
  
  The entire voice bot pipeline runs synchronously inside a Django view.
  speaker_verify + STT + intent + dispatch + TTS all happen in one HTTP request.
  This works fine for a demo. It breaks at 50+ concurrent voice users.
  
  The fix (Celery + Redis) is not implemented.
  For your project, document this as "known scalability limitation"
  and explain what the fix would be.

Debt #2 — No Redis
  Severity: MEDIUM
  
  Every book list request hits MySQL.
  Every recommendation request hits MySQL.
  Every TTS audio file check hits the filesystem.
  
  Redis is not installed or configured.
  Adding it later requires changing multiple views.
  
  For the project: fine.
  For production: Redis is day 1, not an afterthought.

Debt #3 — Multi-Step Planner Not Implemented in Code
  Severity: MEDIUM (for the project's stated goals)
  
  The architecture document describes a multi-step planning layer
  with PlanStep, build_plan(), and execute_plan().
  
  This is NOT in the actual code. Only single-step dispatch exists.
  
  Viva question: "What happens if I say 'play Harry Potter'?"
  Current answer: "The bot says 'please open a book first.'"
  Expected answer: "It searches, finds, opens, and plays."
  
  For the project: document it as Phase 2 feature.

Debt #4 — TTS is gTTS (Google-backed, unofficial API)
  Severity: LOW-MEDIUM
  
  gTTS calls Google Translate's TTS endpoint internally.
  This is an unofficial, undocumented API.
  Google has no SLA for it. It can break or get rate-limited anytime.
  
  For the project: fine. Clearly note it as a dev dependency.
  Production fix: Coqui TTS (MIT license, self-hosted, no rate limits).

Debt #5 — Intent Classifier Training Data Is Hardcoded
  Severity: LOW
  
  TRAINING_DATA is a Python list in intent_classifier.py.
  Adding new intents requires editing source code and redeploying.
  There is no admin interface to add training examples.
  
  Future improvement: Store training data in MySQL, allow admin to
  label misclassified transcripts directly from the voice bot logs page.
  (The VoiceBotLog table already stores all transcripts — foundation is there.)

Debt #6 — No Background Job System
  Severity: HIGH for production, LOW for project demo
  
  PDF processing, Pinecone embedding, and recommendation cache building
  all run synchronously on book upload. A 500-page PDF can block
  the HTTP request for 60+ seconds.
  
  The books/tasks.py file exists but has no async execution.
  "Can be moved to Celery task queue later" is in a comment.
  That comment needs to become code before production.
```

### Unscalable Shortcuts

```
Shortcut                      What Breaks At Scale
────────────────────────────────────────────────────────────────────
Single Gunicorn server        > 50 concurrent voice users
No Redis cache                > 1,000 book list requests/minute
gTTS unofficial API           > ~500 TTS calls/hour (rate limited)
Synchronous Whisper           > 4 concurrent voice commands
preferred_genres as CSV str   Querying users by genre becomes slow
Pinecone without namespaces   Test + prod data mixed in same index
No DB connection pooling      > 20 Gunicorn workers
Log everything forever        voice_bot_logs > 1M rows (slow analytics)
```

### Poor Separation of Concerns

```
Issue 1:
  books/views.py originally contained admin logic (AdminBookListView etc.)
  This was fixed by creating admin_panel/. Correct.

Issue 2:
  The voice bot pipeline in views.py is 150 lines in a single POST method.
  Each "layer" (verify, transcribe, classify, route, dispatch, TTS) should
  be its own class with a clear interface.
  
  Current:   one_big_post_method()
  Better:    pipeline = [VerifyLayer, STTLayer, ClassifyLayer, RouteLayer, ExecuteLayer]
             for layer in pipeline:
                 result = layer.process(result)

Issue 3:
  Audio conversion logic (audio_utils.py) is correct separation.
  But it's in voice_bot/ — it could be needed by users/ for enrollment too.
  Should be at the top level: ai_models/audio_utils.py
```

---

## 🏁 Final Verdict

```
WHAT WORKS WELL:
  ✓ Clean app separation (7 focused Django apps)
  ✓ Graceful STT fallback chain
  ✓ OpenRouter key rotation
  ✓ Pinecone + MySQL fallback for chatbot
  ✓ 95 tests written and passing
  ✓ Admin panel is a proper Django app, not bolted-on HTML
  ✓ JWT blacklisting on logout
  ✓ Recommendation cache invalidation strategy
  ✓ Audio format conversion layer

WHAT NEEDS FIXING BEFORE VIVA:
  □ Implement multi-step planner (Prompts 5 in architecture doc)
    "Play Harry Potter" must work end to end
  □ Add per-user chatbot rate limiting
    (100 messages/day cap — 20 minutes of work)
  □ Add context manager to audio temp file cleanup
    (30 minutes of work)
  □ Add voiceprint_model version column to users table
    (one migration, 10 minutes)
  □ Health check endpoint must verify DB, Pinecone, STT, disk
    (1 hour of work)

WHAT TO DOCUMENT AS KNOWN LIMITATIONS:
  → Synchronous voice pipeline (scales to ~50 concurrent users)
  → No Redis cache (book list hits DB every time)
  → gTTS unofficial API (will be replaced with Coqui TTS in production)
  → No Celery background tasks (PDF processing blocks on upload)

ARCHITECTURE SCORE (honest):
  Schema design:          7/10  (functional, needs partitioning + full-text index)
  API design:             9/10  (clean, consistent, well-documented)
  Authentication:         8/10  (JWT + voice is strong; localStorage is the weak point)
  Scalability:            5/10  (synchronous pipeline is the ceiling)
  Security:               7/10  (good basics; rate limiting and key management gaps)
  Deployment readiness:   8/10  (Gunicorn + Nginx config is production-grade)
  Code quality:           8/10  (good separation, some debt in voice pipeline)

  OVERALL: 7.4/10
  Strong for a BE final-year project.
  Honest about limitations.
  Built on correct principles, with known paths to fix each weakness.
```

