import React, { useState } from "react";
import { useTraceStream } from "./hooks/useTraceStream";
import FilterBar from "./components/FilterBar";
import TraceTable from "./components/TraceTable";
import LatencyChart from "./components/LatencyChart";
import type { FilterState } from "./types";

const BACKEND_URL = import.meta.env.VITE_BACKEND_URL ?? "http://localhost:8000";

const DEFAULT_FILTER: FilterState = {
  toolName: "",
  status: "all",
  since: "",
  until: "",
};

export default function App() {
  const { traces, connected, clearLocal } = useTraceStream();
  const [filter, setFilter] = useState<FilterState>(DEFAULT_FILTER);

  async function handleClearAll() {
    await fetch(`${BACKEND_URL}/traces`, { method: "DELETE" });
    clearLocal();
  }

  const successCount = traces.filter((t) => t.status === "success").length;
  const errorCount = traces.filter((t) => t.status === "error").length;

  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        height: "100vh",
        overflow: "hidden",
        background: "#0d0d0d",
        color: "#e0e0e0",
      }}
    >
      {/* ---- Header ---- */}
      <header
        style={{
          display: "flex",
          alignItems: "center",
          gap: 16,
          padding: "0 16px",
          height: 44,
          borderBottom: "1px solid #1e1e1e",
          flexShrink: 0,
          background: "#0d0d0d",
        }}
      >
        <span style={{ fontWeight: 700, fontSize: 14, letterSpacing: "0.05em", color: "#e0e0e0" }}>
          MCPTrace
        </span>

        <span
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 5,
            fontSize: 11,
            color: connected ? "#3fb950" : "#f85149",
          }}
        >
          <span
            style={{
              width: 7,
              height: 7,
              borderRadius: "50%",
              background: connected ? "#3fb950" : "#f85149",
              display: "inline-block",
            }}
          />
          {connected ? "live" : "reconnecting…"}
        </span>

        <span style={{ color: "#555", fontSize: 11 }}>
          {traces.length} calls &nbsp;·&nbsp;
          <span style={{ color: "#3fb950" }}>{successCount} ok</span>
          {errorCount > 0 && (
            <>
              {" "}
              &nbsp;·&nbsp;{" "}
              <span style={{ color: "#f85149" }}>{errorCount} err</span>
            </>
          )}
        </span>

        <button
          onClick={handleClearAll}
          style={{
            marginLeft: "auto",
            background: "transparent",
            border: "1px solid #2a2a2a",
            borderRadius: 3,
            color: "#666",
            fontSize: 11,
            padding: "4px 10px",
            cursor: "pointer",
            fontFamily: "inherit",
          }}
        >
          clear all
        </button>
      </header>

      {/* ---- Latency chart ---- */}
      <div
        style={{
          borderBottom: "1px solid #1e1e1e",
          flexShrink: 0,
          background: "#0d0d0d",
        }}
      >
        <LatencyChart traces={traces} />
      </div>

      {/* ---- Filter bar ---- */}
      <FilterBar filter={filter} onChange={setFilter} />

      {/* ---- Trace table (scrollable) ---- */}
      <TraceTable traces={traces} filter={filter} />
    </div>
  );
}
