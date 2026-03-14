# Runbook: OpenRouter Outage

## Immediate response

1. Switch the platform to deterministic metrics-only mode.
2. Disable narrative synthesis routes at the gateway or feature-flag layer.
3. Confirm core APIs still serve cached and deterministic portfolio metrics.

## Validation

1. Check API health and workflow completion rates.
2. Confirm alerts continue to publish using deterministic thresholds.
3. Verify no unsupported narrative responses are being generated.

## Recovery

1. Restore the primary or fallback model alias in OpenRouter.
2. Review retry, timeout, and circuit-breaker behavior.
3. Re-enable grounded synthesis after successful smoke tests.
