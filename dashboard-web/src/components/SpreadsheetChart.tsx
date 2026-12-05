import type { SpreadsheetChartPreview } from "@/lib/types";

const COLORS = [
  "#536F8C",
  "#8F6F4F",
  "#597A67",
  "#8D6283",
  "#626A88",
  "#927C4A",
  "#487F80",
  "#7E7370",
];

/** 本机图表数据绘制为可读 SVG；标签始终通过 React 文本节点输出。 */
export function SpreadsheetChart({
  chart,
}: {
  chart: SpreadsheetChartPreview;
}) {
  const count = Math.min(chart.labels.length, 24);
  const groups = chart.series.slice(0, 8);
  const values = groups.flatMap((s) => s.values.slice(0, count));
  const min = Math.min(0, ...values),
    dataMax = Math.max(0, ...values);
  const max = dataMax === min ? min + 1 : dataMax;
  const range = max - min;
  const y = (v: number) => 166 - ((v - min) / range) * 140;
  const groupWidth = 280 / Math.max(1, count);
  const barWidth = Math.min(
    42,
    (groupWidth * 0.75) / Math.max(1, groups.length),
  );
  const x = (i: number) => 46 + (i + 0.5) * groupWidth;
  const label = (n: number) =>
    new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(n);
  const pie = groups[0]?.values.slice(0, count) || [];
  const pieTotal = pie.reduce((sum, n) => sum + Math.max(0, n), 0);
  let angle = -Math.PI / 2;
  if (chart.type === "pie" && (pie.some((n) => n < 0) || !pieTotal)) {
    return (
      <figure className="sheet-chart">
        <figcaption>{chart.title}</figcaption>
        <p>
          饼图需要非负且合计大于零的数据。当前图表不显示，原文件保留完整数据。
        </p>
      </figure>
    );
  }
  return (
    <figure className="sheet-chart">
      <figcaption>{chart.title}</figcaption>
      <svg
        viewBox="0 0 350 210"
        role="img"
        aria-label={`${chart.title}，${chart.labels
          .slice(0, count)
          .map(
            (name, i) =>
              `${name} ${groups.map((s) => label(s.values[i] || 0)).join("、")}`,
          )
          .join("；")}`}
      >
        {chart.type === "pie" ? (
          pie.map((value, i) => {
            const delta = pieTotal
              ? (Math.max(0, value) / pieTotal) * Math.PI * 2
              : 0;
            const start = angle;
            angle += delta;
            if (!delta) return null;
            return delta >= Math.PI * 2 - 0.001 ? (
              <circle
                key={i}
                cx={175}
                cy={96}
                r={68}
                fill={COLORS[i % COLORS.length]}
              />
            ) : (
              <path
                key={i}
                d={`M 175 96 L ${175 + Math.cos(start) * 68} ${96 + Math.sin(start) * 68} A 68 68 0 ${delta > Math.PI ? 1 : 0} 1 ${175 + Math.cos(angle) * 68} ${96 + Math.sin(angle) * 68} Z`}
                fill={COLORS[i % COLORS.length]}
              >
                <title>
                  {chart.labels[i]} {label(value)}
                </title>
              </path>
            );
          })
        ) : (
          <>
            {[min, min + range / 2, max].map((v, i) => (
              <g key={i}>
                <line x1={42} x2={330} y1={y(v)} y2={y(v)} stroke="#E0E4E8" />
                <text x={36} y={y(v) + 4} textAnchor="end">
                  {label(v)}
                </text>
              </g>
            ))}
            {groups.map((s, series) =>
              chart.type === "line" ? (
                <g key={series}>
                  <polyline
                    fill="none"
                    stroke={COLORS[series]}
                    strokeWidth={2}
                    points={s.values
                      .slice(0, count)
                      .map((v, i) => `${x(i)},${y(v)}`)
                      .join(" ")}
                  />
                  {s.values.slice(0, count).map((v, i) => (
                    <circle
                      key={i}
                      cx={x(i)}
                      cy={y(v)}
                      r={3}
                      fill={COLORS[series]}
                    >
                      <title>
                        {chart.labels[i]} {label(v)}
                      </title>
                    </circle>
                  ))}
                </g>
              ) : (
                <g key={series}>
                  {s.values.slice(0, count).map((v, i) => (
                    <g key={i}>
                      <rect
                        x={x(i) + (series - groups.length / 2) * barWidth}
                        y={Math.min(y(v), y(0))}
                        width={barWidth * 0.86}
                        height={Math.max(0, Math.abs(y(v) - y(0)))}
                        fill={COLORS[series]}
                      >
                        <title>
                          {chart.labels[i]} {s.name} {label(v)}
                        </title>
                      </rect>
                      {count <= 8 && (
                        <text
                          x={
                            x(i) + (series - (groups.length - 1) / 2) * barWidth
                          }
                          y={y(v) + (v < 0 ? 16 : -6)}
                          textAnchor="middle"
                        >
                          {label(v)}
                        </text>
                      )}
                    </g>
                  ))}
                </g>
              ),
            )}
            {chart.labels.slice(0, count).map((name, i) => (
              <text key={i} x={x(i)} y={190} textAnchor="middle">
                {name.length > 8 ? name.slice(0, 7) + "…" : name}
              </text>
            ))}
          </>
        )}
      </svg>
      <div className="sheet-chart-legend">
        {(chart.type === "pie"
          ? chart.labels.slice(0, count)
          : groups.map((s) => s.name)
        ).map((name, i) => (
          <span key={i}>
            <i style={{ background: COLORS[i % COLORS.length] }} />
            {name}
          </span>
        ))}
      </div>
      {chart.labels.length > count && (
        <small>图表预览前 {count} 项，原文件保留完整数据。</small>
      )}
    </figure>
  );
}
