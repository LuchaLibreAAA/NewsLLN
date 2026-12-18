# Wireline (`news_app`)

Application package for **Wireline** — see the root [README.md](../README.md) for full architecture and overview.

## Setup

1. Create and activate a virtual environment:
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and add your keys:
   ```env
   NEWSAPI_KEY=your_newsapi_key_here
   GEMINI_API_KEY=your_key_here
   ```
3. Run the pipeline once:
   ```powershell
   python -m app.pipeline
   ```
4. Start the web app at `http://127.0.0.1:5000`:
   ```powershell
   python -m app.web
   ```
5. Start the 30-minute scheduler:
   ```powershell
   python -m app.scheduler
   ```
6. Run tests:
   ```powershell
   pytest -v
   ```
