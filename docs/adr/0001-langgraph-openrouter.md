# ADR 0001: LangGraph and OpenRouter

## Status

Accepted

## Context

The blueprint requires deterministic-first financial workflows with replayability, typed state, and strict control over LLM access.

## Decision

- LangGraph is the orchestration backbone.
- OpenRouter is the only LLM gateway.
- Numerical risk logic remains in deterministic Python services.

## Consequences

- Workflows are checkpointable and auditable.
- Model routing is centralized and replaceable.
- Hallucination risk is reduced because narratives only summarize validated metrics and approved evidence.
