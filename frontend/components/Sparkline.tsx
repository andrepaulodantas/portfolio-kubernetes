type Point = { value: number };

export function Sparkline({
  points,
  color = "#3ee0c5",
  fill = "rgba(62, 224, 197, 0.16)",
  max,
}: {
  points: Point[];
  color?: string;
  fill?: string;
  max?: number;
}) {
  const width = 320;
  const height = 52;
  if (points.length < 2) {
    return <div className="h-[52px] rounded-lg bg-white/5" />;
  }
  const values = points.map((point) => point.value);
  const ceiling = max ?? Math.max(...values, 1);
  const coords = values.map((value, index) => {
    const x = (index / (values.length - 1)) * width;
    const y = height - (value / ceiling) * (height - 8) - 4;
    return `${x},${y}`;
  });
  const line = coords.join(" ");
  const area = `0,${height} ${line} ${width},${height}`;
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="h-[52px] w-full">
      <polygon points={area} fill={fill} />
      <polyline points={line} fill="none" stroke={color} strokeWidth="2.2" />
    </svg>
  );
}
