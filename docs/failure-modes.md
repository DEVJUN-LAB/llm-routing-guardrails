# Failure Modes & When Not to Use This Library

Every reliability layer introduces constraints. Before adopting `llm-routing-guardrails` in a service, check the boundaries below.

## When NOT to Use This Library

1. **Multi-worker shared circuit state without a central store:**
   `CircuitBreaker` stores failure counts and cooldown timestamps inside each Python process. If you run 16 Gunicorn/Uvicorn workers behind a load balancer and need a single 429 burst on Worker 1 to open the circuit immediately for Workers 2–16, store breaker state in Redis or terminate upstream routing in an external gateway proxy.
2. **Low-latency high-throughput proxy workloads:**
   If you are proxying thousands of concurrent SSE connections purely for token passthrough and billing across teams, use a compiled network proxy or dedicated gateway rather than an in-process Python library.
3. **Strict token billing accuracy:**
   `lint_mcp_tools()` intentionally uses `ceil(len(minified_json) / 4)` to remain dependency-free and fast in CI. It is a budget guard for schema bloat, not an exact billing estimator for any specific BPE vocabulary.
4. **Hard cryptographic DLP enforcement:**
   `scrub_secrets()` and `scrub_pii()` use regex heuristics for common tokens (`sk-`, `ghp_`, `Bearer`), emails, mobile formats, and 13-digit national IDs. Treat them as defense-in-depth at egress, not as a substitute for upstream RBAC and input redaction before model inference.

## Operational Trade-Offs

- **`HTTP 200` malformed JSON triggers failover:** When `RoutingRequest.require_json=True`, truncated or empty JSON returned with `HTTP 200` counts toward `failure_threshold` just like `429`/`503`. That protects pipelines from silent provider degradation, but make sure your prompt itself enforces JSON cleanly so deterministic prompt bugs do not trip every provider's breaker.
- **`backoff_base_sec` vs request latency budget:** Enabling `backoff_base_sec` pauses between fallback attempts and honors `ProviderError.retry_after_sec` up to `max_backoff_sec`. Leave `backoff_base_sec=0.0` (default) when failing over immediately to a different provider rather than retrying the same upstream.
