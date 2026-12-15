# News Summary App (Python MVP)

An RSS-based news aggregator and story-level LLM summarizer built with Python, SQLite, Google Gemini, APScheduler, and Flask.

## Setup

1. Create and activate a virtual environment:
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. Add your Gemini API key in `.env`:
   ```
   GEMINI_API_KEY=your_key_here
   ```
3. Run the pipeline once:
   ```powershell
   python -m app.pipeline
   ```
4. Start the web app:
   ```powershell
   python -m app.web
   ```
5. Start the 30-minute scheduler:
   ```powershell
   python -m app.scheduler
   ```
6. Run tests:
   ```powershell
   pytest
   ```
