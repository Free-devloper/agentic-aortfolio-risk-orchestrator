export type RiskSummary = {
  request_id: string;
  portfolio_id: string;
  as_of: string;
  summary: string;
  metrics: Record<string, number>;
  confidence: number;
  workflow_run_id: string;
  evidence: EvidenceItem[];
};

export type EvidenceItem = {
  type: string;
  source: string;
  timestamp: string;
  document_id?: string | null;
  section?: string | null;
  excerpt?: string | null;
};

export type AlertRecord = {
  id: string;
  portfolio_id: string;
  severity: "info" | "warning" | "critical";
  category: string;
  threshold_name: string;
  actual_value: number;
  status: string;
  opened_at: string;
  closed_at?: string | null;
  summary: string;
};
