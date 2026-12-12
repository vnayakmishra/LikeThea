import json
import os
import re
import threading
import time
import uuid
from collections import defaultdict

import requests
import streamlit as st
from pypdf import PdfReader

st.set_page_config(page_title="StudyBuddy AI", page_icon="📚", layout="centered")

BATCH = 5  # ek baar mein kitne questions banenge

MODE_HINT = {
    "Notes": "These are study notes. Create questions that test the key ideas and facts.",
    "PYQ (previous year questions)": "These are previous year exam questions. Create NEW questions in the same style, difficulty and topics.",
    "Theory PDF": "This is theory material. Create questions that test understanding of the important concepts and facts.",
}


def setting(name, default=None):
    try:
        if name in st.secrets:
            return st.secrets[name]
    except Exception:
        pass
    return os.getenv(name, default)


GEMINI_MODEL = setting("GEMINI_MODEL", "gemini-flash-latest")
GROQ_MODEL = "llama-3.3-70b-versatile"
OPENROUTER_MODEL = "meta-llama/llama-3.3-70b-instruct:free"

# ---------- STYLE ----------
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"], .stApp { font-family: 'Inter', sans-serif; }
.stApp { background: linear-gradient(180deg, #f5f7ff 0%, #eef2fb 100%); }
#MainMenu, footer { visibility: hidden; }
.hero {
    background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 55%, #db2777 100%);
    border-radius: 24px; padding: 2rem; color: white;
    box-shadow: 0 18px 40px -12px rgba(79,70,229,.45); margin-bottom: 1.5rem;
}
.hero h1 { color: white !important; font-size: 2.1rem; font-weight: 800; margin: 0 0 .35rem 0; }
.hero p { margin: 0; opacity: .92; }
.card {
    background: white; border-radius: 18px; padding: 1.2rem 1.4rem;
    box-shadow: 0 2px 14px rgba(15,23,42,.06); border: 1px solid #eef0f7; margin-bottom: 1rem;
}
.q-topic { color: #7c3aed; font-size: .8rem; font-weight: 600; text-transform: uppercase; letter-spacing: .05em; }
.muted { color: #64748b; font-size: .92rem; }
.score-box {
    background: linear-gradient(135deg, #4f46e5, #7c3aed); color: white; border-radius: 22px;
    padding: 1.6rem; text-align: center; box-shadow: 0 14px 30px -10px rgba(79,70,229,.5); margin-bottom: 1.2rem;
}
.score-big { font-size: 2.8rem; font-weight: 800; line-height: 1; }
div.stButton > button {
    background: linear-gradient(135deg, #4f46e5, #7c3aed); color: white; border: none;
    border-radius: 14px; padding: .6rem 1.3rem; font-weight: 600;
    box-shadow: 0 8px 18px -8px rgba(79,70,229,.6);
}
div.stButton > button:disabled { background: #cbd5e1; box-shadow: none; }
section[data-testid="stSidebar"] { background: #ffffff; border-right: 1px solid #eef0f7; }
div[data-testid="stProgress"] > div > div > div { background: linear-gradient(90deg, #4f46e5, #db2777); }
</style>
""",
    unsafe_allow_html=True,
)


@st.cache_resource
def get_jobs():
    return {}


JOBS = get_jobs()


# ---------- AI PROVIDERS ----------
def build_prompt(text, count, mode, avoid):
    avoid_txt = "\n".join(f"- {a}" for a in avoid) or "none"
    return f"""{MODE_HINT[mode]}
Create exactly {count} NEW multiple-choice questions from the material below.
Do NOT repeat or closely resemble these already-asked questions:
{avoid_txt}
Return ONLY JSON in this shape:
{{"questions": [{{"topic": "short topic name", "question": "...", "options": ["...", "...", "...", "..."], "answer_index": 0, "explanation": "short reason"}}]}}
Rules: exactly 4 options, exactly one correct answer, answer_index is 0 to 3.
Write questions in the same language as the material (Hinglish if the material is Hinglish).

MATERIAL:
{text[:30000]}"""


def parse_questions(raw):
    """Model ke jawab se JSON nikalta hai, chahe usme extra text ho."""
    raw = raw.strip()
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        raise ValueError("no json")
    return json.loads(m.group(0))["questions"]


def gemini_call(prompt, key):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    r = requests.post(url, params={"key": key}, json=body, timeout=120)
    r.raise_for_status()
    raw = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    return parse_questions(raw)


def groq_call(prompt, key):
    r = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": GROQ_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
            "temperature": 0.4,
        },
        timeout=120,
    )
    r.raise_for_status()
    raw = r.json()["choices"][0]["message"]["content"]
    return parse_questions(raw)


def openrouter_call(prompt, key):
    r = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": OPENROUTER_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.4,
        },
        timeout=120,
    )
    r.raise_for_status()
    raw = r.json()["choices"][0]["message"]["content"]
    return parse_questions(raw)


def get_providers():
    """Sirf wahi providers jinki key Secrets mein hai."""
    all_p = [
        ("Gemini", setting("GEMINI_API_KEY"), gemini_call),
        ("Groq", setting("GROQ_API_KEY"), groq_call),
        ("OpenRouter", setting("OPENROUTER_API_KEY"), openrouter_call),
    ]
    return [(n, k, f) for n, k, f in all_p if k]


def describe(e):
    if isinstance(e, requests.HTTPError):
        return f"status {e.response.status_code}"
    return type(e).__name__


def call_ai(prompt):
    """Ek ke baad ek provider try karta hai. Pehla kaam kare to wahi result."""
    providers = get_providers()
    if not providers:
        raise RuntimeError("Koi AI key set nahi hai")
    errors = []
    for round_no in range(2):  # poora chakkar do baar, beech mein wait
        for name, key, fn in providers:
            try:
                return fn(prompt, key)
            except Exception as e:
                errors.append(f"{name} ({describe(e)})")
                time.sleep(2)
        if round_no == 0:
            time.sleep(15)
    raise RuntimeError("; ".join(errors))


def worker(job, text, total, mode):
    """Background thread: BATCH-BATCH questions banata hai."""
    try:
        made = 0
        while made < total:
            count = min(BATCH, total - made)
            with job["lock"]:
                avoid = [q["question"] for q in job["questions"][-20:]]
            qs = call_ai(build_prompt(text, count, mode, avoid))
            good = [
                q for q in qs
                if len(q.get("options", [])) == 4 and 0 <= q.get("answer_index", -1) <= 3
            ]
            if not good:
                break
            with job["lock"]:
                job["questions"].extend(good)
            made += len(good)
    except RuntimeError as e:
        job["error"] = f"Sabhi AI providers abhi kaam nahi kar rahe: {e}. Thodi der baad try kijiye."
    except Exception as e:
        print("WORKER ERROR:", repr(e))
        job["error"] = f"Questions banate waqt kuch galat ho gaya ({type(e).__name__})."
    finally:
        job["done"] = True


def read_file(uploaded):
    if uploaded.name.lower().endswith(".pdf"):
        reader = PdfReader(uploaded)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    return uploaded.read().decode("utf-8", errors="ignore")


def save_answer(idx):
    st.session_state.answers[idx] = st.session_state.get(f"ans{idx}")


def reset_quiz_state():
    for k in list(st.session_state.keys()):
        if k.startswith("ans") and k != "answers":
            st.session_state.pop(k, None)
    st.session_state.answers = {}
    for k in ["job_id", "done", "idx", "total"]:
        st.session_state.pop(k, None)


# ---------- RESULTS ----------
def show_results(job):
    with job["lock"]:
        quiz = list(job["questions"])
    answers = st.session_state.get("answers", {})
    correct = 0
    topic_stats = defaultdict(lambda: [0, 0])
    wrong = []
    for i, q in enumerate(quiz):
        chosen = answers.get(i)
        ok = chosen is not None and q["options"].index(chosen) == q["answer_index"]
        correct += ok
        topic = q.get("topic", "General")
        topic_stats[topic][0] += int(ok)
        topic_stats[topic][1] += 1
        if not ok:
            wrong.append((i, q, chosen))

    total = len(quiz)
    pct = correct / total * 100 if total else 0
    st.markdown(
        f"""<div class="score-box"><div class="score-big">{correct}/{total}</div>
<div>Aapka score: {pct:.0f}%</div></div>""",
        unsafe_allow_html=True,
    )

    st.markdown("#### Topic-wise performance")
    for topic, (c, t) in sorted(topic_stats.items(), key=lambda x: x[1][0] / x[1][1]):
        st.markdown(f"**{topic}** · {c}/{t}")
        st.progress(c / t)

    weak = [t for t, (c, tot) in topic_stats.items() if c / tot < 0.5]
    if weak:
        st.warning("Kamzor topics (dobara padhein): " + ", ".join(weak))
    else:
        st.success("Bahut achha! Koi topic kamzor nahi hai.")

    if wrong:
        st.markdown("#### Galat jawab aur explanation")
        for i, q, chosen in wrong:
            st.markdown(
                f"""<div class="card"><div class="q-topic">Q{i + 1}</div>
<b>{q['question']}</b><br>
<span class="muted">Aapka jawab: {chosen or 'Nahi diya'}</span><br>
<span class="muted">Sahi jawab: <b>{q['options'][q['answer_index']]}</b></span></div>""",
                unsafe_allow_html=True,
            )
            if q.get("explanation"):
                st.info(q["explanation"])

    if st.button("🔁 Naya quiz shuru karein"):
        reset_quiz_state()
        st.rerun()


# ---------- QUIZ (ek question ek baar) ----------
@st.fragment(run_every=2)
def quiz_view():
    job = JOBS.get(st.session_state.job_id)
    if job is None:
        st.warning("Quiz session khatam ho gaya. Dobara banayein.")
        return
    if job["error"]:
        st.error(job["error"])
        if not job["questions"]:
            return

    with job["lock"]:
        quiz = list(job["questions"])
    total = st.session_state.total
    ready = len(quiz)
    i = st.session_state.idx
    finished = job["done"]

    st.progress(min(ready, total) / total, text=f"{ready}/{total} questions tayyar")

    if i >= ready:
        if finished:
            st.info("Aapke saare questions ban gaye. Submit karke result dekhiye.")
            if st.button("✅ Submit karein"):
                st.session_state.done = True
                st.rerun(scope="app")
        else:
            st.info("Agla question ban raha hai, thoda ruk jaiye...")
        return

    q = quiz[i]
    st.markdown(f"<p class='muted'>Question {i + 1} / {total}</p>", unsafe_allow_html=True)
    if q.get("topic"):
        st.markdown(f"<div class='q-topic'>{q['topic']}</div>", unsafe_allow_html=True)

    saved = st.session_state.answers.get(i)
    default = q["options"].index(saved) if saved in q["options"] else None
    st.radio(
        q["question"],
        q["options"],
        index=default,
        key=f"ans{i}",
        on_change=save_answer,
        args=(i,),
    )

    is_last = i == total - 1 or (finished and i == ready - 1)
    c1, c2 = st.columns(2)
    with c1:
        if st.button("⬅️ Pichla", disabled=(i == 0)):
            st.session_state.idx -= 1
            st.rerun(scope="app")
    with c2:
        if is_last:
            if st.button("✅ Submit karein"):
                st.session_state.done = True
                st.rerun(scope="app")
        else:
            if st.button("Agla ➡️", disabled=(i + 1 >= ready)):
                st.session_state.idx += 1
                st.rerun(scope="app")


# ---------- PAGE ----------
st.markdown(
    """
<div class="hero">
  <h1>📚 StudyBuddy AI</h1>
  <p>Notes, PYQ ya theory PDF upload karein. Pehle 5 questions turant milenge, baaki background mein ban jayenge.</p>
</div>
""",
    unsafe_allow_html=True,
)

if not get_providers():
    st.error("Koi AI key set nahi hai. Streamlit Secrets mein GEMINI_API_KEY, GROQ_API_KEY ya OPENROUTER_API_KEY add kijiye.")
    st.stop()

if "answers" not in st.session_state:
    st.session_state.answers = {}

with st.sidebar:
    st.markdown("### ⚙️ Settings")
    mode = st.radio("Material type", list(MODE_HINT))
    n = st.slider("Kitne questions", 5, 50, 10)
    files = st.file_uploader(
        "Notes / PYQ / PDF upload karein",
        type=["pdf", "txt", "md"],
        accept_multiple_files=True,
    )

if st.button("✨ Quiz banao", disabled=not files):
    text = "\n\n".join(read_file(f) for f in files)
    if len(text.strip()) < 100:
        st.warning("File mein text nahi mila. Scanned PDF ki jagah text wali PDF upload kijiye.")
    else:
        reset_quiz_state()
        job_id = uuid.uuid4().hex
        job = {"questions": [], "done": False, "error": None, "lock": threading.Lock()}
        JOBS[job_id] = job
        st.session_state.job_id = job_id
        st.session_state.total = n
        st.session_state.idx = 0
        st.session_state.done = False
        threading.Thread(
            target=worker, args=(job, text, n, mode), daemon=True
        ).start()

if st.session_state.get("job_id"):
    job = JOBS.get(st.session_state.job_id)
    if st.session_state.get("done"):
        if job:
            show_results(job)
    else:
        quiz_view()
