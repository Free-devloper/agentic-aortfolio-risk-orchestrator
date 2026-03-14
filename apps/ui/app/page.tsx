import { MetricCard } from "../components/metric-card";
import type { AlertRecord, RiskSummary } from "../lib/types";

async function fetchAlerts(): Promise<AlertRecord[]> {
  const baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
  try {
    const response = await fetch(`${baseUrl}/api/v1/alerts`, {
      cache: "no-store",
    });
    if (!response.ok) {
      return [];
    }
    return (await response.json()) as AlertRecord[];
  } catch {
    return [];
  }
}

async function fetchSummary(): Promise<RiskSummary | null> {
  const baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
  try {
    const response = await fetch(`${baseUrl}/api/v1/risk/summary/PORT-123`, {
      cache: "no-store",
    });
    if (!response.ok) {
      return null;
    }
    return (await response.json()) as RiskSummary;
  } catch {
    return null;
  }
}

export default async function Page() {
  const [summary, alerts] = await Promise.all([fetchSummary(), fetchAlerts()]);

  return (
    <main className="page-shell">
      <section className="hero">
        <p className="eyebrow">Agentic Portfolio Risk Orchestrator</p>
        <h1>Deterministic risk math with grounded agentic synthesis.</h1>
        <p className="lede">
          LangGraph-driven orchestration, replayable workflows, and evidence-first portfolio
          intelligence designed for AWS production deployment.
        </p>
      </section>

      <section className="grid">
        <MetricCard
          label="Portfolio"
          value={summary?.portfolio_id ?? "PORT-123"}
        />
        <MetricCard
          label="VaR 95"
          value={summary ? `$${summary.metrics.var_95?.toLocaleString() ?? "0"}` : "Unavailable"}
        />
        <MetricCard
          label="CVaR 95"
          value={summary ? `$${summary.metrics.cvar_95?.toLocaleString() ?? "0"}` : "Unavailable"}
        />
        <MetricCard
          label="Confidence"
          value={summary ? `${Math.round(summary.confidence * 100)}%` : "N/A"}
          tone={summary && summary.confidence < 0.8 ? "alert" : "default"}
        />
      </section>

      <section className="summary-panel">
        <h2>Latest unified summary</h2>
        <p>{summary?.summary ?? "Start the API to view live risk synthesis."}</p>
      </section>

      <section className="detail-grid">
        <article className="detail-panel">
          <h2>Explainability</h2>
          <p className="detail-meta">
            Workflow: {summary?.workflow_run_id ?? "Unavailable"}
          </p>
          <p className="detail-meta">
            As of: {summary ? new Date(summary.as_of).toLocaleString() : "Unavailable"}
          </p>
          <ul className="evidence-list">
            {(summary?.evidence ?? []).slice(0, 4).map((item, index) => (
              <li key={`${item.source}-${index}`}>
                <strong>{item.document_id ?? item.source}</strong>
                <span>{item.section ? `Section ${item.section}` : item.type}</span>
              </li>
            ))}
          </ul>
        </article>

        <article className="detail-panel">
          <h2>Alert center</h2>
          <ul className="alert-list">
            {alerts.length > 0 ? (
              alerts.slice(0, 4).map((alert) => (
                <li key={alert.id} className={`alert-item alert-${alert.severity}`}>
                  <div>
                    <strong>{alert.category}</strong>
                    <span>{alert.threshold_name}</span>
                  </div>
                  <p>{alert.summary}</p>
                </li>
              ))
            ) : (
              <li className="alert-item">
                <p>No open alerts are currently available.</p>
              </li>
            )}
          </ul>
        </article>
      </section>
    </main>
  );
}
