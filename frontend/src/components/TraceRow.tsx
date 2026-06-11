import React, { useState } from "react";
import type { TraceEntry } from "../types";

const BACKEND_URL = import.meta.env.VITE_BACKEND_URL ?? "http://localhost:8000";

// ---- style tokens ----
const clr = {
  success: "#3fb950",
  error: "#f85149",
  row: "#111",
  rowHover: "#161616",
  errorRow: "#1a0a0a",
  border: "#1e1e1e",
  muted: "#555",
  accent: "#58a6ff",
  expanded: "#0d0d0d",
};

function prettyJson(raw: string | null): string {
  if (raw === null) return "—";
  try {
    return JSON.stringify(JSON.parse(raw), null, 2);
  } catch {
    return raw;
  }
}

function preview(raw: string | null, len = 60): string {
  if (raw === null) return "—";
  try {
    const flat = JSON.stringify(JSON.parse(raw));
    return flat.length > len ? flat.slice(0, len) + "…" : flat;
  } catch {
    return raw.slice(0, len);
  }
}

function fmtTs(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toLocaleTimeString(undefined, { hour12: false }) +
      "." + String(d.getMilliseconds()).padStart(3, "0");
  } catch {
    return iso;
  }
}

const cell: React.CSSProperties = {
  padding: "7px 12px",
  verticalAlign: "middle",
  whiteSpace: "nowrap",
  overflow: "hidden",
  textOverflow: "ellipsis",
};

interface Props {
  trace: TraceEntry;
  cols: string[];
}

export default function TraceRow({ trace, cols }: Props) {
  const [expanded, setExpanded] = useState(false);
  const [replayStatus, setReplayStatus] = useState<"idle" | "loading" | "done" | "err">("idle");

  const isError = trace.status === "error";
  const rowBg = isError ? clr.errorRow : clr.row;

  async function handleReplay(e: React.MouseEvent) {
    e.stopPropagation();
    setReplayStatus("loading");
    try {
      const resp = await fetch(`${BACKEND_URL}/traces/${trace.trace_id}/replay`, {
        method: "POST",
      });
      setReplayStatus(resp.ok ? "done" : "err");
    } catch {
      setReplayStatus("err");
    }
    setTimeout(() => setReplayStatus("idle"), 2000);
  }

  const replayLabel =
    replayStatus === "loading" ? "…"
    : replayStatus === "done" ? "ok"
    : replayStatus === "err" ? "err"
    : "replay";

  const replayColor =
    replayStatus === "done" ? clr.success
    : replayStatus === "err" ? clr.error
    : clr.accent;

  return (
    <>
      <tr
        onClick={() => setExpanded((x) => !x)}
        style={{
          background: rowBg,
          borderBottom: `1px solid ${clr.border}`,
          cursor: "pointer",
          transition: "background 0.1s",
        }}
        onMouseEnter={(e) => {
          (e.currentTarget as HTMLTableRowElement).style.background =
            isError ? "#200e0e" : clr.rowHover;
        }}
        onMouseLeave={(e) => {
          (e.currentTarget as HTMLTableRowElement).style.background = rowBg;
        }}
      >
        {/* Timestamp */}
        <td style={{ ...cell, color: clr.muted, fontVariantNumeric: "tabular-nums" }}>
          {fmtTs(trace.timestamp)}
        </td>

        {/* Tool name */}
        <td style={{ ...cell, color: clr.accent, fontWeight: 600 }}>
          {trace.tool_name}
        </td>

        {/* Status badge */}
        <td style={cell}>
          <span
            style={{
              display: "inline-block",
              padding: "1px 7px",
              borderRadius: 3,
              fontSize: 11,
              fontWeight: 700,
              letterSpacing: "0.04em",
              color: isError ? clr.error : clr.success,
              border: `1px solid ${isError ? clr.error : clr.success}`,
              background: isError ? "rgba(248,81,73,0.08)" : "rgba(63,185,80,0.08)",
            }}
          >
            {trace.status}
          </span>
        </td>

        {/* Latency */}
        <td
          style={{
            ...cell,
            color: (trace.latency_ms ?? 0) > 500 ? "#e3b341" : "#e0e0e0",
            fontVariantNumeric: "tabular-nums",
          }}
        >
          {trace.latency_ms !== null ? `${trace.latency_ms.toFixed(0)} ms` : "—"}
        </td>

        {/* Args preview */}
        <td style={{ ...cell, color: "#aaa", maxWidth: 220 }}>
          {preview(trace.arguments)}
        </td>

        {/* Response preview */}
        <td style={{ ...cell, color: "#aaa", maxWidth: 220 }}>
          {isError ? (
            <span style={{ color: clr.error }}>{trace.error_message ?? "error"}</span>
          ) : (
            preview(trace.response)
          )}
        </td>

        {/* Replay */}
        <td style={{ ...cell, textAlign: "right" }}>
          <button
            onClick={handleReplay}
            style={{
              background: "transparent",
              border: `1px solid ${replayColor}`,
              borderRadius: 3,
              color: replayColor,
              fontSize: 11,
              padding: "2px 8px",
              cursor: "pointer",
              fontFamily: "inherit",
              transition: "color 0.15s, border-color 0.15s",
            }}
          >
            {replayLabel}
          </button>
        </td>
      </tr>

      {expanded && (
        <tr style={{ background: clr.expanded }}>
          <td colSpan={7} style={{ padding: "12px 16px", borderBottom: `1px solid ${clr.border}` }}>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
              <div>
                <div style={{ color: clr.muted, fontSize: 10, marginBottom: 6, textTransform: "uppercase", letterSpacing: "0.08em" }}>
                  Arguments
                </div>
                <pre
                  style={{
                    margin: 0,
                    background: "#0a0a0a",
                    border: `1px solid #1e1e1e`,
                    borderRadius: 4,
                    padding: "10px 12px",
                    fontSize: 12,
                    color: "#c9d1d9",
                    overflowX: "auto",
                    whiteSpace: "pre-wrap",
                    wordBreak: "break-word",
                  }}
                >
                  {prettyJson(trace.arguments)}
                </pre>
              </div>
              <div>
                <div style={{ color: clr.muted, fontSize: 10, marginBottom: 6, textTransform: "uppercase", letterSpacing: "0.08em" }}>
                  {isError ? "Error" : "Response"}
                </div>
                <pre
                  style={{
                    margin: 0,
                    background: "#0a0a0a",
                    border: `1px solid ${isError ? "rgba(248,81,73,0.3)" : "#1e1e1e"}`,
                    borderRadius: 4,
                    padding: "10px 12px",
                    fontSize: 12,
                    color: isError ? clr.error : "#c9d1d9",
                    overflowX: "auto",
                    whiteSpace: "pre-wrap",
                    wordBreak: "break-word",
                  }}
                >
                  {isError
                    ? trace.error_message ?? "unknown error"
                    : prettyJson(trace.response)}
                </pre>
              </div>
            </div>
            <div style={{ marginTop: 10, color: clr.muted, fontSize: 11 }}>
              trace_id: {trace.trace_id} &nbsp;·&nbsp; {new Date(trace.timestamp).toISOString()}
            </div>
          </td>
        </tr>
      )}
    </>
  );
}
