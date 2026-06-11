export interface TraceEntry {
  trace_id: string;
  tool_name: string;
  /** JSON string of the arguments object */
  arguments: string;
  /** JSON string of the response object, or null */
  response: string | null;
  latency_ms: number | null;
  timestamp: string;
  status: "success" | "error";
  error_message: string | null;
}

export interface FilterState {
  toolName: string;
  status: "all" | "success" | "error";
  since: string;
  until: string;
}
