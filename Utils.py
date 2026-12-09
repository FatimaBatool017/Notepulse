import io
import json
import os
import re
import wave

import fitz  # PyMuPDF
import streamlit as st
from docx import Document
from google import genai
from google.genai import types
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pypdf import PdfReader

TEXT_MODEL = "gemini-2.5-flash"
TTS_MODEL = "gemini-2.5-flash-preview-tts"
MAX_CHARS = 400_000

# Rule that keeps every answer grounded in the uploaded content
GROUNDING = (
    "You must use ONLY the CONTENT provided by the user. Do not use outside "
    "knowledge. If something is not in the CONTENT, say exactly: "
    "'This is not mentioned in the uploaded content.' Never invent facts."
)


# ---------------------------------------------------------------- API client
def get_api_key():
    try:
        if "GEMINI_API_KEY" in st.secrets:
            return st.secrets["GEMINI_API_KEY"]
    except Exception:
        pass
    return os.environ.get("GEMINI_API_KEY") or st.session_state.get("manual_key")


def get_client():
    key = get_api_key()
    if not key:
        st.error("Add your GEMINI_API_KEY in Streamlit secrets (or the sidebar).")
        st.stop()
    return genai.Client(api_key=key)


def ask(prompt, system=None, json_mode=False):
    config = types.GenerateContentConfig(
        system_instruction=system,
        temperature=0.2,
        response_mime_type="application/json" if json_mode else None,
    )
    resp = get_client().models.generate_content(
        model=TEXT_MODEL, contents=prompt, config=config
    )
    text = resp.text or ""
    if json_mode:
        text = re.sub(r"^```(?:json)?|```$", "", text.strip()).strip()
        return json.loads(text)
    return text


# ------------------------------------------------------------- file reading
def read_file(name, data):
    """Return plain text from PDF, PPTX, DOCX or TXT bytes."""
    ext = name.lower().rsplit(".", 1)[-1]
    if ext == "pdf":
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    if ext == "docx":
        doc = Document(io.BytesIO(data))
        return "\n".join(p.text for p in docx_paragraphs(doc))
    if ext == "pptx":
        prs = Presentation(io.BytesIO(data))
        out = []
        for i, slide in enumerate(prs.slides, 1):
            out.append(f"--- Slide {i} ---")
            out.extend(p.text for p in _slide_paragraphs(slide))
        return "\n".join(out)
    return data.decode("utf-8", errors="ignore")


def youtube_transcript(url):
    from youtube_transcript_api import YouTubeTranscriptApi

    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})", url)
    if not m:
        raise ValueError("That does not look like a valid YouTube link.")
    snippets = YouTubeTranscriptApi().fetch(m.group(1), languages=["en", "ur", "hi"])
    return " ".join(s.text for s in snippets)


# ------------------------------------------------------------ study outputs
def summarize(content):
    return ask(
        f"CONTENT:\n{content[:MAX_CHARS]}\n\nWrite a clear summary: a 3-line overview, "
        "then the key points as bullets.",
        GROUNDING,
    )


def easy_notes(content):
    return ask(
        f"CONTENT:\n{content[:MAX_CHARS]}\n\nMake easy study notes: simple words, short "
        "headings, bullet points, and bold key terms.",
        GROUNDING,
    )


def make_flashcards(content, n=10):
    return ask(
        f"CONTENT:\n{content[:MAX_CHARS]}\n\nCreate {n} flashcards. Return JSON: "
        '[{"front": "...", "back": "..."}]',
        GROUNDING,
        json_mode=True,
    )


def make_quiz(content, n=10):
    return ask(
        f"CONTENT:\n{content[:MAX_CHARS]}\n\nCreate {n} multiple-choice questions, each "
        "answerable only from the CONTENT, with 4 options. Return JSON: "
        '[{"question": "...", "options": ["A","B","C","D"], "answer_index": 0, '
        '"explanation": "..."}]',
        GROUNDING,
        json_mode=True,
    )


def chat_answer(content, history, question):
    convo = "\n".join(f"{r.upper()}: {t}" for r, t in history[-6:])
    return ask(
        f"CONTENT:\n{content[:MAX_CHARS]}\n\nCONVERSATION SO FAR:\n{convo}\n\n"
        f"QUESTION: {question}\n\nAnswer using only the CONTENT.",
        GROUNDING,
    )


# ----------------------------------------------------------------- podcast
def podcast_script(content, lines=14):
    return ask(
        f"CONTENT:\n{content[:MAX_CHARS]}\n\nWrite a short, friendly podcast between two "
        f"hosts, Alex and Sam, about this content, with about {lines} short lines in total. "
        "Cover the main ideas simply. Return JSON: "
        '[{"speaker": "Alex", "text": "..."}, {"speaker": "Sam", "text": "..."}]',
        GROUNDING,
        json_mode=True,
    )


def podcast_audio(script):
    """Two-voice audio via Gemini TTS. Returns WAV bytes."""
    text = "Read this conversation naturally:\n" + "\n".join(
        f"{l['speaker']}: {l['text']}" for l in script
    )

    def voice(name):
        return types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=name)
        )

    config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(
            multi_speaker_voice_config=types.MultiSpeakerVoiceConfig(
                speaker_voice_configs=[
                    types.SpeakerVoiceConfig(speaker="Alex", voice_config=voice("Kore")),
                    types.SpeakerVoiceConfig(speaker="Sam", voice_config=voice("Puck")),
                ]
            )
        ),
    )
    resp = get_client().models.generate_content(
        model=TTS_MODEL, contents=text, config=config
    )
    pcm = resp.candidates[0].content.parts[0].inline_data.data
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(pcm)
    return buf.getvalue()


# ------------------------------------------------------ document editing
def suggest_edits(doc_text, instruction):
    """AI turns a plain-language request into exact find/replace pairs."""
    return ask(
        f"DOCUMENT TEXT:\n{doc_text[:MAX_CHARS]}\n\nUSER REQUEST: {instruction}\n\n"
        "Return the smallest set of find/replace pairs needed. Each 'find' must be copied "
        "EXACTLY (same spelling and spacing) from the DOCUMENT TEXT. Change nothing the "
        'user did not ask for. Return JSON: [{"find": "...", "replace": "..."}]',
        "You edit official documents precisely and never alter anything not requested.",
        json_mode=True,
    )


def _replace_in_runs(runs, old, new):
    """Replace text even when it is split across runs, keeping run formatting."""
    if not old:
        return 0
    count, search_from = 0, 0
    while True:
        full = "".join(r.text for r in runs)
        idx = full.find(old, search_from)
        if idx == -1:
            return count
        end = idx + len(old)
        pos, s_run, s_off, e_run, e_off = 0, None, 0, None, 0
        for i, r in enumerate(runs):
            length = len(r.text)
            if s_run is None and idx < pos + length:
                s_run, s_off = i, idx - pos
            if s_run is not None and end <= pos + length:
                e_run, e_off = i, end - pos
                break
            pos += length
        if s_run == e_run:
            r = runs[s_run]
            r.text = r.text[:s_off] + new + r.text[e_off:]
        else:
            runs[s_run].text = runs[s_run].text[:s_off] + new
            for r in runs[s_run + 1:e_run]:
                r.text = ""
            runs[e_run].text = runs[e_run].text[e_off:]
        count += 1
        search_from = idx + len(new)


def _unique(paragraphs, key):
    seen = set()
    for p in paragraphs:
        k = id(key(p))
        if k not in seen:
            seen.add(k)
            yield p


def _table_paragraphs(tables):
    for t in tables:
        for row in t.rows:
            for cell in row.cells:
                yield from cell.paragraphs
                yield from _table_paragraphs(cell.tables)


def docx_paragraphs(doc):
    def gen():
        yield from doc.paragraphs
        yield from _table_paragraphs(doc.tables)
        for s in doc.sections:
            for part in (s.header, s.footer):
                yield from part.paragraphs
                yield from _table_paragraphs(part.tables)

    return _unique(gen(), lambda p: p._p)


def _slide_shapes(shapes):
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _slide_shapes(sh.shapes)
        else:
            yield sh


def _slide_paragraphs(slide):
    for sh in _slide_shapes(slide.shapes):
        if sh.has_text_frame:
            yield from sh.text_frame.paragraphs
        if getattr(sh, "has_table", False) and sh.has_table:
            for row in sh.table.rows:
                for cell in row.cells:
                    yield from cell.text_frame.paragraphs
    if slide.has_notes_slide:
        yield from slide.notes_slide.notes_text_frame.paragraphs


def apply_edits(name, data, pairs):
    """Apply find/replace pairs in the ORIGINAL file format.
    Returns (new_bytes, {find: number_of_replacements})."""
    ext = name.lower().rsplit(".", 1)[-1]
    counts = {p["find"]: 0 for p in pairs}
    out = io.BytesIO()

    if ext == "docx":
        doc = Document(io.BytesIO(data))
        for p in docx_paragraphs(doc):
            for pair in pairs:
                counts[pair["find"]] += _replace_in_runs(p.runs, pair["find"], pair["replace"])
        doc.save(out)

    elif ext == "pptx":
        prs = Presentation(io.BytesIO(data))
        for slide in prs.slides:
            for p in _unique(_slide_paragraphs(slide), lambda p: p._p):
                for pair in pairs:
                    counts[pair["find"]] += _replace_in_runs(p.runs, pair["find"], pair["replace"])
        prs.save(out)

    elif ext == "pdf":
        doc = fitz.open(stream=data, filetype="pdf")
        for page in doc:
            for pair in pairs:
                for rect in page.search_for(pair["find"]):
                    size = max(6, rect.height * 0.75)
                    extra = max(0, len(pair["replace"]) - len(pair["find"])) * size * 0.5
                    rect = fitz.Rect(rect.x0, rect.y0, rect.x1 + extra, rect.y1)
                    page.add_redact_annot(
                        rect, text=pair["replace"], fontname="helv",
                        fontsize=size, fill=(1, 1, 1),
                    )
                    counts[pair["find"]] += 1
            page.apply_redactions()
        doc.save(out)

    else:  # txt
        text = data.decode("utf-8", errors="ignore")
        for pair in pairs:
            counts[pair["find"]] += text.count(pair["find"])
            text = text.replace(pair["find"], pair["replace"])
        out.write(text.encode("utf-8"))

    return out.getvalue(), counts
