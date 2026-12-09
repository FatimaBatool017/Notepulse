import pandas as pd
import streamlit as st

import utils

st.set_page_config(page_title="Notebook AI", page_icon="📓", layout="wide")
st.title("📓 Notebook AI")
st.caption("Upload files or a YouTube link. Every answer comes only from your content.")

# ---------------------------------------------------------------- state
st.session_state.setdefault("sources", {})   # name -> text
st.session_state.setdefault("chat", [])      # (role, text)

# -------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Settings")
    if utils.get_api_key():
        st.success("API key found ✅")
    else:
        st.text_input("Gemini API key", type="password", key="manual_key")
    st.divider()
    st.subheader("Loaded sources")
    for n in list(st.session_state.sources):
        c1, c2 = st.columns([4, 1])
        c1.write(f"• {n}")
        if c2.button("✕", key=f"rm_{n}"):
            del st.session_state.sources[n]
            st.rerun()
    if st.button("Clear chat"):
        st.session_state.chat = []


def all_content():
    return "\n\n".join(
        f"=== SOURCE: {n} ===\n{t}" for n, t in st.session_state.sources.items()
    )


def need_content():
    if not st.session_state.sources:
        st.info("Add a file or YouTube link in the **Sources** tab first.")
        st.stop()
    return all_content()


tabs = st.tabs(["📂 Sources", "🎙️ Podcast", "📝 Study", "💬 Chat", "✏️ Document Editor"])

# ------------------------------------------------------------- Sources
with tabs[0]:
    files = st.file_uploader(
        "Upload PDF, PPTX, DOCX or TXT",
        type=["pdf", "pptx", "docx", "txt"],
        accept_multiple_files=True,
    )
    if files and st.button("Add files"):
        for f in files:
            st.session_state.sources[f.name] = utils.read_file(f.name, f.getvalue())
        st.success(f"Added {len(files)} file(s).")
        st.rerun()

    st.divider()
    url = st.text_input("YouTube link")
    if st.button("Add YouTube video") and url:
        with st.spinner("Fetching transcript..."):
            try:
                st.session_state.sources[f"YouTube: {url}"] = utils.youtube_transcript(url)
                st.rerun()
            except Exception as e:
                st.error(f"Could not get the transcript: {e}")
    with st.expander("YouTube blocked or no captions? Paste the transcript instead"):
        title = st.text_input("Title for pasted text")
        pasted = st.text_area("Paste transcript or any text", height=150)
        if st.button("Add pasted text") and pasted:
            st.session_state.sources[title or "Pasted text"] = pasted
            st.rerun()

# ------------------------------------------------------------- Podcast
with tabs[1]:
    content = need_content()
    names = list(st.session_state.sources)
    pick = st.selectbox("Make a podcast from", names)
    lines = st.slider("Podcast length (lines)", 8, 24, 14)
    if st.button("Create podcast"):
        with st.spinner("Writing the script..."):
            script = utils.podcast_script(
                f"=== SOURCE: {pick} ===\n{st.session_state.sources[pick]}", lines
            )
        st.session_state.script = script
        with st.spinner("Recording the two voices..."):
            try:
                st.session_state.audio = utils.podcast_audio(script)
            except Exception as e:
                st.session_state.audio = None
                st.warning(f"Audio failed ({e}). The text script is still available.")
    if "script" in st.session_state:
        if st.session_state.get("audio"):
            st.audio(st.session_state.audio, format="audio/wav")
        for line in st.session_state.script:
            icon = "🧑" if line["speaker"] == "Alex" else "👩"
            st.markdown(f"{icon} **{line['speaker']}:** {line['text']}")

# --------------------------------------------------------------- Study
with tabs[2]:
    content = need_content()
    mode = st.radio("Create", ["Summary", "Easy notes", "Flashcards", "MCQ quiz"], horizontal=True)

    if mode in ("Summary", "Easy notes"):
        if st.button(f"Generate {mode.lower()}"):
            with st.spinner("Working..."):
                fn = utils.summarize if mode == "Summary" else utils.easy_notes
                st.session_state.study_text = fn(content)
        if st.session_state.get("study_text"):
            st.markdown(st.session_state.study_text)
            st.download_button("Download", st.session_state.study_text, "notes.txt")

    elif mode == "Flashcards":
        n = st.slider("How many cards", 5, 30, 10)
        if st.button("Generate flashcards"):
            with st.spinner("Working..."):
                st.session_state.cards = utils.make_flashcards(content, n)
        for i, c in enumerate(st.session_state.get("cards", []), 1):
            with st.expander(f"Card {i}: {c['front']}"):
                st.write(c["back"])

    else:
        n = st.slider("How many questions", 5, 30, 10)
        if st.button("Generate quiz"):
            with st.spinner("Working..."):
                st.session_state.quiz = utils.make_quiz(content, n)
                st.session_state.checked = False
        quiz = st.session_state.get("quiz", [])
        for i, q in enumerate(quiz):
            st.markdown(f"**Q{i+1}. {q['question']}**")
            st.radio("Choose", q["options"], index=None, key=f"q{i}", label_visibility="collapsed")
        if quiz and st.button("Check answers"):
            st.session_state.checked = True
        if quiz and st.session_state.get("checked"):
            score = 0
            for i, q in enumerate(quiz):
                right = q["options"][q["answer_index"]]
                if st.session_state.get(f"q{i}") == right:
                    score += 1
                    st.success(f"Q{i+1}: Correct ✅  {q['explanation']}")
                else:
                    st.error(f"Q{i+1}: Answer is **{right}**. {q['explanation']}")
            st.subheader(f"Score: {score} / {len(quiz)}")

# ---------------------------------------------------------------- Chat
with tabs[3]:
    content = need_content()
    for role, text in st.session_state.chat:
        st.chat_message(role).write(text)
    q = st.chat_input("Ask a question about your uploaded content")
    if q:
        st.chat_message("user").write(q)
        with st.spinner("Thinking..."):
            a = utils.chat_answer(content, st.session_state.chat, q)
        st.chat_message("assistant").write(a)
        st.session_state.chat += [("user", q), ("assistant", a)]

# ------------------------------------------------------ Document Editor
with tabs[4]:
    st.write("Upload an official document, say what to change, review, then download. "
             "The original format stays the same and nothing else is touched.")
    doc = st.file_uploader("Document to edit", type=["docx", "pptx", "pdf", "txt"], key="editor_file")
    if doc:
        data = doc.getvalue()
        doc_text = utils.read_file(doc.name, data)
        with st.expander("Preview document text"):
            st.text(doc_text[:5000])

        instruction = st.text_area(
            "What should change?",
            placeholder="Example: Change the Deputy Commissioner's name to Mr. Ahmad Khan "
                        "and the meeting date to 15 January 2027.",
        )
        if st.button("Suggest edits") and instruction:
            with st.spinner("Finding the exact text..."):
                st.session_state.pairs = utils.suggest_edits(doc_text, instruction)

        if st.session_state.get("pairs"):
            st.write("**Review or edit the changes** (you can add or delete rows):")
            df = pd.DataFrame(st.session_state.pairs)
            edited = st.data_editor(df, num_rows="dynamic", use_container_width=True)
            for _, row in edited.iterrows():
                if row["find"] and row["find"] not in doc_text:
                    st.warning(f"Not found in the document: “{row['find']}”")

            if st.button("Apply changes"):
                pairs = [r for r in edited.to_dict("records") if r["find"]]
                new_bytes, counts = utils.apply_edits(doc.name, data, pairs)
                for k, v in counts.items():
                    st.write(f"“{k}” → replaced **{v}** time(s)")
                st.download_button("⬇️ Download edited file", new_bytes, f"edited_{doc.name}")

        st.divider()
        st.write("**Or edit manually:** type the exact old and new text")
        c1, c2 = st.columns(2)
        old = c1.text_input("Old text")
        new = c2.text_input("New text")
        if st.button("Replace") and old:
            new_bytes, counts = utils.apply_edits(doc.name, data, [{"find": old, "replace": new}])
            st.write(f"Replaced **{counts[old]}** time(s)")
            st.download_button("⬇️ Download edited file", new_bytes, f"edited_{doc.name}", key="manual_dl")
