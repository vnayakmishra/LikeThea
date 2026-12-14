import hashlib
import os
import random
import re
import time
from collections import defaultdict
from datetime import datetime, timezone

import requests
import streamlit as st
from pypdf import PdfReader

st.set_page_config(page_title="StudyBuddy", page_icon="📚", layout="centered")

MASTER_AT = 4
MAX_OPTIONS = 4
TIME_PER_Q = 60


def setting(name, default=None):
    try:
        if name in st.secrets:
            return st.secrets[name]
    except Exception:
        pass
    return os.getenv(name, default)


SB_URL = (setting("SUPABASE_URL", "") or "").rstrip("/")
SB_KEY = setting("SUPABASE_SERVICE_KEY", "") or ""

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"], .stApp { font-family: 'Inter', sans-serif; }
.stApp { background: #f4f6fc; }
#MainMenu, footer { visibility: hidden; }
.block-container { padding-top: 2rem; max-width: 760px; }
[data-testid="stVerticalBlockBorderWrapper"] {
    background: #ffffff; border-radius: 22px !important; border: none !important;
    box-shadow: 0 6px 24px rgba(30,41,99,.07); padding: .4rem .6rem;
}
.greet h2 { font-size: 1.7rem; font-weight: 800; color: #14183e; margin: 0; }
.greet p { color: #6b7280; margin: .25rem 0 0 0; }
.stat {
    background: #ffffff; border-radius: 20px; padding: 1rem .6rem; text-align: center;
    box-shadow: 0 6px 24px rgba(30,41,99,.07);
}
.stat .num { font-size: 1.5rem; font-weight: 800; color: #14183e; }
.stat .lbl { font-size: .78rem; color: #6b7280; margin-top: .15rem; }
.goal {
    background: linear-gradient(135deg, #5b5cf0 0%, #7c6cf6 60%, #a78bfa 100%);
    color: #fff; border-radius: 22px; padding: 1.3rem 1.4rem;
    box-shadow: 0 14px 30px -12px rgba(91,92,240,.55);
}
.goal .t { font-size: .85rem; opacity: .9; }
.goal .big { font-size: 1.35rem; font-weight: 700; margin-top: .2rem; }
.goal .bar { background: rgba(255,255,255,.3); border-radius: 99px; height: 8px; margin-top: .9rem; }
.goal .fill { background: #fff; border-radius: 99px; height: 8px; }
.section-title { font-size: 1.05rem; font-weight: 700; color: #14183e; margin: .2rem 0 .6rem 0; }
.qmeta { color: #6b7280; font-size: .85rem; margin-bottom: .3rem; }
.chip {
    display: inline-block; background: #eef0ff; color: #4f46e5; font-size: .75rem;
    font-weight: 600; padding: .25rem .65rem; border-radius: 99px; margin-bottom: .6rem;
}
.score {
    background: linear-gradient(135deg, #5b5cf0, #a78bfa); color: #fff;
    border-radius: 22px; padding: 1.5rem; text-align: center; margin-bottom: .8rem;
}
.score .big { font-size: 2.6rem; font-weight: 800; line-height: 1; }
.muted { color: #6b7280; font-size: .9rem; }
.timer { font-weight: 700; color: #4f46e5; font-size: .95rem; }
.timer.low { color: #dc2626; }
div.stButton > button {
    background: #5b5cf0; color: #fff; border: none; border-radius: 14px;
    padding: .7rem 1rem; font-weight: 600; width: 100%;
    box-shadow: 0 8px 18px -10px rgba(91,92,240,.7);
}
div.stButton > button:hover { background: #4a4bd8; color: #fff; }
div.stButton > button:disabled { background: #d1d5db; box-shadow: none; }
div[role="radiogroup"] > label {
    background: #f6f7fd; border-radius: 14px; padding: .6rem .9rem;
    margin-bottom: .45rem; width: 100%; border: 1px solid #eceefa;
}
div[role="radiogroup"] > label:hover { border-color: #a5a8f5; }
</style>
""",
    unsafe_allow_html=True,
)


# ---------- SUPABASE HELPERS ----------
def sb_headers(extra=None):
    h = {"apikey": SB_KEY, "Content-Type": "application/json"}
    if SB_KEY.startswith("eyJ"):
        h["Authorization"] = f"Bearer {SB_KEY}"
    if extra:
        h.update(extra)
    return h


def qhash(text):
    return hashlib.md5(text.strip().lower().encode("utf-8")).hexdigest()


def sb_get(table, params):
    r = requests.get(f"{SB_URL}/rest/v1/{table}", headers=sb_headers(), params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def sb_upsert(table, rows, conflict="qhash"):
    for i in range(0, len(rows), 500):
        r = requests.post(
            f"{SB_URL}/rest/v1/{table}",
            headers=sb_headers({"Prefer": "resolution=merge-duplicates"}),
            params={"on_conflict": conflict},
            json=rows[i:i + 500],
            timeout=30,
        )
        r.raise_for_status()


SB_OK = bool(SB_URL and SB_KEY)


@st.cache_data(ttl=20, show_spinner=False)
def load_bank():
    """Saare sawaal (bank) aur history. Cache 20 second."""
    if not SB_OK:
        return [], {}
    try:
        bank, hist = [], []
        offset = 0
        while True:
            page = sb_get("bank", {"select": "qhash,question,answer,topic", "limit": "1000", "offset": str(offset)})
            bank += page
            if len(page) < 1000:
                break
            offset += 1000
        offset = 0
        while True:
            page = sb_get("history", {"select": "qhash,wrong,correct_count", "limit": "1000", "offset": str(offset)})
            hist += page
            if len(page) < 1000:
                break
            offset += 1000
        return bank, {h["qhash"]: h for h in hist}
    except Exception as e:
        print("LOAD ERROR:", repr(e))
        return [], {}


def clear_cache():
    load_bank.clear()


# ---------- PDF PARSING ----------
def read_text(uploaded):
    if uploaded.name.lower().endswith(".pdf"):
        reader = PdfReader(uploaded)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    return uploaded.read().decode("utf-8", errors="ignore")


SPLIT_RE = re.compile(r"\s+[—–-]\s+")
NUM_RE = re.compile(r"^\d{1,4}[.)]\s*")


def parse_pairs(text):
    pairs = []
    for line in text.splitlines():
        line = line.strip()
        if not line or not SPLIT_RE.search(line):
            continue
        left, right = SPLIT_RE.split(line, maxsplit=1)
        q = NUM_RE.sub("", left).strip()
        a = right.strip()
        if len(q) > 5 and 0 < len(a) <= 150:
            pairs.append((q, a))
    return pairs


def save_to_bank(pairs, topic):
    """Sawaal-jawab bank mein save karta hai. Duplicate skip hote hain."""
    seen, rows = set(), []
    for q, a in pairs:
        h = qhash(q)
        if h in seen:
            continue
        seen.add(h)
        rows.append({"qhash": h, "question": q, "answer": a, "topic": topic})
    if not rows:
        return 0
    sb_upsert("bank", rows)
    clear_cache()
    return len(rows)


def make_items(bank_rows):
    """Bank rows se quiz items (4 options) banata hai."""
    all_answers = list({r["answer"] for r in bank_rows})
    items = []
    for r in bank_rows:
        pool = [x for x in all_answers if x.lower() != r["answer"].lower()]
        if len(pool) < MAX_OPTIONS - 1:
            continue
        opts = random.sample(pool, MAX_OPTIONS - 1) + [r["answer"]]
        random.shuffle(opts)
        items.append({
            "h": r["qhash"],
            "topic": r.get("topic") or "General Science",
            "question": r["question"],
            "options": opts,
            "answer_index": opts.index(r["answer"]),
        })
    return items


def pick(items, n, hist, topic_filter):
    if topic_filter != "Sab subjects":
        items = [it for it in items if it["topic"] == topic_filter]
    pool = [it for it in items if (hist.get(it["h"], {}).get("correct_count") or 0) < MASTER_AT]
    wrong_items = [it for it in pool if hist.get(it["h"], {}).get("wrong")]
    unseen = [it for it in pool if it["h"] not in hist]
    seen = [it for it in pool if it["h"] in hist and not hist[it["h"]].get("wrong")]
    for lst in (wrong_items, unseen, seen):
        random.shuffle(lst)
    k_wrong = min(len(wrong_items), max(1, n // 3)) if wrong_items else 0
    chosen = wrong_items[:k_wrong] + unseen[: n - k_wrong]
    chosen += seen[: max(0, n - len(chosen))]
    random.shuffle(chosen)
    return chosen[:n]


def save_results(quiz, answers, hist):
    if not SB_OK or not quiz:
        return
    now = datetime.now(timezone.utc).isoformat()
    rows = []
    for i, q in enumerate(quiz):
        h = q["h"]
        chosen = answers.get(i)
        ok = chosen is not None and q["options"].index(chosen) == q["answer_index"]
        prev = (hist.get(h) or {}).get("correct_count") or 0
        rows.append({
            "qhash": h,
            "question": q["question"],
            "topic": q["topic"],
            "wrong": not ok,
            "correct_count": prev + (1 if ok else 0),
            "seen_at": now,
        })
    try:
        sb_upsert("history", rows)
        clear_cache()
    except Exception as e:
        print("SAVE ERROR:", repr(e))


# ---------- STATE ----------
defaults = {
    "answers": {}, "quiz": None, "idx": 0, "done": False,
    "saved": False, "started_at": None, "use_timer": False,
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v


def save_answer(idx):
    st.session_state.answers[idx] = st.session_state.get(f"ans{idx}")


def reset_quiz_state():
    for k in list(st.session_state.keys()):
        if k.startswith("ans") and k != "answers":
            st.session_state.pop(k, None)
    st.session_state.answers = {}
    st.session_state.quiz = None
    st.session_state.idx = 0
    st.session_state.done = False
    st.session_state.saved = False
    st.session_state.started_at = None


# ---------- RESULTS ----------
def show_results(quiz, hist):
    answers = st.session_state.answers
    if not st.session_state.saved:
        save_results(quiz, answers, hist)
        st.session_state.saved = True

    correct = 0
    wrong = []
    for i, q in enumerate(quiz):
        chosen = answers.get(i)
        ok = chosen is not None and q["options"].index(chosen) == q["answer_index"]
        correct += ok
        if not ok:
            wrong.append((i, q, chosen))

    total = len(quiz)
    pct = correct / total * 100 if total else 0
    st.markdown(
        f"""<div class="score"><div class="big">{correct}/{total}</div>
<div>Aapka score: {pct:.0f}%</div></div>""",
        unsafe_allow_html=True,
    )

    if wrong:
        st.markdown("<div class='section-title'>Galat jawab</div>", unsafe_allow_html=True)
        for i, q, chosen in wrong:
            with st.container(border=True):
                st.markdown(
                    f"""<div class="qmeta">Q{i + 1} · {q['topic']}</div>
<b>{q['question']}</b><br>
<span class="muted">Aapka jawab: {chosen or 'Nahi diya'}</span><br>
<span class="muted">Sahi jawab: <b>{q['options'][q['answer_index']]}</b></span>""",
                    unsafe_allow_html=True,
                )

    if st.button("🔁 Naya quiz shuru karein"):
        reset_quiz_state()
        st.rerun()


# ---------- TABS ----------
def render_analytics(bank, hist):
    if not bank:
        st.info("Abhi koi sawaal save nahi hai. Pehle PDF upload kijiye.")
        return
    total_bank = len(bank)
    seen_n = len(hist)
    retired = sum(1 for h in hist.values() if (h.get("correct_count") or 0) >= MASTER_AT)
    wrong_n = sum(1 for h in hist.values() if h.get("wrong"))
    c1, c2, c3, c4 = st.columns(4)
    for col, num, lbl in [
        (c1, total_bank, "Bank mein"), (c2, seen_n, "Dekhe"),
        (c3, wrong_n, "Galat"), (c4, retired, "Retire"),
    ]:
        with col:
            st.markdown(f"<div class='stat'><div class='num'>{num}</div><div class='lbl'>{lbl}</div></div>", unsafe_allow_html=True)
    st.write("")

    by_topic = defaultdict(lambda: [0, 0])
    for r in bank:
        t = r.get("topic") or "General Science"
        by_topic[t][1] += 1
        if (hist.get(r["qhash"], {}).get("correct_count") or 0) >= MASTER_AT:
            by_topic[t][0] += 1
    st.markdown("<div class='section-title'>Subject-wise progress (retire / total)</div>", unsafe_allow_html=True)
    for t, (done, tot) in sorted(by_topic.items(), key=lambda x: x[1][0] / x[1][1]):
        with st.container(border=True):
            st.markdown(f"**{t}** · {done}/{tot}")
            st.progress(done / tot if tot else 0)


def render_flashcards(bank, hist):
    by_q = {r["qhash"]: r for r in bank}
    pending = [by_q[h] for h, v in hist.items() if v.get("wrong") and h in by_q]
    if not pending:
        st.info("Koi galat sawaal pending nahi hai. Badhiya!")
        return
    st.caption(f"{len(pending)} galat sawaal revise karne ke liye.")
    for r in pending[:100]:
        with st.container(border=True):
            st.markdown(f"<div class='qmeta'>{r.get('topic') or 'General'}</div>", unsafe_allow_html=True)
            st.markdown(f"**{r['question']}**")
            with st.expander("Jawab dekhein"):
                st.success(r["answer"])


# ---------- PAGE ----------
st.markdown(
    """<div class="greet"><h2>Namaste 👋</h2>
<p>PDF ek baar upload karein. Sawaal save ho jaayenge, aur quiz kabhi bhi banaiye.</p></div>""",
    unsafe_allow_html=True,
)
st.write("")
if not SB_OK:
    st.error("Supabase secrets set nahi hain. Streamlit Secrets mein SUPABASE_URL aur SUPABASE_SERVICE_KEY add kijiye.")
    st.stop()

bank, hist = load_bank()
topics = sorted({r.get("topic") or "General Science" for r in bank}) or ["General Science"]

tab_quiz, tab_flash, tab_analytics = st.tabs(["📝 Quiz", "🗂️ Flashcards", "📊 Analytics"])

with tab_analytics:
    render_analytics(bank, hist)

with tab_flash:
    render_flashcards(bank, hist)

with tab_quiz:
    with st.container(border=True):
        st.markdown("<div class='section-title'>📄 Naya material add karein</div>", unsafe_allow_html=True)
        files = st.file_uploader(
            "PDF / notes",
            type=["pdf", "txt", "md"],
            accept_multiple_files=True,
            label_visibility="collapsed",
        )
        subject = st.text_input("Subject naam (jaise Biology, Chemistry)", value="General Science")
        if st.button("📥 Bank mein save karein", disabled=not files):
            text = "\n".join(read_text(f) for f in files)
            pairs = parse_pairs(text)
            if not pairs:
                st.error("Is file mein 'Sawaal — Jawab' format nahi mila.")
            else:
                added = save_to_bank(pairs, subject.strip() or "General Science")
                st.success(f"{added} sawaal bank mein save ho gaye. Ab koi bhi quiz kabhi bhi banaiye.")
                st.rerun()

    with st.container(border=True):
        st.markdown("<div class='section-title'>🎯 Quiz banaiye</div>", unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        with c1:
            n = st.slider("Kitne questions", 5, 50, 10)
        with c2:
            topic_pick = st.selectbox("Subject", ["Sab subjects"] + topics)
        use_timer = st.checkbox("Timer lagaiye", value=True)
        if st.button("✨ Quiz banao", disabled=not bank):
            items = make_items(bank)
            quiz = pick(items, n, hist, topic_pick)
            reset_quiz_state()
            if not quiz:
                st.warning("Is subject ke sab sawaal retire ho chuke hain ya bank khali hai.")
            else:
                st.session_state.quiz = quiz
                st.session_state.started_at = time.time()
                st.session_state.use_timer = use_timer
                st.rerun()

    quiz = st.session_state.quiz
    if quiz:
        total = len(quiz)
        answered = sum(1 for v in st.session_state.answers.values() if v is not None)
        pct = int(answered / total * 100) if total else 0

        if not st.session_state.done:
            if st.session_state.use_timer and st.session_state.started_at:
                left = max(0, int(TIME_PER_Q * total - (time.time() - st.session_state.started_at)))
                mins, secs = divmod(left, 60)
                cls = "timer low" if left < 60 else "timer"
                st.markdown(f"<div class='{cls}'>⏱️ Bacha samay: {mins:02d}:{secs:02d}</div>", unsafe_allow_html=True)
                if left == 0:
                    st.session_state.done = True
                    st.rerun()
                st.write("")

            st.markdown(
                f"""<div class="goal"><div class="t">Quiz ka progress</div>
<div class="big">{answered} / {total} jawab diye</div>
<div class="bar"><div class="fill" style="width:{pct}%"></div></div></div>""",
                unsafe_allow_html=True,
            )
            st.write("")

            i = st.session_state.idx
            q = quiz[i]
            with st.container(border=True):
                st.markdown(f"<div class='qmeta'>Question {i + 1} / {total}</div>", unsafe_allow_html=True)
                st.markdown(f"<span class='chip'>{q['topic']}</span>", unsafe_allow_html=True)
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
                b1, b2 = st.columns(2)
                with b1:
                    if st.button("⬅️ Pichla", disabled=(i == 0)):
                        st.session_state.idx -= 1
                        st.rerun()
                with b2:
                    if i < total - 1:
                        if st.button("Agla ➡️"):
                            st.session_state.idx += 1
                            st.rerun()
                    elif st.button("✅ Submit karein"):
                        st.session_state.done = True
                        st.rerun()
        else:
            show_results(quiz, hist)
