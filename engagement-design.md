# Magicpin Vera Bot — Starter Project

## 1. Setup (Windows / VS Code)

Open this folder in VS Code, then in the terminal run:

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Open `.env` and replace `PASTE_YOUR_GROQ_KEY_HERE` with your Groq API key.
Do not commit `.env` to GitHub.

## 2. Run locally

```powershell
uvicorn bot:app --reload --host 0.0.0.0 --port 8080
```

Open:
- http://127.0.0.1:8080/v1/healthz
- http://127.0.0.1:8080/v1/metadata
- http://127.0.0.1:8080/docs

## 3. Test with the supplied dataset

The ZIP's original `dataset/`, `examples/`, `judge_simulator.py`,
`challenge-brief.md`, and `challenge-testing-brief.md` should remain in the
project root. Copy them here from the challenge ZIP if they are not already here.

Generate the expanded dataset from the project root:

```powershell
python dataset/generate_dataset.py --seed-dir dataset --out expanded
```

## 4. Test the judge simulator

The simulator has its own LLM configuration at the top of `judge_simulator.py`.
Set:
- BOT_URL = "http://localhost:8080"
- LLM_PROVIDER = "groq"
- LLM_API_KEY = "your Groq key"
- LLM_MODEL = "llama-3.3-70b-versatile"

Then run:

```powershell
python judge_simulator.py
```

The simulator uses its own LLM calls for judging. Your bot's `.env` key does
not automatically configure the simulator.

## 5. Deploy

Use a Python web service on Render:
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn bot:app --host 0.0.0.0 --port $PORT`
- Add environment variables from `.env` in Render's Environment settings.
- Submit the service base URL, not an endpoint URL.

## Notes

- The challenge contract defines the exact five required endpoints.
- Context and conversation state are in memory. Do not restart the service during
  judging; restarts clear state.
- If Groq is unavailable or the key is missing, deterministic fallback messages
  are used so endpoints remain operational.
- Review metadata and replace team placeholders before submission.
