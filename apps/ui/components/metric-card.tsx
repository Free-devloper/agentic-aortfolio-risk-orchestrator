type MetricCardProps = {
  label: string;
  value: string;
  tone?: "default" | "alert";
};

export function MetricCard({ label, value, tone = "default" }: MetricCardProps) {
  return (
    <div className={`metric-card ${tone === "alert" ? "metric-card-alert" : ""}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}
