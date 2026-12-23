# StudyAI — AI-Powered Personalized Learning and Assessment Platform

A responsive full-stack learning companion based on the supplied SkillWallet project brief.

## Included features
- Student dashboard and learning statistics
- Upload PDF, TXT and Markdown study material
- AI summaries, flashcards and multiple-choice quizzes
- Quiz scoring and saved performance history
- Study planner with task completion
- AI Study Coach
- Responsive desktop and mobile layout
- Groq AI integration with a local fallback when no API key is configured
- SQLite persistence for a simple local setup

## Technology
- Frontend: React 18, Vite, CSS, Recharts, Lucide React
- Backend: Python, Flask, Flask-CORS
- AI: Groq API (optional key)
- Local persistence: SQLite
- Firebase: can be added for production authentication/cloud persistence; this starter uses SQLite so it runs immediately without Firebase credentials.

## Run on Windows

### 1. Backend
Open Command Prompt:
```bat
cd path\to\StudyAI_Complete\backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python app.py
```
Backend: http://127.0.0.1:5000/api/health

To enable Groq, open `backend/.env` and add your own `GROQ_API_KEY` and (optionally) `GROQ_MODEL`.

### 2. Frontend
Open a second Command Prompt:
```bat
cd path\to\StudyAI_Complete\frontend
npm install
copy .env.example .env
npm run dev
```
Open the Vite URL, normally http://localhost:5173.

## Notes
- Keep API keys in `backend/.env`; never put a Groq key in frontend code or commit `.env` to GitHub.
- Uploaded material is stored in the local SQLite database. Do not upload sensitive personal documents.
- PDF extraction works for text-based PDFs; scanned/image-only PDFs need OCR, which is not included.
- The local fallback lets you test the full flow without a Groq key, but genuine AI-generated content requires a valid Groq API key.
- This is a college-project starter. Before public deployment, add user authentication, per-user data isolation, rate limiting, secure file storage, and production database rules.
