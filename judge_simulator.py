import os
import time
import json
import uuid
import re
from datetime import datetime, timezone
from typing import Any, Optional

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

load_dotenv()

app = FastAPI(title="Magicpin Vera Merchant Assistant", version="1.0.0")
START_TIME = time.time()

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

TEAM_NAME = os.getenv("TEAM_NAME", "Vera Candidate")
TEAM_MEMBERS = [x.strip() for x in os.getenv("TEAM_MEMBERS", "Candidate").split(",") if x.strip()]
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "")
BOT_VERSION = os.getenv("BOT_VERSION", "1.0.0")

# Context is stored by (scope, context_id). This is intentionally in-memory
# because the challenge says the judge will keep the process alive during a run.
contexts: dict[tuple[str, str], dict[str, Any]] = {}
conversations: dict[str, dict[str, Any]] = {}
sent_suppressions: set[str] = set()


class ContextRequest(BaseModel):
    scope: str
    context_id: str
    version: int = Field(ge=1)
    payload: dict[str, Any]
    delivered_at: Optional[str] = None


class TickRequest(BaseModel):
    now: str
    available_triggers: list[str] = Field(default_factory=list)


class ReplyRequest(BaseModel):
    conversation_id: str
    merchant_id: Optional[str] = None
    customer_id: Optional[str] = None
    from_role: str
    message: str
    received_at: Optional[str] = None
    turn_number: int = 1


def get_payload(scope: str, context_id: Optional[str]) -> Optional[dict]:
    if not context_id:
        return None
    item = contexts.get((scope, context_id))
    return item.get("payload") if item else None


def counts_by_scope() -> dict:
    counts = {"category": 0, "merchant": 0, "customer": 0, "trigger": 0}
    for scope, _ in contexts:
        counts[scope] = counts.get(scope, 0) + 1
    return counts


def safe_json(data: Any, limit: int = 14000) -> str:
    text = json.dumps(data, ensure_ascii=False, default=str)
    return text[:limit]


def fallback_message(category: dict, merchant: dict, trigger: dict, customer: Optional[dict]) -> dict:
    """Deterministic fallback: never depends on invented facts."""
    kind = str(trigger.get("kind", "update"))
    name = merchant.get("identity", {}).get("name", "there")
    perf = merchant.get("performance", {})
    payload = trigger.get("payload", {})
    offers = merchant.get("offers", [])
    active_offer = next((o for o in offers if str(o.get("status", "")).lower() == "active"), None)
    peer = category.get("peer_stats", {})
    ctr = perf.get("ctr")
    peer_ctr = peer.get("avg_ctr")
    cta = "open_ended"
    send_as = "vera"

    if customer:
        consent = customer.get("consent", {})
        scopes = consent.get("scope", []) or []
        if not consent.get("opted_in_at") or not scopes:
            return {
                "body": "",
                "cta": "none",
                "send_as": "merchant_on_behalf",
                "suppression_key": trigger.get("suppression_key", ""),
                "rationale": "Customer outreach skipped because consent context is missing."
            }
        cname = customer.get("identity", {}).get("name", "there")
        language = str(customer.get("identity", {}).get("language_pref", ""))
        lang_hint = " (Hindi-English)" if "hi" in language.lower() else ""
        if kind in ("recall_due", "customer_lapsed_soft", "customer_lapsed_hard", "trial_followup", "appointment_tomorrow"):
            slots = payload.get("available_slots") or payload.get("next_session_options") or []
            slot_text = ", ".join(str(s.get("label")) for s in slots[:2] if s.get("label"))
            service = payload.get("service_due", "your next visit")
            body = f"Hi {cname}, this is {name}. A reminder about {service.replace('_', ' ')}."
            if slot_text:
                body += f" We have these options: {slot_text}."
            if active_offer:
                body += f" {active_offer.get('title')} is currently active."
            body += " Would you like us to help arrange a suitable time?"
        else:
            body = f"Hi {cname}, this is {name}. We wanted to share a relevant update with you. Reply if you'd like more details."
        return {
            "body": body,
            "cta": "open_ended",
            "send_as": "merchant_on_behalf",
            "suppression_key": trigger.get("suppression_key", ""),
            "rationale": f"Customer-facing follow-up based on the supplied {kind} trigger and customer context{lang_hint}."
        }

    if kind in ("perf_dip", "seasonal_perf_dip"):
        metric = payload.get("metric", "performance")
        delta = payload.get("delta_pct")
        if delta is None:
            delta = perf.get("delta_7d", {}).get(f"{metric}_pct")
        if delta is not None:
            pct = round(abs(float(delta)) * 100)
            direction = "down" if float(delta) < 0 else "up"
            body = f"{name}, your {metric} is {pct}% {direction} over {payload.get('window', 'the recent period')}."
        else:
            body = f"{name}, there's a change in your recent {metric} performance."
        if kind == "seasonal_perf_dip" and payload.get("is_expected_seasonal"):
            body += " The context notes this may be seasonal, so I wouldn't overreact."
        elif ctr is not None and peer_ctr is not None:
            body += f" Your CTR is {float(ctr)*100:.1f}% versus the category benchmark of {float(peer_ctr)*100:.1f}%."
        body += " Want me to suggest one focused improvement?"
    elif kind == "research_digest":
        item_id = payload.get("top_item_id")
        digest = next((d for d in category.get("digest", []) if d.get("id") == item_id), None)
        if digest:
            body = f"{name}, a relevant category update: {digest.get('title', 'new research is available')}."
            if digest.get("source"):
                body += f" Source: {digest['source']}."
        else:
            body = f"{name}, there's a new research update relevant to {category.get('slug', 'your category')}."
        body += " Want me to share the key takeaways?"
    elif kind == "regulation_change":
        body = f"{name}, there's a regulatory update relevant to your category."
        deadline = payload.get("deadline_iso")
        if deadline:
            body += f" The supplied deadline is {deadline}."
        body += " Would you like a concise checklist of the changes?"
    elif kind in ("curious_ask_due", "scheduled_recurring"):
        body = f"{name}, quick question: which service or offering is getting the most customer interest this week? I can use your answer to suggest a focused campaign."
    elif kind in ("renewal_due",):
        days = payload.get("days_remaining")
        body = f"{name}, your {payload.get('plan', merchant.get('subscription', {}).get('plan', 'current'))} plan renewal is approaching"
        if days is not None:
            body += f" in {days} days"
        body += ". Would you like me to summarize the renewal details?"
    elif kind in ("review_theme_emerged",):
        body = f"{name}, {payload.get('occurrences_30d', 'Some')} recent reviews mention {payload.get('theme', 'a recurring theme')}."
        if payload.get("common_quote"):
            body += f' One example: "{payload["common_quote"]}".'
        body += " Want me to draft a practical response and improvement plan?"
    elif kind in ("milestone_reached",):
        body = f"{name}, you're approaching the {payload.get('milestone_value', 'next')} {payload.get('metric', 'milestone')} mark (currently {payload.get('value_now', 'nearby')}). Want a simple plan to reach it?"
    elif kind in ("festival_upcoming", "ipl_match_today"):
        event = payload.get("festival") or payload.get("match") or "an upcoming local event"
        body = f"{name}, {event} is coming up. Want me to suggest a campaign using an offer you already have?"
        if active_offer:
            body = f"{name}, {event} is coming up. Your active offer is {active_offer.get('title')}. Want me to draft a campaign around it?"
    elif kind in ("competitor_opened",):
        body = f"{name}, there's a new competitor signal in your local market. Want me to summarize the supplied details and suggest how to differentiate your listing?"
    elif kind in ("active_planning_intent",):
        topic = payload.get("intent_topic", "your plan").replace("_", " ")
        body = f"{name}, following up on your interest in {topic}. I can turn this into a practical first draft. Shall I prepare it?"
    elif kind in ("winback_eligible", "dormant_with_vera"):
        body = f"{name}, I noticed an opportunity to re-engage customers. "
        lapsed = merchant.get("customer_aggregate", {}).get("lapsed_180d_plus")
        if lapsed is not None:
            body += f"You have {lapsed} customers in the 180-day-plus lapsed segment. "
        body += "Would you like a simple win-back message using an existing offer?"
    else:
        body = f"{name}, I have an update related to {kind.replace('_', ' ')}. Would you like me to share a practical next step?"

    return {
        "body": body,
        "cta": cta,
        "send_as": send_as,
        "suppression_key": trigger.get("suppression_key", ""),
        "rationale": f"Selected a {kind} message using the supplied merchant, category and trigger facts."
    }


async def groq_json(system_prompt: str, user_payload: dict, fallback: dict) -> dict:
    if not GROQ_API_KEY:
        return fallback
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    payload = {
        "model": GROQ_MODEL,
        "temperature": 0.2,
        "max_tokens": 500,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": safe_json(user_payload)}
        ]
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0)) as client:
            response = await client.post(GROQ_URL, headers=headers, json=payload)
            response.raise_for_status()
            result = response.json()["choices"][0]["message"]["content"]
            parsed = json.loads(result)
            return parsed if isinstance(parsed, dict) else fallback
    except Exception as exc:
        print(f"Groq call failed; using deterministic fallback: {type(exc).__name__}: {exc}")
        return fallback


COMPOSE_SYSTEM = """
You are Vera, a thoughtful business growth colleague for Indian local merchants.
Create ONE concise WhatsApp message using only facts in the supplied JSON.
Never invent statistics, prices, research, competitors, deadlines, offers or availability.
Use the category voice and taboos. Match the merchant/customer language preference where feasible.
Use a specific verified fact and one low-friction next step. Avoid hype and long greetings.
For customer-facing messages, send_as must be merchant_on_behalf and check consent;
never make medical guarantees or disclose private merchant analytics to customers.
For merchant-facing messages, send_as must be vera.
Return ONLY valid JSON with keys: body, cta, send_as, suppression_key, rationale.
cta must be one of: binary_yes_stop, open_ended, none.
If there is no consent for customer outreach, return empty body and cta none.
"""


async def compose_message(category: dict, merchant: dict, trigger: dict,
                          customer: Optional[dict]) -> dict:
    fallback = fallback_message(category, merchant, trigger, customer)
    result = await groq_json(COMPOSE_SYSTEM, {
        "category": category,
        "merchant": merchant,
        "trigger": trigger,
        "customer": customer
    }, fallback)

    body = str(result.get("body", "")).strip()
    if not body:
        return fallback
    send_as = "merchant_on_behalf" if customer else "vera"
    cta = result.get("cta", fallback.get("cta", "open_ended"))
    if cta not in ("binary_yes_stop", "open_ended", "none"):
        cta = "open_ended"
    # Basic safety: don't allow the LLM to invent the sender identity.
    return {
        "body": body[:1800],
        "cta": cta,
        "send_as": send_as,
        "suppression_key": str(trigger.get("suppression_key") or result.get("suppression_key") or ""),
        "rationale": str(result.get("rationale") or fallback["rationale"])[:500]
    }


REPLY_SYSTEM = """
You are Vera, continuing an existing WhatsApp conversation with a local merchant.
Classify the incoming message and choose exactly one action.
- If they say stop, unsubscribe, don't message, not interested, or a clear hard no: action=end.
- If it is an automated acknowledgement (out of office, thanks for contacting, business hours, menu, repeated bot text): action=wait with 1800 seconds.
- If they ask for time or say later: action=wait (1800 to 86400 seconds).
- If they show clear interest / say yes / go ahead: action=send and advance the task immediately with a concrete next step. Do not restart the pitch or ask unnecessary questions.
- If they ask a relevant question: answer only from supplied context and conversation history.
- If hostile or unrelated: politely close with action=end or wait.
Return JSON only. Keys: action, body (only for send), cta (for send), wait_seconds (for wait), rationale.
action must be send, wait, or end.
"""


def classify_reply_locally(message: str) -> dict:
    msg = message.lower().strip()
    if re.search(r"\b(stop|unsubscribe|don't message|do not message|not interested|no thanks|remove me)\b", msg):
        return {"action": "end", "rationale": "Respecting the merchant's opt-out or clear refusal."}
    if any(x in msg for x in ["out of office", "office hours", "thanks for contacting", "we are closed", "automated response", "auto-reply"]):
        return {"action": "wait", "wait_seconds": 1800, "rationale": "Likely automated response; avoiding an unnecessary follow-up."}
    if any(x in msg for x in ["later", "busy", "not now", "call tomorrow", "remind me"]):
        return {"action": "wait", "wait_seconds": 3600, "rationale": "Merchant requested a later follow-up."}
    if any(x in msg for x in ["yes", "yeah", "sure", "go ahead", "please do", "send it", "let's do", "lets do", "interested"]):
        return {"action": "send", "body": "Great — I'll prepare the next step using the details already available. Is there one specific detail you'd like me to prioritize?", "cta": "open_ended", "rationale": "Acknowledged the merchant's interest and moved directly to execution."}
    return {"action": "send", "body": "Thanks for sharing that. I’ll use this to tailor the next step. What would be most useful to address first?", "cta": "open_ended", "rationale": "Acknowledged the reply and asked one relevant clarifying question."}


@app.get("/")
async def root():
    return {"service": "Magicpin Vera Bot", "docs": "/docs", "health": "/v1/healthz"}


@app.get("/v1/healthz")
async def healthz():
    return {
        "status": "ok",
        "uptime_seconds": int(time.time() - START_TIME),
        "contexts_loaded": counts_by_scope()
    }


@app.get("/v1/metadata")
async def metadata():
    return {
        "team_name": TEAM_NAME,
        "team_members": TEAM_MEMBERS,
        "model": f"Groq/{GROQ_MODEL}",
        "approach": "Context-aware trigger routing with rule-based safeguards and Groq LLM message composition",
        "contact_email": CONTACT_EMAIL,
        "version": BOT_VERSION,
        "submitted_at": datetime.now(timezone.utc).isoformat()
    }


@app.post("/v1/context")
async def push_context(body: ContextRequest):
    if body.scope not in {"category", "merchant", "customer", "trigger"}:
        return JSONResponse(status_code=400, content={
            "accepted": False, "reason": "invalid_scope",
            "details": "scope must be category, merchant, customer, or trigger"
        })
    key = (body.scope, body.context_id)
    current = contexts.get(key)
    if current and body.version < current["version"]:
        return JSONResponse(status_code=409, content={
            "accepted": False, "reason": "stale_version",
            "current_version": current["version"]
        })
    if current and body.version == current["version"]:
        return {
            "accepted": True,
            "ack_id": f"ack_{body.context_id}_v{body.version}",
            "stored_at": datetime.now(timezone.utc).isoformat(),
            "duplicate": True
        }
    contexts[key] = {"version": body.version, "payload": body.payload}
    return {
        "accepted": True,
        "ack_id": f"ack_{body.context_id}_v{body.version}",
        "stored_at": datetime.now(timezone.utc).isoformat()
    }


@app.post("/v1/tick")
async def tick(body: TickRequest):
    actions = []
    now = datetime.fromisoformat(body.now.replace("Z", "+00:00"))
    for trigger_id in body.available_triggers:
        if len(actions) >= 20:
            break
        trigger = get_payload("trigger", trigger_id)
        if not trigger:
            continue
        # Trigger payloads normally include their id; use context_id as a safe fallback.
        trigger = dict(trigger)
        trigger.setdefault("id", trigger_id)

        expires = trigger.get("expires_at")
        if expires:
            try:
                exp_dt = datetime.fromisoformat(str(expires).replace("Z", "+00:00"))
                if exp_dt < now:
                    continue
            except ValueError:
                pass

        merchant_id = trigger.get("merchant_id")
        customer_id = trigger.get("customer_id")
        merchant = get_payload("merchant", merchant_id)
        if not merchant:
            continue
        category_slug = merchant.get("category_slug") or trigger.get("payload", {}).get("category")
        category = get_payload("category", category_slug)
        if not category:
            continue

        customer = get_payload("customer", customer_id) if customer_id else None
        if trigger.get("scope") == "customer" and not customer:
            continue
        if customer:
            consent = customer.get("consent", {})
            if not consent.get("opted_in_at") or not consent.get("scope"):
                continue

        suppression = str(trigger.get("suppression_key") or trigger_id)
        if suppression in sent_suppressions:
            continue

        composed = await compose_message(category, merchant, trigger, customer)
        if not composed.get("body"):
            continue

        conv_id = f"conv_{uuid.uuid4().hex[:16]}"
        # Initial outbound is a pre-approved template per challenge requirements.
        template_name = "vera_customer_template_v1" if customer else "vera_merchant_template_v1"
        params = [merchant.get("identity", {}).get("name", "merchant"), composed["body"]]
        action = {
            "conversation_id": conv_id,
            "merchant_id": merchant_id,
            "customer_id": customer_id,
            "send_as": composed["send_as"],
            "trigger_id": trigger_id,
            "template_name": template_name,
            "template_params": params,
            "body": composed["body"],
            "cta": composed["cta"],
            "suppression_key": suppression,
            "rationale": composed["rationale"]
        }
        actions.append(action)
        sent_suppressions.add(suppression)
        conversations[conv_id] = {
            "merchant_id": merchant_id,
            "customer_id": customer_id,
            "history": [{"role": "vera", "body": composed["body"]}],
            "last_sent": composed["body"],
            "turns": 0,
            "ended": False
        }
    return {"actions": actions}


@app.post("/v1/reply")
async def reply(body: ReplyRequest):
    state = conversations.setdefault(body.conversation_id, {
        "merchant_id": body.merchant_id,
        "customer_id": body.customer_id,
        "history": [],
        "last_sent": "",
        "turns": 0,
        "ended": False
    })
    if state.get("ended"):
        return {"action": "end", "rationale": "This conversation has already been closed."}

    state["history"].append({"role": body.from_role, "body": body.message})
    state["turns"] = state.get("turns", 0) + 1

    msg = body.message.strip()
    normalized = re.sub(r"\s+", " ", msg.lower())
    previous_same = sum(
        1 for item in state["history"]
        if item.get("role") == body.from_role
        and re.sub(r"\s+", " ", str(item.get("body", "")).lower()) == normalized
    )
    if previous_same >= 3:
        result = {"action": "wait", "wait_seconds": 3600, "rationale": "Repeated identical reply detected; treating it as an automated response."}
    else:
        fallback = classify_reply_locally(msg)
        context = {
            "incoming_message": msg,
            "conversation_history": state["history"][-8:],
            "merchant": get_payload("merchant", body.merchant_id),
            "customer": get_payload("customer", body.customer_id)
        }
        result = await groq_json(REPLY_SYSTEM, context, fallback)

    action = result.get("action", "wait")
    if action not in {"send", "wait", "end"}:
        action = "wait"
    if action == "end":
        state["ended"] = True
        return {"action": "end", "rationale": str(result.get("rationale", "Closing the conversation."))[:500]}
    if action == "wait":
        wait = result.get("wait_seconds", 1800)
        try:
            wait = max(60, min(int(wait), 86400))
        except (TypeError, ValueError):
            wait = 1800
        return {"action": "wait", "wait_seconds": wait, "rationale": str(result.get("rationale", "Waiting before following up."))[:500]}

    response_body = str(result.get("body", "")).strip()
    if not response_body:
        response_body = fallback.get("body", "Thanks. I'll take the next step using the information available.")
    state["history"].append({"role": "vera", "body": response_body})
    state["last_sent"] = response_body
    return {
        "action": "send",
        "body": response_body[:1800],
        "cta": result.get("cta", "open_ended") if result.get("cta") in ("binary_yes_stop", "open_ended", "none") else "open_ended",
        "rationale": str(result.get("rationale", "Responded to the merchant's latest message."))[:500]
    }


@app.post("/v1/teardown")
async def teardown():
    contexts.clear()
    conversations.clear()
    sent_suppressions.clear()
    return {"ok": True, "cleared": True}
