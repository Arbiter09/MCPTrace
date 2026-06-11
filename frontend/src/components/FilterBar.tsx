import React from "react";
import type { FilterState } from "../types";

const s: Record<string, React.CSSProperties> = {
  bar: {
    display: "flex",
    alignItems: "center",
    gap: 12,
    padding: "10px 16px",
    borderBottom: "1px solid #222",
    background: "#111",
    flexWrap: "wrap",
  },
  label: { color: "#666", fontSize: 11, letterSpacing: "0.05em", textTransform: "uppercase" },
  input: {
    background: "#1a1a1a",
    border: "1px solid #2a2a2a",
    borderRadius: 3,
    color: "#e0e0e0",
    fontSize: 12,
    padding: "4px 8px",
    outline: "none",
    fontFamily: "inherit",
  },
  select: {
    background: "#1a1a1a",
    border: "1px solid #2a2a2a",
    borderRadius: 3,
    color: "#e0e0e0",
    fontSize: 12,
    padding: "4px 8px",
    outline: "none",
    fontFamily: "inherit",
    cursor: "pointer",
  },
  clearBtn: {
    marginLeft: "auto",
    background: "transparent",
    border: "1px solid #333",
    borderRadius: 3,
    color: "#888",
    fontSize: 11,
    padding: "4px 10px",
    cursor: "pointer",
    fontFamily: "inherit",
  },
  group: { display: "flex", alignItems: "center", gap: 6 },
};

interface Props {
  filter: FilterState;
  onChange: (next: FilterState) => void;
}

export default function FilterBar({ filter, onChange }: Props) {
  const set = <K extends keyof FilterState>(key: K, value: FilterState[K]) =>
    onChange({ ...filter, [key]: value });

  const reset = () =>
    onChange({ toolName: "", status: "all", since: "", until: "" });

  return (
    <div style={s.bar}>
      <div style={s.group}>
        <span style={s.label}>Tool</span>
        <input
          style={s.input}
          type="text"
          placeholder="filter by name…"
          value={filter.toolName}
          onChange={(e) => set("toolName", e.target.value)}
        />
      </div>

      <div style={s.group}>
        <span style={s.label}>Status</span>
        <select
          style={s.select}
          value={filter.status}
          onChange={(e) => set("status", e.target.value as FilterState["status"])}
        >
          <option value="all">all</option>
          <option value="success">success</option>
          <option value="error">error</option>
        </select>
      </div>

      <div style={s.group}>
        <span style={s.label}>From</span>
        <input
          style={s.input}
          type="datetime-local"
          value={filter.since}
          onChange={(e) => set("since", e.target.value)}
        />
      </div>

      <div style={s.group}>
        <span style={s.label}>To</span>
        <input
          style={s.input}
          type="datetime-local"
          value={filter.until}
          onChange={(e) => set("until", e.target.value)}
        />
      </div>

      <button style={s.clearBtn} onClick={reset}>
        clear filters
      </button>
    </div>
  );
}
