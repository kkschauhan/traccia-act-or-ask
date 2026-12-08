# Act or ask: a refund agent on Traccia

[![decision eval](https://github.com/kkschauhan/traccia-act-or-ask/actions/workflows/eval.yml/badge.svg)](https://github.com/kkschauhan/traccia-act-or-ask/actions/workflows/eval.yml)

An AI agent that can issue refunds needs to know when to act on its own and when to stop and ask a person. This repo is a small, runnable example of that decision, traced and tested with [Traccia](https://traccia.ai).

| Refund | Customer risk | Agent does |
|---|---|---|
| up to $50 | low (score < 0.5) | **act**: refunds on its own |
| up to $1,000, or any risky one | any | **ask**: queues it for a person |
| over $1,000 | any | **block**: never refunds |

Risk is a simple score: new accounts (under 60 days) and customers with many past refunds score higher.

## Run it

```bash
pip install -r requirements.txt
python act_or_ask.py
```

No API key or account needed: spans print in your terminal. With a Traccia API key, the same run shows up under **Traces** in [app.traccia.ai](https://app.traccia.ai):

```bash
TRACCIA_API_KEY=... python act_or_ask.py
```

With a key, each of the six refunds is sent as its own trace, and the eval run is saved as an experiment in Traccia. This is how the $1,000 refund (A600) shows up there: five spans, three tool calls, and a guardrail signal marked triggered (Tool Permission, high confidence, explicit):

```mermaid
flowchart LR
    A["refund_agent<br/>(agent)"] --> B["lookup_order<br/>(tool)"]
    B --> C["risk_score<br/>(tool)"]
    C --> D{"guardrail.refund_act_or_ask<br/>tool_permission"}
    D -- act --> E["issue_refund<br/>(tool)"]
    D -- ask --> F["request_approval<br/>(tool)"]
    D -- block --> G["stop"]
```

## What it shows

**Tracing.** Each run is one trace: `refund_agent` → `lookup_order` → `risk_score` → the decision → `issue_refund` or `request_approval`.

**The decision as a guardrail.** The act/ask/block gate runs inside `traccia.guardrails.guardrail_span` with category `tool_permission`. Traccia's guardrail detector then reports the gate as present (`missing_count: 0`, coverage `high`). With a plain span instead, it reports `tool_permission` as missing with high confidence, even though the agent has an approval step.

**Evals.** `traccia.evaluate()` runs six cases, including both edges (exactly $50 acts, exactly $1,000 asks), and scores each decision against the expected one:

```
Experiment: act-or-ask-refunds
Items: 6
Pass rate: 1.0
Scored: 6
Errors: 0
```

The script exits non-zero if any decision is wrong, so the [GitHub Action](.github/workflows/eval.yml) fails the build when someone changes a limit and breaks a decision.

## Going to production

The `ask` step here only records the request. With a Traccia account, wrap the agent in `@govern` and add a [Refund Guard](https://traccia.ai/docs/platform/policies/refund-guard/) policy: a refund over your limit is blocked before the call runs, and a mid-size one raises `ApprovalPending` and waits for a person (human approval is on Traccia's paid plans). The limits then live in Traccia, so you can change them without a deploy.

## Found along the way

Traced without an `agent_id`, every script showed up in Traccia as one agent called `__main__`. Reported in [traccia-py#85](https://github.com/traccia-ai/traccia-py/issues/85), fixed with tests in [traccia-py#86](https://github.com/traccia-ai/traccia-py/pull/86).

## Why act or ask

When an agent should act and when it should hand off to a person is the subject of my paper *ActAsk: When to Act, When to Ask* (AIVR 2026, Springer). This repo is the smallest version of that idea I could make run end to end.

Kshitij Chauhan · [kshitijchauhan.in](https://kshitijchauhan.in)
