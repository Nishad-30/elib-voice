<![CDATA[<div align="center">

# 📚 E-lib Voice

### AI-Powered Digital Library with Voice Control, RAG Chatbot & Smart Recommendations

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![Django](https://img.shields.io/badge/Django-5.x-092E20?style=for-the-badge&logo=django&logoColor=white)](https://djangoproject.com)
[![MySQL](https://img.shields.io/badge/MySQL-8.0-4479A1?style=for-the-badge&logo=mysql&logoColor=white)](https://mysql.com)
[![Pinecone](https://img.shields.io/badge/Pinecone-Vector_DB-000000?style=for-the-badge)](https://pinecone.io)
[![License](https://img.shields.io/badge/License-MIT-green?style=for-the-badge)](LICENSE)

---

**E-lib Voice** is a full-stack digital library platform that lets users browse, read, and listen to books — all controllable by voice. It features a **RAG-powered AI chatbot** for deep literary analysis, **voice biometric authentication**, **intelligent book recommendations**, and a complete **admin management panel**.

</div>

---

## ✨ Key Features

| Feature | Description |
|---|---|
| 🎙️ **Voice Bot** | Full voice pipeline — speak to navigate, search, control playback, and ask questions |
| 🔐 **Speaker Verification** | Biometric voice authentication using Resemblyzer (256-dim voiceprint embeddings) |
| 🤖 **RAG Chatbot** | Retrieval-Augmented Generation chatbot for deep literary analysis (Pinecone + OpenRouter) |
| 📖 **Audiobook Player** | PDF-to-text extraction with page-by-page TTS playback (gTTS) |
| 🎯 **Smart Recommendations** | Hybrid engine — Collaborative Filtering + Content-Based Filtering (TF-IDF cosine similarity) |
| 🔍 **Book Search** | Full-text search across title, author, genre, and description |
| 🛡️ **Admin Panel** | Complete book management, user management, request approvals, and voice bot analytics |
| 🔇 **Noise Suppression** | Spectral gating (noisereduce) with scipy high-pass filter fallback |

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        Frontend (HTML/CSS/JS)                   │
│   Landing • Signup • Login • Dashboard • Search • Audiobook     │
│   Chatbot • Recommendations • Book Details • Admin Panel        │
└────────────────────────────┬────────────────────────────────────┘
                             │  REST API (JWT Auth)
┌────────────────────────────▼────────────────────────────────────┐
│                     Django REST Framework                       │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────────────────┐ │
│  │  users   │ │  books   │ │ chatbot  │ │    voice_bot       │ │
│  │  ──────  │ │  ──────  │ │  ──────  │ │    ─────────       │ │
│  │ Auth     │ │ CRUD     │ │ RAG      │ │ STT (Whisper)      │ │
│  │ JWT      │ │ PDF proc │ │ Sessions │ │ Speaker Verify     │ │
│  │ Profiles │ │ Ratings  │ │ History  │ │ Intent Classifier  │ │
│  │ Voice ID │ │ Requests │ │          │ │ Smart Router       │ │
│  └──────────┘ └──────────┘ └──────────┘ │ Noise Suppression  │ │
│  ┌────────────────────┐ ┌──────────────┐│ Multi-Step Planner │ │
│  │  recommendations   │ │ admin_panel  │└────────────────────┘ │
│  │  ───────────────   │ │ ───────────  │                       │
│  │ Collaborative      │ │ Dashboard    │ ┌──────────────────┐  │
│  │ Content-Based      │ │ Book Mgmt    │ │   ai_models      │  │
│  │ Popularity FB      │ │ User Mgmt    │ │   ─────────      │  │
│  │ Caching            │ │ Voice Logs   │ │ Intent Classifier│  │
│  └────────────────────┘ └──────────────┘ │ TTS Engine       │  │
│                                          │ PDF Processor    │  │
│                                          │ OpenRouter Client│  │
│                                          │ Recommendation   │  │
│                                          └──────────────────┘  │
└────────────────────────────┬────────────────────────────────────┘
              ┌──────────────┼──────────────┐
              ▼              ▼              ▼
         ┌─────────┐  ┌──────────┐  ┌────────────┐
         │  MySQL   │  │ Pinecone │  │ OpenRouter │
         │ (RDBMS)  │  │(Vectors) │  │  (LLM API) │
         └─────────┘  └──────────┘  └────────────┘
```

---

## 🔊 Voice Bot Pipeline

The voice bot processes spoken commands through a **6-stage pipeline**:

```
Audio Input
    │
    ▼
┌──────────────────────┐
│ 1. Noise Suppression │  ← noisereduce / scipy HPF / passthrough
└──────────┬───────────┘
           ▼
┌──────────────────────┐
│ 2. Speaker Verify    │  ← Resemblyzer cosine similarity (threshold: 0.65)
└──────────┬───────────┘
           ▼
┌──────────────────────┐
│ 3. Speech-to-Text    │  ← faster-whisper > openai-whisper > SpeechRecognition
└──────────┬───────────┘
           ▼
┌──────────────────────┐
│ 4. Intent Classify   │  ← Rule-based → Context-aware → ML Ensemble
│                      │    (TF-IDF + LR + SVM + NB voting)
└──────────┬───────────┘
           ▼
┌──────────────────────┐
│ 5. Route & Dispatch  │  ← Multi-step planner OR single command / chatbot
└──────────┬───────────┘
           ▼
┌──────────────────────┐
│ 6. TTS Response      │  ← gTTS text-to-speech
└──────────────────────┘
```

### Supported Voice Commands

| Category | Example Commands |
|---|---|
| **Navigation** | "Go to dashboard", "Open search", "Take me to chatbot" |
| **Book Search** | "Find books about machine learning", "Search for Harry Potter" |
| **Playback** | "Play", "Pause", "Next page", "Previous page", "Go to page 12" |
| **Book Actions** | "Open this book", "Save this book", "Tell me about this book" |
| **Chatbot Queries** | "Who is the main character?", "Summarize chapter 3", "Explain the theme" |
| **Account** | "Log me out", "Sign out" |

---

## 🤖 AI / ML Components

### 1. Intent Classifier (`ai_models/intent_classifier.py`)
- **Architecture**: Ensemble of Logistic Regression + LinearSVC + ComplementNB (VotingClassifier)
- **Features**: Word TF-IDF (1-3 grams) + Character TF-IDF (3-5 grams) via FeatureUnion
- **Calibration**: CalibratedClassifierCV for reliable probability scores
- **Data Augmentation**: Synonym swaps to multiply training examples
- **Unknown Detection**: Confidence threshold (0.45) to abstain on ambiguous inputs
- **3-Layer Prediction**: Rule-based → Page-context → ML model

### 2. RAG Chatbot (`chatbot/rag_pipeline.py`)
- **Embedding Model**: `all-MiniLM-L6-v2` (384-dimensional, runs locally)
- **Vector Store**: Pinecone (cosine similarity, top-8 retrieval)
- **LLM**: OpenRouter API with key rotation & model fallback chain
- **Fallback**: MySQL full-text search when Pinecone is unavailable

### 3. Recommendation Engine (`ai_models/recommendation_engine.py`)
- **< 5 books read** → Collaborative Filtering (similar users by genre preference)
- **≥ 5 books read** → Content-Based Filtering (TF-IDF cosine similarity on book metadata)
- **Fallback** → Popularity-based (top-rated books the user hasn't read)
- **Caching**: Results cached per user, invalidated on new interactions or new books

### 4. Speaker Verification (`voice_bot/views.py`)
- **Model**: Resemblyzer voice encoder (256-dim embeddings)
- **Matching**: Cosine similarity with threshold ≥ 0.65
- **Enrollment**: During signup, user records voiceprint

### 5. Noise Suppression (`voice_bot/noise_suppression.py`)
- **Primary**: Spectral gating via `noisereduce` (non-stationary noise, 75% reduction)
- **Fallback**: Butterworth high-pass filter at 100Hz via `scipy`
- **Last resort**: Raw audio passthrough

---

## 🗂️ Project Structure

```
elib_voice/
├── elib_voice/              # Django project config
│   ├── settings.py          # All configurations (DB, JWT, APIs, CORS)
│   ├── urls.py              # Root URL routing + health check
│   ├── wsgi.py              # WSGI entry point
│   └── asgi.py              # ASGI entry point
│
├── users/                   # User management app
│   ├── models.py            # User (custom), UserProfile, UserDailyLogin
│   ├── views.py             # Auth (signup, login, JWT), profile, voiceprint
│   ├── serializers.py       # DRF serializers
│   └── urls.py              # /api/users/
│
├── books/                   # Book management app
│   ├── models.py            # Book, BookPage, Genre, ReadingHistory, SavedBook,
│   │                        #   BookRequest, BookRating
│   ├── views.py             # CRUD, search, reading progress, ratings
│   ├── signals.py           # Auto-update average rating on new BookRating
│   ├── tasks.py             # PDF processing + embedding pipeline (post-upload)
│   └── urls.py              # /api/books/
│
├── voice_bot/               # Voice bot app
│   ├── views.py             # Main ProcessVoiceView (6-stage pipeline)
│   ├── dispatcher.py        # Command execution (navigate, search, playback, etc.)
│   ├── router.py            # Smart routing — command vs chatbot
│   ├── planner.py           # Multi-step plan builder & executor
│   ├── noise_suppression.py # Audio noise reduction pipeline
│   ├── audio_utils.py       # Audio file handling, format conversion
│   ├── models.py            # VoiceBotLog (analytics)
│   └── urls.py              # /api/voice-bot/
│
├── chatbot/                 # AI chatbot app
│   ├── rag_pipeline.py      # Pinecone retrieval + OpenRouter generation
│   ├── session_manager.py   # Chat sessions, history, book context detection
│   ├── views.py             # Chat API, session management
│   ├── models.py            # ChatSession, ChatMessage
│   └── urls.py              # /api/chatbot/
│
├── recommendations/         # Recommendation engine app
│   ├── models.py            # BookEmbedding, UserBookInteraction,
│   │                        #   RecommendationCache
│   ├── views.py             # Get/refresh recommendations
│   └── urls.py              # /api/recommendations/
│
├── admin_panel/             # Admin management app
│   ├── views.py             # Dashboard stats, book CRUD, user management,
│   │                        #   request approval, voice bot analytics
│   └── urls.py              # /api/admin/
│
├── ai_models/               # Shared AI/ML modules
│   ├── intent_classifier.py # TF-IDF ensemble intent classifier
│   ├── openrouter_client.py # OpenRouter API with key rotation & fallback
│   ├── tts_engine.py        # gTTS text-to-speech with caching
│   ├── pdf_processor.py     # PyMuPDF page extraction
│   ├── recommendation_engine.py  # Hybrid recommendation algorithm
│   └── saved_models/        # Persisted ML model files (.pkl)
│
├── frontend/                # Frontend assets
│   ├── templates/           # 21 Django HTML templates
│   │   ├── mlp.html         # Landing page
│   │   ├── sup.html         # Signup (with voice enrollment)
│   │   ├── lp.html          # Login
│   │   ├── udp.html         # User dashboard
│   │   ├── usp.html         # Search page
│   │   ├── ubdp.html        # Book details page
│   │   ├── abp.html         # Audiobook player
│   │   ├── aca.html         # AI chatbot assistant
│   │   ├── ubr.html         # Recommendations page
│   │   ├── brp.html         # Book request page
│   │   ├── adp.html         # Admin dashboard
│   │   ├── abap.html        # Admin book management
│   │   └── ...              # Admin users, requests, voice logs, etc.
│   └── static/              # CSS, JS, images, fonts
│
├── media/                   # User uploads (covers, PDFs, avatars, audio cache)
├── logs/                    # Application logs
├── .env                     # Environment variables (not committed)
└── .gitignore
```

---

## 🚀 Getting Started

### Prerequisites

- **Python** 3.10+
- **MySQL** 8.0+
- **pip** (Python package manager)
- A [Pinecone](https://pinecone.io) account (free tier works)
- [OpenRouter](https://openrouter.ai) API key(s) (free models available)

### 1. Clone the Repository

```bash
git clone https://github.com/<your-username>/elib-voice.git
cd elib-voice
```

### 2. Create a Virtual Environment

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# macOS/Linux
source venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install django djangorestframework djangorestframework-simplejwt django-cors-headers
pip install mysqlclient python-dotenv
pip install pillow PyMuPDF gtts

# AI/ML
pip install scikit-learn numpy scipy sentence-transformers
pip install pinecone-client

# Voice (install one STT backend)
pip install faster-whisper          # Recommended (fastest, CPU int8)
# OR: pip install openai-whisper
# OR: pip install SpeechRecognition

# Speaker verification
pip install resemblyzer

# Noise suppression (optional, recommended)
pip install noisereduce soundfile
```

### 4. Configure Environment Variables

Create a `.env` file in the project root:

```env
# Django
SECRET_KEY=your-secret-key-here
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

# Database (MySQL)
DB_NAME=elib_voice_db
DB_USER=root
DB_PASSWORD=your_mysql_password
DB_HOST=localhost
DB_PORT=3306

# OpenRouter API Keys (for Chatbot)
OPENROUTER_KEY_1=sk-or-v1-your-key-here

# Pinecone (Vector DB for RAG)
PINECONE_API_KEY=your-pinecone-api-key
PINECONE_ENV=us-east-1
PINECONE_INDEX_NAME=elib-voice-index

# JWT
JWT_ACCESS_TOKEN_LIFETIME_MINUTES=60
JWT_REFRESH_TOKEN_LIFETIME_DAYS=7
```

### 5. Set Up the Database

```bash
# Create MySQL database
mysql -u root -p -e "CREATE DATABASE elib_voice_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"

# Run migrations
python manage.py makemigrations
python manage.py migrate

# Create superuser
python manage.py createsuperuser
```

### 6. Set Up Pinecone Index

```bash
# Create/recreate Pinecone index with correct dimensions (384)
python manage.py recreate_pinecone_index
```

### 7. Run the Server

```bash
python manage.py runserver
```

Visit [http://localhost:8000](http://localhost:8000) to see the landing page.

---

## 📡 API Endpoints

### Authentication (`/api/users/`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/users/signup/` | Register new user |
| POST | `/api/users/login/` | Login (returns JWT tokens) |
| POST | `/api/users/token/refresh/` | Refresh access token |
| GET | `/api/users/profile/` | Get user profile |
| PUT | `/api/users/profile/setup/` | Complete profile setup |
| POST | `/api/users/voiceprint/enroll/` | Enroll voiceprint |

### Books (`/api/books/`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/books/` | List all books (paginated) |
| GET | `/api/books/<id>/` | Book details |
| GET | `/api/books/search/?q=` | Search books |
| GET | `/api/books/<id>/pages/` | Get book pages (text) |
| POST | `/api/books/<id>/rate/` | Rate a book (1-5) |
| POST | `/api/books/<id>/save/` | Save book to library |
| POST | `/api/books/request/` | Request a new book |
| PUT | `/api/books/<id>/progress/` | Update reading progress |

### Voice Bot (`/api/voice-bot/`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/voice-bot/process/` | Process voice command (multipart audio) |
| GET | `/api/voice-bot/stats/` | Voice bot analytics (admin only) |

### Chatbot (`/api/chatbot/`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/chatbot/ask/` | Send message to RAG chatbot |
| GET | `/api/chatbot/sessions/` | List chat sessions |
| GET | `/api/chatbot/sessions/<id>/` | Get session messages |
| POST | `/api/chatbot/sessions/new/` | Create new chat session |

### Recommendations (`/api/recommendations/`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/recommendations/` | Get personalized recommendations |
| POST | `/api/recommendations/refresh/` | Force recompute recommendations |

### Admin (`/api/admin/`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/admin/dashboard/` | Dashboard stats |
| POST | `/api/admin/books/` | Upload new book (PDF + cover) |
| PUT | `/api/admin/books/<id>/` | Edit book metadata |
| DELETE | `/api/admin/books/<id>/` | Delete a book |
| GET | `/api/admin/users/` | List all users |
| PUT | `/api/admin/requests/<id>/` | Approve/reject book request |
| GET | `/api/admin/voice-logs/` | Voice bot interaction logs |

### Health Check

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health/` | System health (DB, STT, disk, Pinecone) |

---

## 🧪 Running Tests

```bash
# Run all tests
python manage.py test

# Run tests for a specific app
python manage.py test books
python manage.py test users
python manage.py test chatbot
python manage.py test voice_bot
python manage.py test recommendations
python manage.py test admin_panel
```

---

## 🛠️ Management Commands

```bash
# Recreate Pinecone index with correct dimensions
python manage.py recreate_pinecone_index

# Rebuild all book TF-IDF embeddings for recommendations
python manage.py shell -c "from ai_models.recommendation_engine import rebuild_all_embeddings; rebuild_all_embeddings()"

# Retrain intent classifier (after adding new training examples)
python manage.py shell -c "from ai_models.intent_classifier import intent_classifier; intent_classifier.retrain()"
```

---

## ⚙️ Tech Stack

| Layer | Technologies |
|---|---|
| **Backend** | Django 5.x, Django REST Framework, SimpleJWT |
| **Database** | MySQL 8.0 (relational), Pinecone (vector) |
| **AI / ML** | scikit-learn, sentence-transformers, Resemblyzer |
| **STT** | faster-whisper / openai-whisper / SpeechRecognition |
| **TTS** | gTTS (Google Text-to-Speech) |
| **LLM** | OpenRouter API (Nvidia Nemotron / Llama 3 / Arcee Trinity) |
| **PDF Processing** | PyMuPDF (fitz) |
| **Frontend** | HTML5, CSS3, Vanilla JavaScript |
| **Auth** | JWT (access + refresh tokens), voice biometrics |

---

## 📊 Database Schema

```
users                    books                    genres
├── id                   ├── id                   ├── id
├── email (unique)       ├── title                ├── name
├── username             ├── author               ├── slug
├── voiceprint_embedding ├── description          └── description
├── voice_enrolled       ├── genre_id (FK)
├── is_admin_user        ├── pdf_file             book_pages
└── profile_completed    ├── cover_image          ├── book_id (FK)
                         ├── total_pages          ├── page_number
user_profiles            ├── average_rating       ├── raw_text
├── user_id (1:1)        ├── pdf_processing_status├── chapter_title
├── age                  ├── embeddings_stored    └── audio_cache_path
├── gender               └── is_available
├── preferred_genres                              reading_history
└── avatar               book_ratings             ├── user_id (FK)
                         ├── user_id (FK)         ├── book_id (FK)
chat_sessions            ├── book_id (FK)         ├── current_page
├── user_id (FK)         ├── rating (1-5)         ├── progress_percent
├── title                └── review               └── completed
├── book_context_id
└── is_active            saved_books              book_requests
                         ├── user_id (FK)         ├── user_id (FK)
chat_messages            ├── book_id (FK)         ├── book_title
├── session_id (FK)      └── saved_at             ├── status
├── role                                          └── admin_note
├── content              voice_bot_logs
└── source_chunks        ├── user_id (FK)         recommendation_cache
                         ├── transcript           ├── user_id (1:1)
book_embeddings          ├── detected_intent      ├── recommended_book_ids
├── book_id (1:1)        ├── speaker_verified     ├── algorithm_used
├── embedding_vector     ├── processing_time_ms   └── is_valid
└── vector_dim           └── success

user_book_interactions
├── user_id (FK)
├── book_id (FK)
├── interaction_type
└── implicit_score
```

---

## 🤝 Contributing

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

---

## 📄 License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.

---

<div align="center">

**Built with ❤️ using Django, scikit-learn, Pinecone, and OpenRouter**

</div>
]]>
