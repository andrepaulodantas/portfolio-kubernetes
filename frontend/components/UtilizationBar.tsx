export function UtilizationBar({
  label,
  value,
  tone = "pulse",
}: {
  label: string;
  value: number;
  tone?: "pulse" | "blue" | "amber";
}) {
  const colors = {
    pulse: "bg-pulse-400",
    blue: "bg-sky-400",
    amber: "bg-amber-400",
  };
  const width = Math.max(4, Math.min(100, value));
  return (
    <div>
      <div className="mb-1 flex items-center justify-between text-[11px] uppercase tracking-wide text-slate-400">
        <span>{label}</span>
        <span className="font-mono text-slate-200">{value.toFixed(1)}%</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
        <div className={`h-full rounded-full ${colors[tone]}`} style={{ width: `${width}%` }} />
      </div>
    </div>
  );
}
