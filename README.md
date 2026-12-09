# Notepulse
# Notebook AI

Upload PDFs, slides, Word files or YouTube links. Get podcasts, summaries, easy notes,
flashcards, MCQ quizzes and AI chat, all based only on your content.
Also edits official documents (names, dates, participants) without changing their format.

## Run locally

1. `pip install -r requirements.txt`
2. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and add your Gemini API key
   (get one free at https://aistudio.google.com/apikey)
3. `streamlit run app.py`

## Deploy on Streamlit Cloud

1. Push this folder to a GitHub repository (`secrets.toml` is ignored, so your key stays private).
2. Go to https://share.streamlit.io, click **New app**, choose your repo, set main file to `app.py`.
3. Open **Advanced settings > Secrets** and paste:

```
GEMINI_API_KEY = "your-key-here"
```

4. Click **Deploy**.

## Notes

- YouTube may block transcript requests from cloud servers. Use the "paste transcript" box if that happens.
- DOCX and PPTX editing keeps the original formatting. PDF editing may change the font slightly, and scanned PDFs cannot be edited.
- If podcast audio fails, update `TTS_MODEL` in `utils.py` to the current Gemini TTS model name.
