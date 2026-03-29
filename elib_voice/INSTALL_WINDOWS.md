# Windows Installation Guide

---

## Step 1 — Prerequisites

- Python 3.11: https://www.python.org/downloads/release/python-3119/
- Git: https://git-scm.com/download/win
- MySQL 8.0: https://dev.mysql.com/downloads/installer/

---

## Step 2 — Create virtual environment

```cmd
cd elib_voice
python -m venv venv
venv\Scripts\activate
```

---

## Step 3 — Fix pip and setuptools first

```cmd
pip install --upgrade pip setuptools wheel
```

This fixes the `No module named 'pkg_resources'` error.

---

## Step 4 — Install Speech-to-Text (pick one)

### Option A — faster-whisper ✅ RECOMMENDED
Easier to install than openai-whisper, 4× faster, same accuracy:
```cmd
pip install faster-whisper
```

### Option B — openai-whisper (original)
Requires ffmpeg on PATH first:
1. Download ffmpeg: https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip
2. Extract and add the `bin` folder to your system PATH
3. Then: `pip install openai-whisper`

### Option C — SpeechRecognition (simplest, needs internet)
Uses Google's free API, no AI model download needed:
```cmd
pip install SpeechRecognition
```

The project will **automatically detect** whichever you install.
Priority order: faster-whisper → openai-whisper → SpeechRecognition

---

## Step 4b — Install audio conversion (for voice verification)

```cmd
pip install pydub
```

pydub needs ffmpeg for WebM→WAV conversion (used by speaker recognition).
If you already installed ffmpeg for Whisper, you're all set.
If not, the system falls back gracefully — voice login still works,
speaker verification just uses the raw audio.

---

## Step 5 — Install remaining packages

```cmd
pip install Django==4.2.16 djangorestframework==3.15.2 djangorestframework-simplejwt==5.3.1
pip install django-cors-headers==4.4.0 Pillow==10.4.0 python-dotenv==1.0.1
pip install resemblyzer gTTS scikit-learn numpy
pip install sentence-transformers PyMuPDF
pip install pinecone-client requests python-slugify
pip install spacy
python -m spacy download en_core_web_sm
```

---

## Step 6 — Install MySQL driver (pick one)

### Option A — mysqlclient (needs C compiler)
```cmd
pip install mysqlclient
```
If it fails, install Visual C++ Build Tools first:
https://visualstudio.microsoft.com/visual-cpp-build-tools/

### Option B — PyMySQL (pure Python, easiest) ✅ RECOMMENDED for Windows
```cmd
pip install PyMySQL
```
This is already handled automatically in `elib_voice/__init__.py`.

---

## Step 7 — MySQL database setup

Open MySQL Workbench or the MySQL CLI and run:
```sql
CREATE DATABASE elib_voice_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'elib_user'@'localhost' IDENTIFIED BY 'yourpassword';
GRANT ALL PRIVILEGES ON elib_voice_db.* TO 'elib_user'@'localhost';
FLUSH PRIVILEGES;
```

---

## Step 8 — Configure .env

Edit `.env` in the project root:
```
SECRET_KEY=any-long-random-string-change-this
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

DB_NAME=elib_voice_db
DB_USER=elib_user
DB_PASSWORD=yourpassword
DB_HOST=localhost
DB_PORT=3306

OPENROUTER_KEY_1=sk-or-v1-your-key-here

PINECONE_API_KEY=your-pinecone-key
PINECONE_INDEX_NAME=elib-voice-books
```

---

## Step 9 — Run migrations and seed

```cmd
python manage.py migrate
python manage.py seed_genres
python manage.py create_admin --email admin@elib.com --username admin --password secret123
```

---

## Step 10 — Start server

```cmd
python manage.py runserver
```

Visit: http://localhost:8000
Admin panel: http://localhost:8000/admin/

---

## Quickstart PowerShell Script

Save as `install.ps1`, run from project folder as Administrator:

```powershell
Set-ExecutionPolicy RemoteSigned -Scope CurrentUser

python -m venv venv
.\venv\Scripts\Activate.ps1

pip install --upgrade pip setuptools wheel

# STT — faster-whisper (recommended)
pip install faster-whisper

# Core
pip install Django==4.2.16 djangorestframework==3.15.2 djangorestframework-simplejwt==5.3.1 django-cors-headers==4.4.0 Pillow==10.4.0 python-dotenv==1.0.1

# AI/ML
pip install resemblyzer gTTS scikit-learn numpy sentence-transformers PyMuPDF

# DB + utils
pip install PyMySQL pinecone-client requests python-slugify

# NLP
pip install spacy
python -m spacy download en_core_web_sm

Write-Host ""
Write-Host "Installation complete!" -ForegroundColor Green
Write-Host "Next: configure .env, then run: python manage.py migrate"
```

---

## Troubleshooting

| Error | Fix |
|-------|-----|
| `No module named 'pkg_resources'` | `pip install --upgrade setuptools` |
| `Microsoft Visual C++ required` | Install https://visualstudio.microsoft.com/visual-cpp-build-tools/ |
| `ffmpeg not found` (openai-whisper) | Use faster-whisper instead: `pip install faster-whisper` |
| `Access denied` MySQL error | Check DB_USER/DB_PASSWORD in `.env`, try `DB_HOST=127.0.0.1` |
| `spaCy model not found` | `python -m spacy download en_core_web_sm` |
| `resemblyzer` install fails | `pip install resemblyzer --no-build-isolation` |
