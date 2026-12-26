"""Reference implementation of the clothing-support routing rules.

This module mirrors, in plain Python, the decision logic used by the n8n
workflow in ``workflow/clothing-support.workflow.json``.  Keeping the rules in
testable code (instead of only inside workflow nodes) means every routing
decision can be unit-tested before it ever touches a live store.

Design principles
-----------------
1. **The automation never guesses.**  A reply is only auto-sent when the
   intent is recognised with enough confidence *and* an approved knowledge
   base entry covers it.  Everything else goes to a human.
2. **Money and anger always escalate.**  Refund demands, chargebacks,
   complaints and requests for a human are handed off immediately, even if
   the intent classifier is confident.
3. **No order data, no order answer.**  Order-status questions without an
   order number (or without a verified order lookup) are escalated rather
   than answered with a template that pretends to know.
4. **Every decision is logged.**  Each result carries a structured audit
   record with the intent, confidence, matched rule and a redacted copy of
   the message, so failures can be reviewed and the rules improved.
5. **Idempotent by construction.**  A deterministic idempotency key derived
   from channel + conversation + message id lets n8n safely retry webhook
   deliveries without sending duplicate replies.
6. **Order status is disclosed only after identity checks.**  The mock
   Shopify lookup in this demo releases a status only when the order
   number *and* the e-mail on the order both match; a mismatch returns a
   generic refusal that does not confirm whether the order exists.
7. **Handoffs are triaged, and the customer is never left silent.**  Every
   human ticket gets a priority (amount / VIP / damage / refund signals)
   and a customer-facing fallback acknowledgement, including when the
   automation itself fails.

This is a DEMO built with synthetic data.  It contains no client data and
makes no claim about any real store's results.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional


class Intent(str, Enum):
    ORDER_STATUS = "order_status"
    SIZING = "sizing"
    RETURNS_EXCHANGE = "returns_exchange"
    SHIPPING = "shipping"
    PRODUCT_INFO = "product_info"
    COMPLAINT = "complaint"
    HUMAN_REQUEST = "human_request"
    UNKNOWN = "unknown"


class Action(str, Enum):
    AUTO_REPLY = "auto_reply"
    HUMAN_HANDOFF = "human_handoff"


class TicketPriority(str, Enum):
    URGENT = "urgent"
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


# Intents that must never be auto-answered, regardless of confidence.
ALWAYS_ESCALATE = {Intent.COMPLAINT, Intent.HUMAN_REQUEST}

# Minimum classifier confidence required before an auto-reply is allowed.
AUTO_REPLY_MIN_CONFIDENCE = 0.70

# Keyword rules are deliberately small and readable: a store owner should be
# able to audit exactly why a message was routed the way it was.  Each rule
# contributes its weight when any of its phrases appears in the message.
_INTENT_RULES: dict[Intent, tuple[tuple[str, float], ...]] = {
    Intent.HUMAN_REQUEST: (
        ("talk to a human", 1.0),
        ("speak to someone", 1.0),
        ("real person", 1.0),
        ("customer service agent", 1.0),
        ("人工客服", 1.0),
    ),
    Intent.COMPLAINT: (
        ("refund", 0.9),
        ("chargeback", 1.0),
        ("damaged", 0.8),
        ("wrong item", 0.8),
        ("never arrived", 0.8),
        ("投诉", 1.0),
        ("退款", 0.9),
    ),
    Intent.ORDER_STATUS: (
        ("where is my order", 1.0),
        ("order status", 1.0),
        ("tracking", 0.8),
        ("track my", 0.8),
        ("订单", 0.7),
        ("物流", 0.8),
    ),
    Intent.RETURNS_EXCHANGE: (
        ("return", 0.8),
        ("exchange", 0.8),
        ("send it back", 0.9),
        ("swap for", 0.7),
        ("退货", 0.9),
        ("换货", 0.9),
    ),
    Intent.SIZING: (
        ("size", 0.7),
        ("sizing", 0.9),
        ("does it run small", 1.0),
        ("does it run large", 1.0),
        ("尺码", 0.9),
    ),
    Intent.SHIPPING: (
        ("shipping cost", 1.0),
        ("delivery time", 0.9),
        ("how long does delivery", 1.0),
        ("ship to", 0.7),
        ("运费", 0.9),
    ),
    Intent.PRODUCT_INFO: (
        ("material", 0.8),
        ("fabric", 0.8),
        ("in stock", 0.8),
        ("restock", 0.8),
        ("材质", 0.9),
    ),
}

_ORDER_NUMBER_RE = re.compile(r"\b(?:order\s*#?\s*)?(\d{4,})\b", re.IGNORECASE)
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE_RE = re.compile(r"\+?\d[\d\s-]{7,}\d")


def redact_pii(text: str) -> str:
    """Mask e-mail addresses and phone-like numbers before logging."""
    text = _EMAIL_RE.sub("[email]", text)
    return _PHONE_RE.sub("[phone]", text)


def extract_order_number(text: str) -> Optional[str]:
    match = _ORDER_NUMBER_RE.search(text)
    return match.group(1) if match else None


def classify(text: str) -> tuple[Intent, float, list[str]]:
    """Return (intent, confidence 0..1, matched phrases).

    Confidence is the winning rule weight discounted when a second intent
    also matches strongly — an ambiguous message should score lower than a
    clean one, because ambiguity is exactly when automation should stop.
    """
    lowered = text.lower()
    scores: dict[Intent, float] = {}
    matched: dict[Intent, list[str]] = {}
    for intent, rules in _INTENT_RULES.items():
        for phrase, weight in rules:
            if phrase in lowered:
                scores[intent] = max(scores.get(intent, 0.0), weight)
                matched.setdefault(intent, []).append(phrase)
    if not scores:
        return Intent.UNKNOWN, 0.0, []
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    # Escalation intents win over every auto-reply intent. Otherwise a
    # message such as "Does it run small? I want a refund" could be
    # classified as sizing (1.00) and auto-answered while the refund
    # request (0.90) was silently ignored.
    escalating = [item for item in ranked if item[0] in ALWAYS_ESCALATE]
    best_intent, best_score = escalating[0] if escalating else ranked[0]
    confidence = best_score
    other_scores = [score for intent, score in ranked if intent is not best_intent]
    if other_scores and max(other_scores) >= round(best_score - 0.1, 3):
        confidence = round(best_score * 0.75, 3)  # ambiguous: discount
    return best_intent, confidence, matched[best_intent]


@dataclass(frozen=True)
class KnowledgeEntry:
    intent: Intent
    answer: str
    requires_order_number: bool = False


@dataclass
class RoutingResult:
    action: Action
    intent: Intent
    confidence: float
    reason: str
    reply: Optional[str] = None
    order_number: Optional[str] = None
    idempotency_key: str = ""
    audit: dict[str, Any] = field(default_factory=dict)
    # Handoff triage: set only when a human ticket is created.
    priority: Optional[TicketPriority] = None
    # Customer-facing acknowledgement for handoffs/failures, so the
    # customer hears something honest instead of silence.  This is not
    # an answer to their question and never contains order data.
    fallback_reply: Optional[str] = None
    order_verified: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["action"] = self.action.value
        data["intent"] = self.intent.value
        data["priority"] = self.priority.value if self.priority else None
        return data


def load_knowledge_base(path: str | Path) -> dict[Intent, KnowledgeEntry]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return {
        Intent(item["intent"]): KnowledgeEntry(
            intent=Intent(item["intent"]),
            answer=item["answer"],
            requires_order_number=bool(item.get("requires_order_number", False)),
        )
        for item in raw
    }


# ---------------------------------------------------------------------------
# Mock Shopify order lookup (synthetic data only)
#
# This stands in for the Shopify Admin API "get order" call a production
# workflow would make.  The security rule is the point of the demo: a
# status is released only when BOTH the order number and the e-mail on
# the order match what the customer supplied.  Any mismatch returns the
# same generic failure, so the bot never confirms whether an order
# number exists -- that would leak other customers' order data.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MockOrder:
    order_number: str
    email: str
    status: str  # e.g. "shipped", "delivered", "processing"
    status_detail: str  # human-readable synthetic detail
    total_usd: float = 0.0
    customer_tier: str = "standard"


class MockShopifyOrderStore:
    """In-memory stand-in for a Shopify order lookup.  Demo data only."""

    def __init__(self, orders: Iterable[MockOrder]) -> None:
        self._by_number = {order.order_number: order for order in orders}

    @classmethod
    def from_json(cls, path: str | Path) -> "MockShopifyOrderStore":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(
            MockOrder(
                order_number=str(item["order_number"]),
                email=str(item["email"]),
                status=str(item["status"]),
                status_detail=str(item["status_detail"]),
                total_usd=float(item.get("total_usd", 0.0)),
                customer_tier=str(item.get("customer_tier", "standard")),
            )
            for item in raw
        )

    def lookup(
        self, order_number: Optional[str], email: Optional[str]
    ) -> Optional[MockOrder]:
        """Return the order only if number AND e-mail both match."""
        if not order_number or not email:
            return None
        order = self._by_number.get(str(order_number).strip())
        if order is None:
            return None
        if order.email.strip().lower() != email.strip().lower():
            return None
        return order


def extract_email(text: str) -> Optional[str]:
    match = _EMAIL_RE.search(text)
    return match.group(0) if match else None


# ---------------------------------------------------------------------------
# Handoff triage + customer fallback
# ---------------------------------------------------------------------------

# Signals that something is physically wrong with a delivered order.
_DAMAGE_SIGNALS = ("damaged", "wrong item", "never arrived", "broken", "torn")
# Order value at/above which a ticket jumps the queue (demo threshold).
HIGH_VALUE_USD = 100.0


def compute_ticket_priority(
    text: str,
    intent: Intent,
    *,
    customer_tier: str = "standard",
    order_total_usd: Optional[float] = None,
) -> TicketPriority:
    """Grade a human ticket from amount / VIP / damage / refund signals.

    urgent: chargeback, or a damaged/wrong/missing order that is also
            high-value or from a VIP customer.
    high:   any complaint (refund included), or VIP / high-value ticket.
    low:    routine information questions a human only handles because
            no approved answer exists yet.
    normal: everything else (human requests, unknowns, low confidence).
    """
    lowered = text.lower()
    damaged = any(signal in lowered for signal in _DAMAGE_SIGNALS)
    vip = customer_tier.strip().lower() == "vip"
    high_value = order_total_usd is not None and order_total_usd >= HIGH_VALUE_USD
    if "chargeback" in lowered:
        return TicketPriority.URGENT
    if intent is Intent.COMPLAINT and damaged and (vip or high_value):
        return TicketPriority.URGENT
    if intent is Intent.COMPLAINT or vip or high_value:
        return TicketPriority.HIGH
    if intent in (Intent.SIZING, Intent.SHIPPING, Intent.PRODUCT_INFO,
                  Intent.RETURNS_EXCHANGE):
        return TicketPriority.LOW
    return TicketPriority.NORMAL


_FALLBACK_BY_PRIORITY = {
    TicketPriority.URGENT: (
        "I'm sorry about this -- I've flagged your message as urgent and a "
        "teammate will pick it up first. You don't need to repeat anything."
    ),
    TicketPriority.HIGH: (
        "Thanks for flagging this. I've passed it to a teammate as a "
        "priority and they'll reply here shortly."
    ),
    TicketPriority.NORMAL: (
        "Thanks for your message. A teammate will reply here shortly -- "
        "I've passed along everything you wrote."
    ),
    TicketPriority.LOW: (
        "Thanks for asking. I don't have an approved answer for that yet, "
        "so a teammate will reply here shortly."
    ),
}

# Sent when the automation itself errors, so a system failure never
# leaves the customer staring at silence.
SYSTEM_FAILURE_FALLBACK = (
    "Sorry -- something went wrong on our side just now. Your message "
    "has been saved and a teammate will reply here shortly."
)


def fallback_reply_for(priority: TicketPriority) -> str:
    return _FALLBACK_BY_PRIORITY[priority]


def idempotency_key(channel: str, conversation_id: str, message_id: str) -> str:
    digest = hashlib.sha256(
        f"{channel}:{conversation_id}:{message_id}".encode("utf-8")
    ).hexdigest()
    return digest[:24]


def route_message(
    text: str,
    knowledge_base: Mapping[Intent, KnowledgeEntry],
    *,
    channel: str = "demo",
    conversation_id: str = "demo-conversation",
    message_id: str = "demo-message",
    order_lookup_verified: bool = False,
    order_store: Optional[MockShopifyOrderStore] = None,
    customer_email: Optional[str] = None,
    customer_tier: str = "standard",
    order_total_usd: Optional[float] = None,
) -> RoutingResult:
    """Decide whether ``text`` may be auto-answered or needs a human.

    Order-status answers are gated three ways: an order number, the
    e-mail on the order, and a successful lookup.  Pass ``order_store``
    (the mock Shopify lookup) to run that check here; the legacy
    ``order_lookup_verified`` flag models an external lookup that has
    already succeeded.  With neither, order questions are escalated:
    the workflow must never invent a delivery status.
    """
    intent, confidence, phrases = classify(text)
    order_number = extract_order_number(text)
    email = customer_email or extract_email(text)
    key = idempotency_key(channel, conversation_id, message_id)
    priority = compute_ticket_priority(
        text, intent, customer_tier=customer_tier,
        order_total_usd=order_total_usd,
    )

    def result(
        action: Action,
        reason: str,
        reply: Optional[str] = None,
        order_verified: bool = False,
    ) -> RoutingResult:
        handoff = action is Action.HUMAN_HANDOFF
        return RoutingResult(
            action=action,
            intent=intent,
            confidence=confidence,
            reason=reason,
            reply=reply,
            order_number=order_number,
            idempotency_key=key,
            priority=priority if handoff else None,
            fallback_reply=fallback_reply_for(priority) if handoff else None,
            order_verified=order_verified,
            audit={
                "channel": channel,
                "conversation_id": conversation_id,
                "message_id": message_id,
                "matched_phrases": phrases,
                "message_redacted": redact_pii(text),
                "order_lookup_verified": order_lookup_verified,
                "order_verified": order_verified,
                "priority": priority.value if handoff else None,
            },
        )

    if intent in ALWAYS_ESCALATE:
        return result(Action.HUMAN_HANDOFF, f"{intent.value} always escalates")
    if intent is Intent.UNKNOWN:
        return result(Action.HUMAN_HANDOFF, "intent not recognised")
    if confidence < AUTO_REPLY_MIN_CONFIDENCE:
        return result(
            Action.HUMAN_HANDOFF,
            f"confidence {confidence:.2f} below {AUTO_REPLY_MIN_CONFIDENCE:.2f}",
        )
    entry = knowledge_base.get(intent)
    if entry is None:
        return result(Action.HUMAN_HANDOFF, "no approved knowledge-base entry")
    if entry.requires_order_number and not order_number:
        return result(Action.HUMAN_HANDOFF, "order number missing")
    if intent is Intent.ORDER_STATUS:
        if order_store is not None:
            if not email:
                return result(
                    Action.HUMAN_HANDOFF,
                    "order verification details missing",
                )
            order = order_store.lookup(order_number, email)
            if order is None:
                # Generic on purpose: never confirm the order exists.
                return result(
                    Action.HUMAN_HANDOFF,
                    "order verification failed; refusing to disclose status",
                )
            reply = (
                f"Thanks for checking in. Order {order.order_number} is "
                f"{order.status}: {order.status_detail} If anything looks "
                f"wrong, reply here and a teammate will help."
            )
            return result(
                Action.AUTO_REPLY,
                "order verified against mock Shopify lookup",
                reply,
                order_verified=True,
            )
        if not order_lookup_verified:
            return result(
                Action.HUMAN_HANDOFF,
                "order lookup not verified; refusing to invent a status",
            )
    reply = entry.answer
    if order_number:
        reply = reply.replace("{order_number}", order_number)
    return result(
        Action.AUTO_REPLY,
        "approved answer, confidence sufficient",
        reply,
        order_verified=bool(
            intent is Intent.ORDER_STATUS and order_lookup_verified
        ),
    )


def route_batch(
    messages: Iterable[Mapping[str, Any]],
    knowledge_base: Mapping[Intent, KnowledgeEntry],
    *,
    order_store: Optional[MockShopifyOrderStore] = None,
) -> list[RoutingResult]:
    return [
        route_message(
            str(message["text"]),
            knowledge_base,
            channel=str(message.get("channel", "demo")),
            conversation_id=str(message.get("conversation_id", "demo")),
            message_id=str(message.get("message_id", index)),
            order_lookup_verified=bool(message.get("order_lookup_verified", False)),
            order_store=order_store,
            customer_email=message.get("customer_email"),
            customer_tier=str(message.get("customer_tier", "standard")),
            order_total_usd=message.get("order_total_usd"),
        )
        for index, message in enumerate(messages)
    ]


def summarise(results: Iterable[RoutingResult]) -> dict[str, Any]:
    results = list(results)
    auto = sum(1 for r in results if r.action is Action.AUTO_REPLY)
    return {
        "total": len(results),
        "auto_reply": auto,
        "human_handoff": len(results) - auto,
        "auto_reply_rate": round(auto / len(results), 3) if results else 0.0,
        "by_intent": {
            intent.value: sum(1 for r in results if r.intent is intent)
            for intent in Intent
            if any(r.intent is intent for r in results)
        },
        "by_priority": {
            priority.value: sum(1 for r in results if r.priority is priority)
            for priority in TicketPriority
            if any(r.priority is priority for r in results)
        },
    }
