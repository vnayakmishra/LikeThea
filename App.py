import json
import os
from collections import defaultdict

import requests
import streamlit as st
from pypdf import PdfReader

MODEL = "gemini-flash-latest"

MODE_HINT = {
    "Notes": "These are study notes. Create questions that test the key ideas and facts.",
    "PYQ (previous year questions)": "These are previous year exam questions. Create NEW questions in the same style, difficulty and topics.",
    "Theory PDF": "This is theory material. Create questions that test understanding of the important concepts and facts.",
}


def get_api_key():
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        try:
            key = st.secrets["GEMINI_API_KEY"]
        except Exception:
            key = None
    return key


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

    # Keep only properly formed questions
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
    topic_stats = defaultdict(lambda: [0, 0])  # topic -> [correct, total]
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
    st.header(f"Score: {correct}/{total} ({correct / total * 100:.0f}%)")

    st.subheader("Topic-wise performance")
    for topic, (c, t) in sorted(topic_stats.items(), key=lambda x: x[1][0] / x[1][1]):
        st.write(f"**{topic}**: {c}/{t}")
        st.progress(c / t)

    weak = [t for t, (c, tot) in topic_stats.items() if c / tot < 0.5]
    if weak:
        st.warning("Kamzor topics (dobara padhein): " + ", ".join(weak))
    else:
        st.success("Bahut achha! Koi topic kamzor nahi hai.")

    if wrong:
        st.subheader("Galat jawab aur explanation")
        for i, q, chosen in wrong:
            st.markdown(f"**{i + 1}. {q['question']}**")
            st.write(f"Aapka jawab: {chosen or 'Nahi diya'}")
            st.write(f"Sahi jawab: {q['options'][q['answer_index']]}")
            if q.get("explanation"):
                st.info(q["explanation"])

    if st.button("Naya quiz shuru karein"):
        reset_quiz_answers(quiz)
        st.session_state.quiz = None
        st.rerun()


st.set_page_config(page_title="StudyBuddy AI", page_icon="📚")
st.set_page_config(page_title="StudyBuddy AI", page_icon="📚")
st.markdown("""
<style>
...yahan pura CSS...
</style>
""", unsafe_allow_html=True)
st.title("📚 StudyBuddy AI")
st.title("📚 StudyBuddy AI")

api_key = get_api_key()
if not api_key:
    st.error("GEMINI_API_KEY set nahi hai. Free key yahan se lein: https://aistudio.google.com/app/apikey")
    st.stop()

with st.sidebar:
    mode = st.radio("Material type", list(MODE_HINT))
    n = st.slider("Kitne questions", 5, 50, 10)
    files = st.file_uploader(
        "Notes / PYQ / PDF upload karein",
        type=["pdf", "txt", "md"],
        accept_multiple_files=True,
    )

if st.button("Quiz banao", disabled=not files):
    text = "\n\n".join(read_file(f) for f in files)
    if len(text.strip()) < 100:
        st.warning("File mein text nahi mila. Agar PDF scanned image hai to text wali PDF upload karein.")
        st.stop()

    with st.spinner("AI questions bana raha hai..."):
        try:
            questions = generate_quiz(text, n, mode, api_key)
        except Exception as e:
            st.error(f"Error aaya: {e}")
            st.stop()

    if not questions:
        st.error("Questions nahi ban paaye. Dobara try karein.")
        st.stop()

    st.session_state.quiz = questions
    reset_quiz_answers(questions)

quiz = st.session_state.get("quiz")
if quiz:
    if not st.session_state.get("done"):
        with st.form("quiz_form"):
            for i, q in enumerate(quiz):
                st.radio(f"{i + 1}. {q['question']}", q["options"], index=None, key=f"ans{i}")
            if st.form_submit_button("Submit"):
                st.session_state.done = True
                st.rerun()
    else:
        show_results(quiz)
