# SAINATH AI — Tournament Agent

## Current mission
Build an always-on market intelligence agent for tournament analysis. The agent is advisory and simulation-first. It must never place real-money trades or interact with broker execution endpoints.

## Operating modes
- Mode A: scan supported instruments, calculate indicators, publish BUY / SELL / WAIT candidates and explanations.
- Mode B: simulate paper trades only, with configurable expiry and payout assumptions.
- Mode C: run A and B together. Real-money execution always requires the user's own manual action and confirmation.

## Safety invariants
1. No broker login, password, session cookie, API key, or OTP is stored in this repository.
2. No real-money order placement, browser automation, or unattended execution.
3. Missing, stale, closed, malformed, or mismatched market data means WAIT.
4. Never infer that a market is available in the user's tournament. Maintain an explicit allow-list based on the user's current instrument list.
5. Never use a paper-feed quote as an IQ Option executable quote. Display source and timestamp.
6. No martingale, loss-chasing, or automatic stake escalation.
7. All paper trades and signals must be timestamped and auditable.
8. The agent must not claim 24/7 operation until a cloud scheduler/worker is deployed and its heartbeat is verified.

## Initial tournament configuration
- Tournament: Weekend Treat (user-provided)
- Starting balance: $100 (user-provided)
- Last reported balance: $633.58 (user-provided; verify on next update)
- Last reported rank: 18 (user-provided; verify on next update)
- Paid rebuys: none (user-confirmed)
- Prize positions: top 5 (from user-provided screenshot)
- Target expiry: 15 minutes (proposed simulation setting; verify against tournament rules)

These values are snapshots, not live account data. Never present them as current without a fresh user update.

## Agent stages
### Stage 1 — Safe foundations
- Instrument allow-list and per-instrument data-source mapping.
- Data freshness / market-open validation.
- Indicator calculations on completed candles only.
- Signal scoring and explicit WAIT reasons.
- Structured signal log.
- Paper-trade ledger with configurable payout and expiry.
- Risk limits and daily stop conditions.

### Stage 2 — Cloud operation
- Deploy a scheduled or continuously running worker.
- Store secrets only in deployment environment secrets, never in source control.
- Add heartbeat, failure alerts, retry/backoff and duplicate-signal protection.
- Verify actual run history before describing it as always-on.

### Stage 3 — Tournament intelligence
- Manual leaderboard snapshots initially; no unsupported scraping or account automation.
- Rank and target-gap calculations from timestamped snapshots.
- No profit target promises or forced-trade logic.

## Required inputs before multi-market live scanning
The user must provide the complete list of instruments visible and eligible in the active IQ Option tournament, plus screenshots/details of the tournament expiry and trade rules. Until then, scanning is restricted to explicitly configured test instruments and must be labelled as test data.

## Current repository integration
The existing index.html remains the current dashboard. This document defines the safety and development contract for the separate cloud agent. Do not claim cloud monitoring is active until deployment and heartbeat checks pass.
