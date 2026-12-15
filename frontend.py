import json
from datetime import datetime, timezone
import httpx
import streamlit as st

st.set_page_config(page_title="Magicpin Vera Bot Tester", page_icon="🤖", layout="wide")

# --- Session State Setup ---
if "messages" not in st.session_state:
    st.session_state.messages = []
if "conversation_id" not in st.session_state:
    st.session_state.conversation_id = ""
if "merchant_id" not in st.session_state:
    st.session_state.merchant_id = "m_001_drmeera"
if "customer_id" not in st.session_state:
    st.session_state.customer_id = None
if "turn_number" not in st.session_state:
    st.session_state.turn_number = 1
if "last_api_log" not in st.session_state:
    st.session_state.last_api_log = None


def call_api(method: str, base_url: str, path: str, payload: dict | None = None):
    url = f"{base_url.rstrip('/')}{path}"
    try:
        with httpx.Client(timeout=30.0) as client:
            if method == "GET":
                resp = client.get(url)
            else:
                resp = client.post(url, json=payload)
        data = resp.json()
        st.session_state.last_api_log = {
            "endpoint": f"{method} {path}",
            "status_code": resp.status_code,
            "request": payload,
            "response": data,
        }
        return resp.status_code, data
    except Exception as exc:
        err = {"error": str(exc)}
        st.session_state.last_api_log = {
            "endpoint": f"{method} {path}",
            "status_code": "CONNECTION_ERROR",
            "request": payload,
            "response": err,
        }
        return 0, err


# --- Sample Presets ---
SAMPLE_CATEGORY = {
    "slug": "dentists",
    "voice": {"tone": "peer_clinical", "taboos": ["cure", "guaranteed"]},
    "peer_stats": {"avg_rating": 4.4, "avg_reviews": 62, "avg_ctr": 0.03},
    "digest": [
        {
            "id": "d_2026W17_jida_fluoride",
            "title": "3-mo fluoride recall cuts caries 38% better than 6-mo",
            "source": "JIDA Oct 2026, p.14",
        }
    ],
}

SAMPLE_MERCHANT = {
    "merchant_id": "m_001_drmeera",
    "category_slug": "dentists",
    "identity": {
        "name": "Dr. Meera's Dental Clinic",
        "city": "Delhi",
        "locality": "Lajpat Nagar",
        "languages": ["en", "hi"],
    },
    "performance": {"views": 2410, "calls": 18, "ctr": 0.021},
    "offers": [{"id": "o_01", "title": "Dental Cleaning @ ₹299", "status": "active"}],
    "customer_aggregate": {"total_unique_ytd": 540, "lapsed_180d_plus": 78},
}

SAMPLE_TRIGGER = {
    "id": "trg_test_01",
    "scope": "merchant",
    "kind": "perf_dip",
    "merchant_id": "m_001_drmeera",
    "customer_id": None,
    "payload": {"metric": "ctr", "delta_pct": -0.3, "window": "7d"},
    "urgency": 3,
    "suppression_key": "perf_dip:m_001:w1",
}

# --- Sidebar: Server Controls & Quick Actions ---
with st.sidebar:
    st.title("⚙️ Vera Control Panel")
    bot_url = st.text_input("Bot Base URL", value="http://127.0.0.1:8080")

    col1, col2 = st.columns(2)
    with col1:
        if st.button("🩺 Healthz", use_container_width=True):
            call_api("GET", bot_url, "/v1/healthz")
    with col2:
        if st.button("ℹ️ Metadata", use_container_width=True):
            call_api("GET", bot_url, "/v1/metadata")

    st.divider()
    st.subheader("1-Click Demo Setup")
    if st.button("📦 Load Sample Contexts (Cat + Mx + Trg)", use_container_width=True):
        call_api(
            "POST",
            bot_url,
            "/v1/context",
            {"scope": "category", "context_id": "dentists", "version": 1, "payload": SAMPLE_CATEGORY},
        )
        call_api(
            "POST",
            bot_url,
            "/v1/context",
            {"scope": "merchant", "context_id": "m_001_drmeera", "version": 1, "payload": SAMPLE_MERCHANT},
        )
        code, res = call_api(
            "POST",
            bot_url,
            "/v1/context",
            {"scope": "trigger", "context_id": "trg_test_01", "version": 1, "payload": SAMPLE_TRIGGER},
        )
        if code == 200:
            st.success("Loaded dentists, Dr. Meera & trg_test_01!")

    if st.button("🧹 Teardown (Reset Bot Memory)", type="secondary", use_container_width=True):
        code, _ = call_api("POST", bot_url, "/v1/teardown")
        if code == 200:
            st.session_state.messages = []
            st.session_state.conversation_id = ""
            st.session_state.turn_number = 1
            st.warning("Bot memory and chat cleared.")

# --- Main Area ---
st.header("🤖 Magicpin Vera — Interactive Test Workbench")

tab_chat, tab_context, tab_inspector = st.tabs(
    ["💬 1. Tick & WhatsApp Chat Simulator", "📥 2. Push Custom Context", "🔍 3. Raw API Inspector"]
)

# ==============================================================================
# TAB 1: TICK & CONVERSATION SIMULATOR
# ==============================================================================
with tab_chat:
    left, right = st.columns([1, 2])

    with left:
        st.subheader("Trigger Outbound (`/v1/tick`)")
        trigger_ids_input = st.text_input("Available Trigger IDs (comma-separated)", value="trg_test_01")
        if st.button("⚡ Run /v1/tick", type="primary", use_container_width=True):
            trig_list = [t.strip() for t in trigger_ids_input.split(",") if t.strip()]
            now_iso = datetime.now(timezone.utc).isoformat()
            code, res = call_api("POST", bot_url, "/v1/tick", {"now": now_iso, "available_triggers": trig_list})

            if code == 200:
                actions = res.get("actions", [])
                if not actions:
                    st.info("Bot returned 0 actions (check if contexts are loaded or suppression key already used).")
                else:
                    act = actions[0]
                    st.session_state.conversation_id = act.get("conversation_id", "")
                    st.session_state.merchant_id = act.get("merchant_id", "m_001_drmeera")
                    st.session_state.customer_id = act.get("customer_id")
                    st.session_state.turn_number = 1
                    st.session_state.messages = [
                        {
                            "role": "assistant",
                            "content": act.get("body", ""),
                            "meta": f"send_as={act.get('send_as')} | cta={act.get('cta')} | rationale: {act.get('rationale')}",
                        }
                    ]
                    st.success(f"Started {st.session_state.conversation_id}")

        st.divider()
        st.subheader("Quick Reply Presets")
        st.caption("Test edge cases from the challenge rubric:")
        quick_replies = [
            "✅ Yes, send me the details",
            "🤖 Thank you for contacting us! Our team will respond shortly.",
            "🛑 Stop messaging me. Not interested.",
            "⏳ Busy right now, message me later",
        ]
        selected_preset = st.selectbox("Pick a sample reply:", quick_replies)
        if st.button("Send Preset Reply", use_container_width=True):
            # Strip leading emoji for clean text
            clean_msg = selected_preset.split(" ", 1)[1]
            st.session_state.turn_number += 1
            st.session_state.messages.append({"role": "user", "content": clean_msg})
            code, res = call_api(
                "POST",
                bot_url,
                "/v1/reply",
                {
                    "conversation_id": st.session_state.conversation_id or "conv_manual_test",
                    "merchant_id": st.session_state.merchant_id,
                    "customer_id": st.session_state.customer_id,
                    "from_role": "merchant",
                    "message": clean_msg,
                    "received_at": datetime.now(timezone.utc).isoformat(),
                    "turn_number": st.session_state.turn_number,
                },
            )
            if code == 200:
                action = res.get("action")
                if action == "send":
                    bot_text = res.get("body", "")
                elif action == "wait":
                    bot_text = f"⏸️ **[BOT ACTION: WAIT {res.get('wait_seconds')}s]** — _{res.get('rationale')}_"
                else:
                    bot_text = f"🛑 **[BOT ACTION: END CONVERSATION]** — _{res.get('rationale')}_"
                st.session_state.messages.append(
                    {"role": "assistant", "content": bot_text, "meta": f"action={action} | {res.get('rationale', '')}"}
                )

    with right:
        st.subheader(f"WhatsApp Thread ({st.session_state.conversation_id or 'No active conversation'})")
        chat_box = st.container(height=450)
        with chat_box:
            for msg in st.session_state.messages:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])
                    if msg.get("meta"):
                        st.caption(msg["meta"])

        if user_msg := st.chat_input("Type a merchant reply (e.g., 'Yes go ahead' or 'Stop')..."):
            st.session_state.turn_number += 1
            st.session_state.messages.append({"role": "user", "content": user_msg})
            with chat_box:
                with st.chat_message("user"):
                    st.markdown(user_msg)

            code, res = call_api(
                "POST",
                bot_url,
                "/v1/reply",
                {
                    "conversation_id": st.session_state.conversation_id or "conv_manual_test",
                    "merchant_id": st.session_state.merchant_id,
                    "customer_id": st.session_state.customer_id,
                    "from_role": "merchant",
                    "message": user_msg,
                    "received_at": datetime.now(timezone.utc).isoformat(),
                    "turn_number": st.session_state.turn_number,
                },
            )
            if code == 200:
                action = res.get("action")
                if action == "send":
                    bot_text = res.get("body", "")
                elif action == "wait":
                    bot_text = f"⏸️ **[BOT ACTION: WAIT {res.get('wait_seconds')}s]** — _{res.get('rationale')}_"
                else:
                    bot_text = f"🛑 **[BOT ACTION: END CONVERSATION]** — _{res.get('rationale')}_"
                st.session_state.messages.append(
                    {"role": "assistant", "content": bot_text, "meta": f"action={action} | {res.get('rationale', '')}"}
                )
                with chat_box:
                    with st.chat_message("assistant"):
                        st.markdown(bot_text)
                        st.caption(f"action={action} | {res.get('rationale', '')}")

# ==============================================================================
# TAB 2: PUSH CUSTOM CONTEXT (/v1/context)
# ==============================================================================
with tab_context:
    st.subheader("Push Context Object (`POST /v1/context`)")
    c1, c2, c3 = st.columns(3)
    with c1:
        scope = st.selectbox("Scope", ["category", "merchant", "customer", "trigger"])
    with c2:
        default_id = {"category": "dentists", "merchant": "m_001_drmeera", "customer": "c_001_priya", "trigger": "trg_test_01"}[scope]
        context_id = st.text_input("Context ID", value=default_id)
    with c3:
        version = st.number_input("Version", min_value=1, value=1, step=1)

    default_payload = {
        "category": SAMPLE_CATEGORY,
        "merchant": SAMPLE_MERCHANT,
        "customer": {
            "customer_id": "c_001_priya",
            "merchant_id": "m_001_drmeera",
            "identity": {"name": "Priya", "language_pref": "hi-en mix"},
            "consent": {"opted_in_at": "2025-11-04", "scope": ["recall_reminders"]},
        },
        "trigger": SAMPLE_TRIGGER,
    }[scope]

    payload_str = st.text_area("Payload JSON", value=json.dumps(default_payload, indent=2), height=280)

    if st.button("📤 Push Context", type="primary"):
        try:
            parsed_payload = json.loads(payload_str)
            code, res = call_api(
                "POST",
                bot_url,
                "/v1/context",
                {
                    "scope": scope,
                    "context_id": context_id,
                    "version": int(version),
                    "payload": parsed_payload,
                    "delivered_at": datetime.now(timezone.utc).isoformat(),
                },
            )
            if code == 200:
                st.success(f"Accepted! {res}")
            else:
                st.error(f"Status {code}: {res}")
        except json.JSONDecodeError as e:
            st.error(f"Invalid JSON: {e}")

# ==============================================================================
# TAB 3: RAW API INSPECTOR
# ==============================================================================
with tab_inspector:
    st.subheader("Last API Request & Response")
    if st.session_state.last_api_log:
        log = st.session_state.last_api_log
        st.markdown(f"**Endpoint:** `{log['endpoint']}` — **Status:** `{log['status_code']}`")
        col_req, col_res = st.columns(2)
        with col_req:
            st.markdown("**Request Body**")
            st.json(log["request"] or {})
        with col_res:
            st.markdown("**Response JSON**")
            st.json(log["response"])
    else:
        st.info("Click any button in the sidebar or tabs to inspect API payloads here.")