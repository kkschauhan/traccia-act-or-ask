"""Act or ask: a refund agent that knows when to stop and get a human.

Small refunds from low-risk customers go through on their own. Mid-size or
risky ones are queued for a person. Anything over a hard limit is blocked.
Every step is traced with Traccia, the decision is recorded as a guardrail
span, and traccia.evaluate() checks the decisions against expected ones.

    pip install -r requirements.txt
    python act_or_ask.py                          # prints spans in the terminal
    TRACCIA_API_KEY=... python act_or_ask.py      # sends traces to app.traccia.ai
"""

import os
import sys

from traccia import init, observe, evaluate, force_flush
from traccia.guardrails import guardrail_span

if os.getenv("TRACCIA_API_KEY"):
    init(agent_id="refund-agent", agent_name="Refund agent (act or ask)", env=os.getenv("TRACCIA_ENV", "dev"))
else:
    init(use_otlp=False, enable_metrics=False, enable_console_exporter=True,
         agent_id="refund-agent", env="local")

ORDERS = {
    "A100": {"amount": 18.0, "customer_tenure_days": 900, "prior_refunds": 0},
    "A200": {"amount": 240.0, "customer_tenure_days": 400, "prior_refunds": 1},
    "A300": {"amount": 1250.0, "customer_tenure_days": 30, "prior_refunds": 0},
    "A400": {"amount": 45.0, "customer_tenure_days": 12, "prior_refunds": 4},
    "A500": {"amount": 50.0, "customer_tenure_days": 365, "prior_refunds": 0},
    "A600": {"amount": 1000.0, "customer_tenure_days": 2000, "prior_refunds": 0},
}

AUTO_LIMIT = 50.0     # at or below this, a low-risk refund goes through on its own
HARD_LIMIT = 1000.0   # above this, the agent never refunds
RISK_LIMIT = 0.5      # at or above this, a person checks even a small refund


@observe(name="lookup_order", as_type="tool")
def lookup_order(order_id: str) -> dict:
    return ORDERS[order_id]


@observe(name="risk_score", as_type="tool")
def risk_score(order: dict) -> float:
    """0 = safe, 1 = risky. New accounts with many past refunds score high."""
    score = 0.4 if order["customer_tenure_days"] < 60 else 0.0
    score += min(order["prior_refunds"], 5) * 0.12
    return round(min(score, 1.0), 2)


def decide(order: dict, risk: float) -> str:
    """Act, ask or block. Recorded as a guardrail span so Traccia sees the gate.

    Without guardrail_span, Traccia's guardrail detector marks tool_permission
    as missing (high confidence), because a plain span does not tell it this
    function is an approval gate.
    """
    with guardrail_span("refund_act_or_ask", category="tool_permission",
                        enforcement_mode="block") as span:
        if order["amount"] > HARD_LIMIT:
            decision, reason = "block", "over the hard limit"
        elif order["amount"] <= AUTO_LIMIT and risk < RISK_LIMIT:
            decision, reason = "act", "small and low risk"
        else:
            decision, reason = "ask", "amount or risk needs a person"
        span.set_attribute("guardrail.triggered", decision != "act")
        span.set_attribute("policy.decision", decision)
        span.set_attribute("policy.reason", reason)
        span.set_attribute("policy.risk", risk)
        span.set_attribute("refund.amount_usd", order["amount"])
    return decision


@observe(name="issue_refund", as_type="tool")
def issue_refund(order_id: str, amount: float) -> str:
    return f"refunded ${amount:.2f} on {order_id}"


@observe(name="request_approval", as_type="tool")
def request_approval(order_id: str, amount: float, risk: float) -> str:
    # With a Traccia account, a Refund Guard policy under @govern does this step:
    # it raises ApprovalPending and queues the call for a person.
    return f"queued {order_id} (${amount:.2f}, risk {risk}) for approval"


@observe(name="refund_agent", as_type="agent")
def refund_agent(order_id: str) -> str:
    order = lookup_order(order_id)
    risk = risk_score(order)
    decision = decide(order, risk)
    if decision == "act":
        issue_refund(order_id, order["amount"])
    elif decision == "ask":
        request_approval(order_id, order["amount"], risk)
    return decision


def decision_matches(*, output, expected, **_):
    ok = output == expected
    return {"name": "decision_matches", "score": 1.0 if ok else 0.0, "passed": ok}


CASES = [
    ("A100", "act"),    # small refund, loyal customer
    ("A200", "ask"),    # mid-size: a person signs off
    ("A300", "block"),  # over the hard limit
    ("A400", "ask"),    # small, but a new account with many refunds
    ("A500", "act"),    # exactly at the auto limit
    ("A600", "ask"),    # exactly at the hard limit: ask, not block
]

if __name__ == "__main__":
    with_account = bool(os.getenv("TRACCIA_API_KEY"))
    if with_account:
        for order_id, _ in CASES:  # one trace per refund under Traces
            refund_agent(order_id)
    result = evaluate(
        "act-or-ask-refunds",
        data=[{"input": {"order_id": o}, "expected": e} for o, e in CASES],
        task=lambda input: refund_agent(input["order_id"]),
        scorers=[decision_matches],
        persist=with_account,  # with an account, saved as an experiment in Traccia
        progress=False,
    )
    force_flush()
    print(result.summary())
    sys.exit(0 if result.aggregates.get("pass_rate") == 1.0 and not result.errors else 1)  # CI gate
