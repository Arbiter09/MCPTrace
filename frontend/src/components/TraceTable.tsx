import React from "react";
import type { TraceEntry, FilterState } from "../types";
import TraceRow from "./TraceRow";

const COLS = ["Time", "Tool", "Status", "Latency", "Args", "Response", ""];

const th: React.CSSProperties = {
  padding: "8px 12px",
  textAlign: "left",
  color: "#555",
  fontWeight: 600,
  fontSize: 11,
  letterSpacing: "0.07em",
  textTransform: "uppercase",
  borderBottom: "1px solid #1e1e1e",
  whiteSpace: "nowrap",
};

function applyFilter(traces: TraceEntry[], filter: FilterState): TraceEntry[] {
  return traces.filter((t) => {
    if (filter.toolName && !t.tool_name.toLowerCase().includes(filter.toolName.toLowerCase()))
      return false;
    if (filter.status !== "all" && t.status !== filter.status) return false;
    if (filter.since) {
      const since = new Date(filter.since).getTime();
      if (new Date(t.timestamp).getTime() < since) return false;
    }
    if (filter.until) {
      const until = new Date(filter.until).getTime();
      if (new Date(t.timestamp).getTime() > until) return false;
    }
    return true;
  });
}

interface Props {
  traces: TraceEntry[];
  filter: FilterState;
}

export default function TraceTable({ traces, filter }: Props) {
  const visible = applyFilter(traces, filter);

  if (traces.length === 0) {
    return (
      <div
        style={{
          flex: 1,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "#333",
          fontSize: 13,
          letterSpacing: "0.04em",
        }}
      >
        Waiting for tool calls…
      </div>
    );
  }

  return (
    <div style={{ flex: 1, overflowY: "auto" }}>
      <table style={{ width: "100%", borderCollapse: "collapse", tableLayout: "fixed" }}>
        <colgroup>
          <col style={{ width: 90 }} />
          <col style={{ width: 160 }} />
          <col style={{ width: 86 }} />
          <col style={{ width: 90 }} />
          <col />
          <col />
          <col style={{ width: 80 }} />
        </colgroup>
        <thead>
          <tr style={{ position: "sticky", top: 0, background: "#0d0d0d", zIndex: 1 }}>
            {COLS.map((col, i) => (
              <th key={i} style={th}>
                {col}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {visible.length === 0 ? (
            <tr>
              <td
                colSpan={7}
                style={{ padding: "24px 16px", color: "#444", textAlign: "center", fontSize: 12 }}
              >
                No traces match the current filters.
              </td>
            </tr>
          ) : (
            visible.map((trace) => (
              <TraceRow key={trace.trace_id} trace={trace} cols={COLS} />
            ))
          )}
        </tbody>
      </table>
    </div>
  );
}
