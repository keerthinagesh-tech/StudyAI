import os, json, sqlite3, uuid, re
from datetime import datetime, date, timedelta
from pathlib import Path
from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv

load_dotenv()
BASE = Path(__file__).resolve().parent
DB = BASE / "studyai.db"
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 15 * 1024 * 1024
CORS(app, resources={r"/api/*": {"origins": os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")}})

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS materials(id TEXT PRIMARY KEY,title TEXT,content TEXT,created_at TEXT);
        CREATE TABLE IF NOT EXISTS quizzes(id TEXT PRIMARY KEY,title TEXT,score INTEGER,total INTEGER,created_at TEXT);
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,title TEXT,due_date TEXT,done INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS flashcards(id TEXT PRIMARY KEY,material_id TEXT,question TEXT,answer TEXT);
        """)
init_db()

def ai(prompt, system="You are StudyAI, a careful and encouraging study assistant. Use clear student-friendly language."):
    key = os.getenv("GROQ_API_KEY")
    if key:
        try:
            from groq import Groq
            client = Groq(api_key=key)
            result = client.chat.completions.create(
                model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                messages=[{"role":"system","content":system},{"role":"user","content":prompt}],
                temperature=0.4, max_tokens=1800
            )
            return result.choices[0].message.content.strip()
        except Exception as e:
            print("Groq error:", e)
    return None

def fallback_summary(content):
    sentences = re.split(r'(?<=[.!?])\s+', content.strip())
    return "\n".join(f"• {s}" for s in sentences[:8] if s) or "Add some study material to generate a summary."

def parse_json(text, default):
    if not text: return default
    try:
        m = re.search(r'\{.*\}|\[.*\]', text, re.S)
        return json.loads(m.group(0)) if m else default
    except Exception:
        return default

@app.get("/api/health")
def health():
    return jsonify(status="ok", app="StudyAI API", ai_enabled=bool(os.getenv("GROQ_API_KEY")))

@app.get("/api/dashboard")
def dashboard():
    with db() as c:
        materials = c.execute("SELECT COUNT(*) n FROM materials").fetchone()["n"]
        quizzes = c.execute("SELECT COUNT(*) n FROM quizzes").fetchone()["n"]
        scores = c.execute("SELECT score,total,created_at FROM quizzes ORDER BY created_at DESC LIMIT 8").fetchall()
        tasks = c.execute("SELECT COUNT(*) n FROM tasks WHERE done=0").fetchone()["n"]
        recent = c.execute("SELECT id,title,created_at FROM materials ORDER BY created_at DESC LIMIT 5").fetchall()
    avg = round(sum((r["score"]/max(r["total"],1))*100 for r in scores)/len(scores)) if scores else 0
    return jsonify(stats={"materials":materials,"quizzes":quizzes,"average":avg,"pending_tasks":tasks},
                   scores=[dict(r) for r in scores], recent=[dict(r) for r in recent])

@app.post("/api/materials")
def add_material():
    payload = request.get_json(silent=True) or {}
    title = request.form.get("title", payload.get("title", "Study material"))
    content = request.form.get("content", payload.get("content", ""))
    file = request.files.get("file")
    if file:
        filename = file.filename.lower()
        if filename.endswith(".txt") or filename.endswith(".md"):
            content = file.read().decode("utf-8", errors="ignore")
        elif filename.endswith(".pdf"):
            try:
                from pypdf import PdfReader
                import io
                reader = PdfReader(io.BytesIO(file.read()))
                content = "\n".join(page.extract_text() or "" for page in reader.pages)
            except Exception as e:
                return jsonify(error=f"Could not read PDF: {e}"), 400
        else:
            return jsonify(error="Upload a PDF, TXT or MD file."), 400
        if not title or title == "Study material": title = file.filename
    if not content.strip():
        return jsonify(error="No readable text found. Paste text or upload a text-based PDF."), 400
    mid = str(uuid.uuid4())
    with db() as c:
        c.execute("INSERT INTO materials VALUES(?,?,?,?)",(mid,title,content,datetime.utcnow().isoformat()))
    return jsonify(id=mid,title=title,characters=len(content),message="Material saved."), 201

@app.get("/api/materials")
def list_materials():
    with db() as c:
        rows=c.execute("SELECT id,title,created_at,length(content) characters FROM materials ORDER BY created_at DESC").fetchall()
    return jsonify(materials=[dict(r) for r in rows])

def get_material(mid):
    with db() as c: return c.execute("SELECT * FROM materials WHERE id=?",(mid,)).fetchone()

@app.post("/api/materials/<mid>/summary")
def summary(mid):
    m=get_material(mid)
    if not m: return jsonify(error="Material not found."),404
    prompt="Create a structured study summary with a short overview, key concepts, important definitions, and 5 revision points. Do not invent facts.\n\n"+m["content"][:14000]
    result=ai(prompt) or fallback_summary(m["content"])
    return jsonify(title=m["title"],summary=result,ai_generated=bool(os.getenv("GROQ_API_KEY")))

@app.post("/api/materials/<mid>/flashcards")
def flashcards(mid):
    m=get_material(mid)
    if not m: return jsonify(error="Material not found."),404
    default=[{"question":s[:110], "answer":"Review this point in your uploaded material: "+s} for s in re.split(r'(?<=[.!?])\s+',m["content"]) if len(s)>35][:8]
    prompt='Create 8 useful question-answer flashcards from the material. Return ONLY JSON array: [{"question":"...","answer":"..."}].\n\n'+m["content"][:12000]
    cards=parse_json(ai(prompt),default)
    if isinstance(cards,dict): cards=cards.get("flashcards",default)
    with db() as c:
        c.execute("DELETE FROM flashcards WHERE material_id=?",(mid,))
        for x in cards[:20]:
            c.execute("INSERT INTO flashcards VALUES(?,?,?,?)",(str(uuid.uuid4()),mid,str(x.get("question","")),str(x.get("answer",""))))
    return jsonify(flashcards=cards[:20])

@app.post("/api/materials/<mid>/quiz")
def quiz(mid):
    m=get_material(mid)
    if not m: return jsonify(error="Material not found."),404
    default=[]
    for i,s in enumerate([x for x in re.split(r'(?<=[.!?])\s+',m["content"]) if len(x)>35][:5]):
        default.append({"question":f"Which statement best matches this study point: {s[:95]}...?", "options":["It is described in the material","It is unrelated to the topic","The opposite is stated","The material gives no information"],"answer":0,"explanation":s})
    prompt='Create 5 multiple-choice questions. Return ONLY JSON array with keys question, options (4 strings), answer (zero-based integer), explanation. Use only the material.\n\n'+m["content"][:12000]
    questions=parse_json(ai(prompt),default)
    if isinstance(questions,dict): questions=questions.get("questions",default)
    return jsonify(title=m["title"],questions=questions[:10])

@app.post("/api/quizzes/submit")
def submit_quiz():
    data=request.get_json() or {}
    score=int(data.get("score",0)); total=max(int(data.get("total",0)),1)
    qid=str(uuid.uuid4())
    with db() as c: c.execute("INSERT INTO quizzes VALUES(?,?,?,?,?)",(qid,data.get("title","Practice quiz"),score,total,datetime.utcnow().isoformat()))
    return jsonify(id=qid,score=score,total=total,percentage=round(score/total*100))

@app.get("/api/tasks")
def get_tasks():
    with db() as c: rows=c.execute("SELECT * FROM tasks ORDER BY due_date").fetchall()
    return jsonify(tasks=[dict(r) for r in rows])

@app.post("/api/tasks")
def add_task():
    d=request.get_json() or {}; title=(d.get("title") or "").strip()
    if not title: return jsonify(error="Task title is required."),400
    tid=str(uuid.uuid4())
    with db() as c: c.execute("INSERT INTO tasks(id,title,due_date,done) VALUES(?,?,?,0)",(tid,title,d.get("due_date") or date.today().isoformat()))
    return jsonify(id=tid,title=title,due_date=d.get("due_date") or date.today().isoformat(),done=0),201

@app.patch("/api/tasks/<tid>")
def toggle_task(tid):
    with db() as c:
        c.execute("UPDATE tasks SET done=CASE done WHEN 0 THEN 1 ELSE 0 END WHERE id=?",(tid,))
        row=c.execute("SELECT * FROM tasks WHERE id=?",(tid,)).fetchone()
    return (jsonify(dict(row)) if row else (jsonify(error="Task not found"),404))

@app.delete("/api/tasks/<tid>")
def delete_task(tid):
    with db() as c: c.execute("DELETE FROM tasks WHERE id=?",(tid,))
    return jsonify(ok=True)

@app.post("/api/coach")
def coach():
    d=request.get_json() or {}; question=(d.get("question") or "").strip()
    if not question: return jsonify(error="Ask a question first."),400
    answer=ai(question, "You are StudyAI Coach. Explain concepts simply, guide learning step by step, and never pretend to know content that was not supplied.")
    return jsonify(answer=answer or "I’m your StudyAI Coach. Add your Groq API key in backend/.env to enable AI answers. For now, try asking a focused question about a topic you are studying.",ai_generated=bool(answer))

if __name__ == "__main__":
    app.run(host="0.0.0.0",port=int(os.getenv("PORT",5000)),debug=True)
