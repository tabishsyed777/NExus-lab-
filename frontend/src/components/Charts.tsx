/** Dependency-free SVG charts: bars (with error whiskers), grouped bars, lines. */

export const CHART_COLORS = [
  "#a78bfa",
  "#22d3ee",
  "#34d399",
  "#fbbf24",
  "#60a5fa",
  "#f472b6",
  "#fb7185",
  "#4ade80",
];

export interface BarDatum {
  label: string;
  value: number;
  error?: number;
  color?: string;
}

const WIDTH = 720;

function niceTicks(max: number, count = 4): number[] {
  if (max <= 0) return [0, 1];
  const rawStep = max / count;
  const magnitude = 10 ** Math.floor(Math.log10(rawStep));
  const normalized = rawStep / magnitude;
  const step = (normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10) * magnitude;
  const ticks: number[] = [];
  for (let value = 0; value <= max + step * 0.5; value += step) ticks.push(Number(value.toFixed(6)));
  return ticks;
}

function yScale(value: number, max: number, top: number, plotHeight: number): number {
  if (max <= 0) return top + plotHeight;
  return top + plotHeight - (value / max) * plotHeight;
}

export function BarChart({
  data,
  height = 240,
  max,
  formatValue = (value: number) => value.toFixed(2),
  showError = false,
}: {
  data: BarDatum[];
  height?: number;
  max?: number;
  formatValue?: (value: number) => string;
  showError?: boolean;
}) {
  if (data.length === 0) return <div className="chart-empty">no data</div>;
  const padding = { top: 22, right: 14, bottom: 38, left: 46 };
  const plotWidth = WIDTH - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const valuesMax = Math.max(...data.map((datum) => datum.value + (showError ? datum.error ?? 0 : 0)));
  const domainMax = max ?? Math.max(valuesMax * 1.15, 0.1);
  const ticks = niceTicks(domainMax);
  const slot = plotWidth / data.length;
  const barWidth = Math.min(72, slot * 0.56);

  return (
    <svg className="chart" viewBox={`0 0 ${WIDTH} ${height}`} role="img" aria-label="bar chart">
      {ticks.map((tick) => (
        <g key={tick}>
          <line
            className="grid-line"
            x1={padding.left}
            x2={WIDTH - padding.right}
            y1={yScale(tick, domainMax, padding.top, plotHeight)}
            y2={yScale(tick, domainMax, padding.top, plotHeight)}
          />
          <text x={padding.left - 8} y={yScale(tick, domainMax, padding.top, plotHeight) + 3} textAnchor="end">
            {formatValue(tick)}
          </text>
        </g>
      ))}
      <line
        className="axis-line"
        x1={padding.left}
        x2={WIDTH - padding.right}
        y1={padding.top + plotHeight}
        y2={padding.top + plotHeight}
      />
      {data.map((datum, index) => {
        const center = padding.left + slot * index + slot / 2;
        const y = yScale(datum.value, domainMax, padding.top, plotHeight);
        const baseline = padding.top + plotHeight;
        const color = datum.color ?? CHART_COLORS[index % CHART_COLORS.length];
        return (
          <g key={datum.label} className="bar">
            <rect
              x={center - barWidth / 2}
              y={y}
              width={barWidth}
              height={Math.max(1, baseline - y)}
              rx={5}
              fill={color}
              opacity={0.85}
            >
              <title>{`${datum.label}: ${formatValue(datum.value)}`}</title>
            </rect>
            {showError && datum.error !== undefined && datum.error > 0 && (
              <g stroke={color} strokeWidth={1.4}>
                <line
                  x1={center}
                  x2={center}
                  y1={yScale(Math.max(0, datum.value - datum.error), domainMax, padding.top, plotHeight)}
                  y2={yScale(datum.value + datum.error, domainMax, padding.top, plotHeight)}
                />
                <line
                  x1={center - 5}
                  x2={center + 5}
                  y1={yScale(datum.value + datum.error, domainMax, padding.top, plotHeight)}
                  y2={yScale(datum.value + datum.error, domainMax, padding.top, plotHeight)}
                />
              </g>
            )}
            <text x={center} y={Math.max(10, y - 6)} textAnchor="middle" style={{ fill: "var(--text-soft)" }}>
              {formatValue(datum.value)}
            </text>
            <text
              x={center}
              y={baseline + 16}
              textAnchor="middle"
              style={{ fontSize: 10 }}
            >
              {datum.label.length > 14 ? `${datum.label.slice(0, 13)}…` : datum.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

export interface GroupedSeries {
  name: string;
  color?: string;
  values: number[];
}

export function GroupedBarChart({
  groups,
  series,
  height = 240,
  formatValue = (value: number) => value.toFixed(2),
}: {
  groups: string[];
  series: GroupedSeries[];
  height?: number;
  formatValue?: (value: number) => string;
}) {
  if (groups.length === 0 || series.length === 0)
    return <div className="chart-empty">no data</div>;
  const padding = { top: 22, right: 14, bottom: 38, left: 46 };
  const plotWidth = WIDTH - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const valuesMax = Math.max(...series.flatMap((entry) => entry.values), 0);
  const domainMax = Math.max(valuesMax * 1.15, 0.1);
  const ticks = niceTicks(domainMax);
  const groupSlot = plotWidth / groups.length;
  const barWidth = Math.min(30, (groupSlot * 0.7) / series.length);
  const totalBarsWidth = barWidth * series.length;

  return (
    <div>
      <svg className="chart" viewBox={`0 0 ${WIDTH} ${height}`} role="img" aria-label="grouped bar chart">
        {ticks.map((tick) => (
          <g key={tick}>
            <line
              className="grid-line"
              x1={padding.left}
              x2={WIDTH - padding.right}
              y1={yScale(tick, domainMax, padding.top, plotHeight)}
              y2={yScale(tick, domainMax, padding.top, plotHeight)}
            />
            <text
              x={padding.left - 8}
              y={yScale(tick, domainMax, padding.top, plotHeight) + 3}
              textAnchor="end"
            >
              {formatValue(tick)}
            </text>
          </g>
        ))}
        <line
          className="axis-line"
          x1={padding.left}
          x2={WIDTH - padding.right}
          y1={padding.top + plotHeight}
          y2={padding.top + plotHeight}
        />
        {groups.map((group, groupIndex) => {
          const center = padding.left + groupSlot * groupIndex + groupSlot / 2;
          return (
            <g key={group}>
              {series.map((entry, seriesIndex) => {
                const value = entry.values[groupIndex] ?? 0;
                const x = center - totalBarsWidth / 2 + barWidth * seriesIndex;
                const y = yScale(value, domainMax, padding.top, plotHeight);
                const color = entry.color ?? CHART_COLORS[seriesIndex % CHART_COLORS.length];
                return (
                  <rect
                    key={entry.name}
                    className="bar"
                    x={x + 1}
                    y={y}
                    width={Math.max(2, barWidth - 2)}
                    height={Math.max(1, padding.top + plotHeight - y)}
                    rx={3}
                    fill={color}
                    opacity={0.85}
                  >
                    <title>{`${group} · ${entry.name}: ${formatValue(value)}`}</title>
                  </rect>
                );
              })}
              <text x={center} y={padding.top + plotHeight + 16} textAnchor="middle" style={{ fontSize: 10 }}>
                {group.length > 16 ? `${group.slice(0, 15)}…` : group}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="chart-legend">
        {series.map((entry, index) => (
          <span key={entry.name} className="item">
            <span
              className="swatch"
              style={{ background: entry.color ?? CHART_COLORS[index % CHART_COLORS.length] }}
            />
            {entry.name}
          </span>
        ))}
      </div>
    </div>
  );
}

export interface LineSeries {
  name: string;
  color?: string;
  points: Array<{ x: number; y: number }>;
}

export function LineChart({
  series,
  height = 240,
  xLabel,
  yLabel,
  yMax,
  formatY = (value: number) => value.toFixed(2),
}: {
  series: LineSeries[];
  height?: number;
  xLabel?: string;
  yLabel?: string;
  yMax?: number;
  formatY?: (value: number) => string;
}) {
  const visible = series.filter((entry) => entry.points.length > 0);
  if (visible.length === 0) return <div className="chart-empty">no data</div>;
  const padding = { top: 22, right: 14, bottom: 38, left: 46 };
  const plotWidth = WIDTH - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const allPoints = visible.flatMap((entry) => entry.points);
  const xMin = Math.min(...allPoints.map((point) => point.x));
  const xMax = Math.max(...allPoints.map((point) => point.x));
  const domainY = yMax ?? Math.max(...allPoints.map((point) => point.y)) * 1.15;
  const ticks = niceTicks(domainY);
  const xScale = (value: number) =>
    padding.left + (xMax === xMin ? plotWidth / 2 : ((value - xMin) / (xMax - xMin)) * plotWidth);

  return (
    <div>
      <svg className="chart" viewBox={`0 0 ${WIDTH} ${height}`} role="img" aria-label="line chart">
        {ticks.map((tick) => (
          <g key={tick}>
            <line
              className="grid-line"
              x1={padding.left}
              x2={WIDTH - padding.right}
              y1={yScale(tick, domainY, padding.top, plotHeight)}
              y2={yScale(tick, domainY, padding.top, plotHeight)}
            />
            <text
              x={padding.left - 8}
              y={yScale(tick, domainY, padding.top, plotHeight) + 3}
              textAnchor="end"
            >
              {formatY(tick)}
            </text>
          </g>
        ))}
        <line
          className="axis-line"
          x1={padding.left}
          x2={WIDTH - padding.right}
          y1={padding.top + plotHeight}
          y2={padding.top + plotHeight}
        />
        <text x={padding.left} y={padding.top + plotHeight + 26} textAnchor="start">
          {xLabel ?? ""}
        </text>
        {yLabel && (
          <text x={padding.left} y={12} textAnchor="start">
            {yLabel}
          </text>
        )}
        {visible.map((entry, index) => {
          const color = entry.color ?? CHART_COLORS[index % CHART_COLORS.length];
          const path = entry.points
            .map(
              (point, pointIndex) =>
                `${pointIndex === 0 ? "M" : "L"} ${xScale(point.x).toFixed(1)} ${yScale(point.y, domainY, padding.top, plotHeight).toFixed(1)}`,
            )
            .join(" ");
          return (
            <g key={entry.name}>
              <path d={path} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" />
              {entry.points.map((point, pointIndex) => (
                <circle
                  key={pointIndex}
                  cx={xScale(point.x)}
                  cy={yScale(point.y, domainY, padding.top, plotHeight)}
                  r={2.6}
                  fill={color}
                >
                  <title>{`${entry.name} · x=${point.x}: ${formatY(point.y)}`}</title>
                </circle>
              ))}
            </g>
          );
        })}
      </svg>
      <div className="chart-legend">
        {visible.map((entry, index) => (
          <span key={entry.name} className="item">
            <span
              className="swatch"
              style={{ background: entry.color ?? CHART_COLORS[index % CHART_COLORS.length] }}
            />
            {entry.name}
          </span>
        ))}
      </div>
    </div>
  );
}

export function Meter({
  label,
  value,
  max,
  valueLabel,
  tone = "normal",
}: {
  label: string;
  value: number;
  max: number;
  valueLabel?: string;
  tone?: "normal" | "warn" | "danger";
}) {
  const fraction = max > 0 ? Math.min(1, Math.max(0, value / max)) : 0;
  return (
    <div className="stack" style={{ gap: 5 }}>
      <div className="row between small">
        <span className="muted">{label}</span>
        <span className="mono tiny" style={{ color: "var(--text-soft)" }}>
          {valueLabel ?? `${value} / ${max}`}
        </span>
      </div>
      <div className="progress">
        <div
          className={`progress-bar${tone !== "normal" ? ` ${tone}` : ""}`}
          style={{ width: `${Math.round(fraction * 100)}%` }}
        />
      </div>
    </div>
  );
}
