import json
from collections import defaultdict
import os

import requests
import streamlit as st
from pypdf import PdfReader

# Yeh sabse pehle hona zaroori hai
st.set_page_config(page_title="StudyBuddy AI", page_icon="📚", layout="centered")


def setting(name, default=None):
    """Pehle Streamlit Secrets, phir environment variable se value lo."""
    try:
        if name in st.secrets:
            return st.secrets[name]
    except Exception:
        pass
    return os.getenv(name, default)


MODEL = setting("GEMINI_MODEL", "gemini-flash-latest")

MODE_HINT = {
    "Notes": "These are study notes. Create questions that test the key ideas and facts.",
    "PYQ (previous year questions)": "These are previous year exam questions. Create NEW questions in the same style, difficulty and topics.",
    "Theory PDF": "This is theory material. Create questions that test understanding of the important concepts and facts.",
}

# ---------- PREMIUM LOOK ----------
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"], .stApp {
    font-family: 'Inter', sans-serif;
}
.stApp {
    background: linear-gradient(180deg, #f5f7ff 0%, #eef2fb 100%);
}
#MainMenu, footer { visibility: hidden; }
/* Hero header */
.hero {
    background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 55%, #db2777 100%);
    border-radius: 24px;
    padding: 2rem 2rem 1.6rem 2rem;
    color: white;
    box-shadow: 0 18px 40px -12px rgba(79, 70, 229, 0.45);
    margin-bottom: 1.5rem;
}
.hero h1 {
    color: white !important;
    font-size: 2.1rem;
    font-weight: 800;
    margin: 0 0 .35rem 0;
    letter-spacing: -0.02em;
}
.hero p {
    margin: 0;
    opacity: .92;
    font-size: 1rem;
}

/* Cards */
.card {
    background: white;
    border-radius: 18px;
    padding: 1.4rem 1.5rem;
    box-shadow: 0 2px 14px rgba(15, 23, 42, 0.06);
    border: 1px solid #eef0f7;
    margin-bottom: 1rem;
}
.card-title {
    font-weight: 700;
    color: #1e1b4b;
    font-size: 1.05rem;
    margin-bottom: .4rem;
}
.muted { color: #64748b; font-size: .92rem; }

/* Question block */
.q-number {
    display: inline-block;
    background: #eef2ff;
    color: #4338ca;
    font-weight: 700;
    font-size: .8rem;
    padding: .2rem .65rem;
    border-radius: 999px;
    margin-bottom: .4rem;
}
.q-topic {
    color: #7c3aed;
    font-size: .8rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: .05em;
}

/* Score ring */
.score-box {
    background: linear-gradient(135deg, #4f46e5, #7c3aed);
    color: white;
    border-radius: 22px;
    padding: 1.6rem;
    text-align: center;
    box-shadow: 0 14px 30px -10px rgba(79,70,229,.5);
    margin-bottom: 1.2rem;
}
.score-big { font-size: 2.8rem; font-weight: 800; line-height: 1; }
.score-sub { opacity: .9; margin-top: .4rem; }

/* Buttons */
div.stButton > button, div[data-testid="stFormSubmitButton"] > button {
    background: linear-gradient(135deg, #4f46e5, #7c3aed);
    color: white;
    border: none;
    border-radius: 14px;
    padding: .65rem 1.4rem;
    font-weight: 600;
    box-shadow: 0 8px 18px -8px rgba(79,70,229,.6);
    transition: transform .15s ease, box-shadow .15s ease;
}
div.stButton > button:hover, div[data-testid="stFormSubmitButton"] > button:hover {
    transform: translateY(-1px);
    box-shadow: 0 12px 22px -8px rgba(79,70,229,.7);
    color: white;
}
div.stButton > button:disabled {
    background: #cbd5e1;
    box-shadow: none;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background: #ffffff;
    border-right: 1px solid #eef0f7;
}

/* Progress bar */
div[data-testid="stProgress"] > div > div > div {
    background: linear-gradient(90deg, #4f46e5, #db2777);
}

/* Radio options as clean rows */
div[role="radiogroup"] > label {
    background: #f8faff;
    border: 1px solid #e3e8f5;
    border-radius: 12px;
    padding: .55rem .9rem;
    margin-bottom: .45rem;
    width: 100%;
}
div[role="radiogroup"] > label:hover {
    border-color: #a5b4fc;
    background: #eef2ff;
}

/* Form card */
div[data-testid="stForm"] {
    background: white;
    border-radius: 20px;
    padding: 1.6rem;
    border: 1px solid #eef0f7;
    box-shadow: 0 2px 14px rgba(15,23,42,.06);
}
</style>
""",
    unsafe_allow_html=True,
)


# ---------- LOGIC ----------
def get_api_key():
    return setting("GEMINI_API_KEY")


def read_file(uploaded):
    if uploaded.name.lower().endswith(".pdf"):
        reader = PdfReader(uploaded)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    return uploaded.read().decode("utf-8", errors="ignore")


def generate_quiz(text, n, mode, key):
    prompt = f"""{MODE_HINT[mode]}
Create exactly {n} multiple-choice questions from the material below.
Return JSON in this shape:
{{"questions": [{{"topic": "short topic name", "question": "...", "options": ["...", "...", "...", "..."], "answer_index": 0, "explanation": "short reason"}}]}}
Rules: exactly 4 options, exactly one correct answer, answer_index is 0 to 3.
Write questions in the same language as the material (Hinglish if the material is Hinglish).

MATERIAL:
{text[:40000]}"""

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    r = requests.post(url, params={"key": key}, json=body, timeout=180)
    r.raise_for_status()
    raw = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    questions = json.loads(raw)["questions"]

    valid = []
    for q in questions:
        if len(q.get("options", [])) == 4 and 0 <= q.get("answer_index", -1) <= 3:
            valid.append(q)
    return valid


def reset_quiz_answers(quiz):
    for i in range(len(quiz)):
        st.session_state.pop(f"ans{i}", None)
    st.session_state.done = False


def show_results(quiz):
    correct = 0
    topic_stats = defaultdict(lambda: [0, 0])
    wrong = []

    for i, q in enumerate(quiz):
        chosen = st.session_state.get(f"ans{i}")
        ok = chosen is not None and q["options"].index(chosen) == q["answer_index"]
        correct += ok
        topic = q.get("topic", "General")
        topic_stats[topic][0] += int(ok)
        topic_stats[topic][1] += 1
        if not ok:
            wrong.append((i, q, chosen))

    total = len(quiz)
    pct = correct / total * 100

    st.markdown(
        f"""
<div class="score-box">
  <div class="score-big">{correct}/{total}</div>
  <div class="score-sub">Aapka score: {pct:.0f}%</div>
</div>
""",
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
                f"""
<div class="card">
  <div class="q-number">Q{i + 1}</div>
  <div class="card-title">{q['question']}</div>
  <div class="muted">Aapka jawab: {chosen or 'Nahi diya'}</div>
  <div class="muted">Sahi jawab: <b>{q['options'][q['answer_index']]}</b></div>
</div>
""",
                unsafe_allow_html=True,
            )
            if q.get("explanation"):
                st.info(q["explanation"])

    if st.button("Naya quiz shuru karein"):
        reset_quiz_answers(quiz)
        st.session_state.quiz = None
        st.rerun()


# ---------- UI ----------
st.markdown(
    """
<div class="hero">
  <h1>📚 StudyBuddy AI</h1>
  <p>Apne notes, PYQ ya theory PDF upload karein. AI se practice quiz banayein, tick karke submit karein, aur apni kamzoriyan pehchanein.</p>
</div>
""",
    unsafe_allow_html=True,
)

api_key = get_api_key()
if not api_key:
    st.error("GEMINI_API_KEY set nahi hai. Streamlit Secrets mein ise add kijiye.")
    st.stop()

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
        st.warning("File mein text nahi mila. Agar PDF scanned image hai to text wali PDF upload karein.")
        st.stop()

    with st.spinner("AI aapke liye questions bana raha hai..."):
        try:
            questions = generate_quiz(text, n, mode, api_key)
        except requests.HTTPError as e:
            # Error message mein key nahi dikhayenge
            st.error(f"AI se connect nahi ho paya (status {e.response.status_code}). Key ya model check kijiye.")
            st.stop()
        except Exception:
            st.error("Kuch galat ho gaya. Dobara try kijiye.")
            st.stop()

    if not questions:
        st.error("Questions nahi ban paaye. Dobara try karein.")
        st.stop()

    st.session_state.quiz = questions
    reset_quiz_answers(questions)

quiz = st.session_state.get("quiz")
if quiz:
    if "idx" not in st.session_state:
        st.session_state.idx = 0

    if not st.session_state.get("done"):
        i = st.session_state.idx
        q = quiz[i]
        total = len(quiz)

        st.markdown(
            f"<p class='muted'>Question {i + 1} / {total}</p>",
            unsafe_allow_html=True,
        )
        st.progress((i + 1) / total)

        if q.get("topic"):
            st.markdown(f"<div class='q-topic'>{q['topic']}</div>", unsafe_allow_html=True)

        st.radio(q["question"], q["options"], index=None, key=f"ans{i}")

        col1, col2, col3 = st.columns([1, 1, 1])
        with col1:
            if st.button("⬅️ Pichla", disabled=(i == 0)):
                st.session_state.idx -= 1
                st.rerun()
        with col2:
            if i < total - 1:
                if st.button("Agla ➡️"):
                    st.session_state.idx += 1
                    st.rerun()
            else:
                if st.button("✅ Submit karein"):
                    st.session_state.done = True
                    st.rerun()
    else:
        show_results(quiz)
if quiz:
    if not st.session_state.get("done"):
        st.markdown(
            f"<p class='muted'>{len(quiz)} questions · har question ka ek option tick karein</p>",
            unsafe_allow_html=True,
        )
        with st.form("quiz_form"):
            for i, q in enumerate(quiz):
                if q.get("topic"):
                    st.markdown(f"<div class='q-topic'>{q['topic']}</div>", unsafe_allow_html=True)
                st.radio(f"{i + 1}. {q['question']}", q["options"], index=None, key=f"ans{i}")
                st.markdown("<hr style='opacity:.15;margin:.8rem 0'>", unsafe_allow_html=True)
            if st.form_submit_button("✅ Submit karein"):
                st.session_state.done = True
                st.rerun()
    else:
        show_results(quiz)
