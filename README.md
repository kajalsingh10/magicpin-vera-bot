Magicpin Vera — Merchant AI Assistant

An AI-powered WhatsApp engagement assistant built for the Magicpin AI Challenge. Vera composes grounded, category-aware outreach for local merchants and their customers using a 4-dimensional context architecture (category, merchant, customer, trigger) powered by FastAPI and Groq (llama-3.3-70b-versatile).

Key Features & Approach

4-Context Grounded Composition: Combines slow-changing vertical rules (category), live business state (merchant), opt-in customer profiles (customer), and real-time events (trigger) so every message anchors on verifiable facts without hallucinating offers, stats, or citations.

Resilient Hybrid Architecture: Uses Groq (llama-3.3-70b-versatile) with low temperature (0.2) and strict JSON schema enforcement, backed by a deterministic rule-based fallback engine (fallback_message & classify_reply_locally) so endpoints never fail even if external LLM calls time out.

Multi-Turn Conversation Intelligence:

Auto-Reply Detection: Tracks repeated identical inbound messages and business-hour auto-responses to back off (wait) instead of burning turns.

Intent Handoff: Immediately shifts from pitch mode to concrete next-step execution when a merchant signals interest.

Graceful Opt-Out: Respects hard refusals (stop, unsubscribe, not interested) by immediately closing the thread (end).

Idempotent & Stateful API: Version-checked in-memory context store supporting incremental mid-test updates and suppression-key deduplication.

Project Structure

magicpin/
├── bot.py                 # FastAPI application implementing all /v1/* endpoints
├── frontend.py            # Streamlit workbench for interactive WhatsApp & API testing
├── judge_simulator.py     # LLM-powered automated evaluation harness
├── requirements.txt       # Python dependencies
├── .env.example           # Environment variable template
└── README.md              # Project documentation


Quick Setup (Windows / VS Code)

Create and activate a virtual environment:

python -m venv venv
venv\Scripts\activate


Install dependencies:

pip install -r requirements.txt


Configure environment variables:

copy .env.example .env


Open .env and fill in your GROQ_API_KEY, TEAM_NAME, TEAM_MEMBERS, and CONTACT_EMAIL.

Running Locally

Start the FastAPI backend server:

python -m uvicorn bot:app --reload --host 0.0.0.0 --port 8080


Interactive Swagger Docs: http://127.0.0.1:8080/docs

Health Check: http://127.0.0.1:8080/v1/healthz

Bot Metadata: http://127.0.0.1:8080/v1/metadata

Testing & Evaluation

1. Interactive Streamlit Workbench

Run the visual test UI in a second terminal while the backend is running:

venv\Scripts\activate
pip install streamlit
streamlit run frontend.py


Use the 1-Click Demo Setup in the sidebar to load sample contexts, trigger /v1/tick, and test multi-turn WhatsApp replies and edge cases.

2. Automated Judge Simulator

Update the configuration block at the top of judge_simulator.py (LLM_PROVIDER = "groq", LLM_API_KEY = "..."), then run:

python judge_simulator.py


API Contract

Method

Endpoint

Purpose

GET

/v1/healthz

Liveness probe returning uptime and loaded context counts by scope

GET

/v1/metadata

Returns team identity, LLM model, approach summary, and version

POST

/v1/context

Idempotent ingestion of category, merchant, customer, and trigger payloads

POST

/v1/tick

Evaluates active triggers, checks consent/suppression, and emits outbound actions

POST

/v1/reply

Processes inbound replies and returns send, wait, or end

POST

/v1/teardown

Resets all in-memory contexts, conversations, and suppression keys

Deployment (Render / Cloud)

Build Command: pip install -r requirements.txt

Start Command: uvicorn bot:app --host 0.0.0.0 --port $PORT

Environment Variables: Copy all keys from .env (GROQ_API_KEY, GROQ_MODEL, TEAM_NAME, TEAM_MEMBERS, CONTACT_EMAIL, BOT_VERSION) into your hosting provider's environment settings.

Note: Keep the service running on a single worker instance during evaluation so in-memory state persists across ticks and turns.
