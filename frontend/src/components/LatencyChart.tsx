import React, { useMemo } from "react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from "recharts";
import type { TraceEntry } from "../types";

interface ChartDatum {
  tool: string;
  avg_ms: number;
  count: number;
}

function buildData(traces: TraceEntry[]): ChartDatum[] {
  const acc: Record<string, { total: number; count: number }> = {};
  for (const t of traces) {
    if (t.latency_ms === null) continue;
    if (!acc[t.tool_name]) acc[t.tool_name] = { total: 0, count: 0 };
    acc[t.tool_name].total += t.latency_ms;
    acc[t.tool_name].count += 1;
  }
  return Object.entries(acc)
    .map(([tool, { total, count }]) => ({
      tool,
      avg_ms: Math.round(total / count),
      count,
    }))
    .sort((a, b) => b.avg_ms - a.avg_ms);
}

const BAR_COLOR = "#58a6ff";
const SLOW_COLOR = "#e3b341";
const SLOW_THRESHOLD_MS = 500;

interface TooltipPayloadEntry {
  value: number;
  payload: ChartDatum;
}

function CustomTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: TooltipPayloadEntry[];
}) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div
      style={{
        background: "#161616",
        border: "1px solid #2a2a2a",
        borderRadius: 4,
        padding: "8px 12px",
        fontSize: 12,
        color: "#e0e0e0",
      }}
    >
      <div style={{ fontWeight: 700, marginBottom: 4 }}>{d.tool}</div>
      <div>avg latency: <strong>{d.avg_ms} ms</strong></div>
      <div style={{ color: "#666" }}>calls: {d.count}</div>
    </div>
  );
}

interface Props {
  traces: TraceEntry[];
}

export default function LatencyChart({ traces }: Props) {
  const data = useMemo(() => buildData(traces), [traces]);

  if (data.length === 0) {
    return (
      <div
        style={{
          height: 160,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "#333",
          fontSize: 12,
          letterSpacing: "0.04em",
        }}
      >
        No latency data yet
      </div>
    );
  }

  return (
    <div style={{ padding: "12px 16px 4px" }}>
      <div
        style={{
          color: "#555",
          fontSize: 11,
          letterSpacing: "0.07em",
          textTransform: "uppercase",
          marginBottom: 10,
        }}
      >
        Avg Latency by Tool (ms)
      </div>
      <ResponsiveContainer width="100%" height={140}>
        <BarChart data={data} margin={{ top: 4, right: 8, left: -16, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#1e1e1e" vertical={false} />
          <XAxis
            dataKey="tool"
            tick={{ fill: "#666", fontSize: 11 }}
            axisLine={false}
            tickLine={false}
          />
          <YAxis
            tick={{ fill: "#555", fontSize: 10 }}
            axisLine={false}
            tickLine={false}
            unit=" ms"
          />
          <Tooltip content={<CustomTooltip />} cursor={{ fill: "rgba(255,255,255,0.03)" }} />
          <Bar dataKey="avg_ms" radius={[3, 3, 0, 0]}>
            {data.map((d) => (
              <Cell
                key={d.tool}
                fill={d.avg_ms > SLOW_THRESHOLD_MS ? SLOW_COLOR : BAR_COLOR}
              />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
