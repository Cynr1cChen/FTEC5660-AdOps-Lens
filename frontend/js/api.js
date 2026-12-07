import {
  DATASETS_META,
  DASHBOARD_FIXTURES,
  createReplayInc001V1,
  createReplayInc001Child,
  createReplayOtherCase,
  mockFollowupAnswer
} from "./mock_data.js";

const previewStore = new Map();

async function fetchJsonWithTimeout(url, options = {}, timeoutMs = 5000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, { ...options, signal: controller.signal });
    const text = await res.text();
    let json = null;
    try {
      json = text ? JSON.parse(text) : null;
    } catch {
      json = { raw: text };
    }
    return { ok: res.ok, status: res.status, data: json };
  } catch (err) {
    return { ok: false, status: 0, error: String(err) };
  } finally {
    clearTimeout(timer);
  }
}

export class ApiClient {
  constructor() {
    this.backendReachable = false;
    this.health = null;
  }

  async checkHealth() {
    const r = await fetchJsonWithTimeout("/api/health", {}, 2500);
    if (r.ok && r.data && r.data.status) {
      this.backendReachable = true;
      this.health = r.data;
      return { reachable: true, ...r.data };
    }
    this.backendReachable = false;
    this.health = null;
    return {
      reachable: false,
      primary_model: "deepseek-flash",
      fallback_model: "glm-5.3-flash",
      api_configured: false
    };
  }

  async getCases(execMode) {
    if (this.backendReachable && execMode !== "offline_preview") {
      const r = await fetchJsonWithTimeout("/api/cases", {}, 4000);
      if (r.ok && Array.isArray(r.data) && r.data.length) return r.data;
    }
    return DATASETS_META;
  }

  async getDashboard(datasetId, compare, execMode) {
    if (this.backendReachable && execMode !== "offline_preview") {
      const url = `/api/dashboard/${encodeURIComponent(datasetId)}${compare ? `?compare=${encodeURIComponent(compare)}` : ""}`;
      const r = await fetchJsonWithTimeout(url, {}, 5000);
      if (r.ok && r.data) return r.data;
    }
    return DASHBOARD_FIXTURES[datasetId] || DASHBOARD_FIXTURES["INC-001"];
  }

  async openConversation(case_id, compare, execMode) {
    return fetchJsonWithTimeout("/api/conversations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ case_id, compare, query: "Open conversation",
        model_profile: execMode === "live_fallback" ? "fallback" : "primary" })
    }, 10000);
  }

  async startInvestigation({ case_id, query, compare = "wow", focus_slice = null }, execMode) {
    if (this.backendReachable && execMode !== "offline_preview") {
      const isServerReplay = execMode === "server_replay";
      const r = await fetchJsonWithTimeout("/api/investigations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          case_id,
          query,
          compare,
          focus_slice,
          mode: isServerReplay ? "replay" : "agent",
          model_profile: execMode === "live_fallback" ? "fallback" : "primary"
        })
      }, 10000);
      if (!r.ok) {
        return {
          ok: false,
          status: r.status,
          detail: (r.data && (r.data.detail || r.data)) || { error_code: `HTTP_${r.status}`, message: r.error || "Failed to start investigation." }
        };
      }
      return { ok: true, status: r.status, data: r.data };
    }

    // Offline static preview fallback (only when server is unreachable)
    const snap = case_id === "INC-001" ? createReplayInc001V1() : createReplayOtherCase(case_id);
    snap.run_id = `preview_${snap.run_id}`;
    snap.compare_mode_used = compare || "wow";
    snap.focus_slice = focus_slice;
    snap.model_call_status = "REPLAYED";
    previewStore.set(snap.run_id, snap);
    return {
      ok: true,
      status: 200,
      isOfflinePreview: true,
      data: { run_id: snap.run_id, parent_run_id: null, snapshot_version: 1, status: "RUNNING" }
    };
  }

  streamInvestigation(runId, { onProgress, onComplete, onError }) {
    if (this.backendReachable && !String(runId).startsWith("preview_")) {
      let lastSeq = 0;
      let settled = false;
      const es = new EventSource(`/api/investigations/${encodeURIComponent(runId)}/stream`);

      const handleMsg = async (eventType, rawData) => {
        try {
          const parsed = rawData ? JSON.parse(rawData) : {};
          const seq = typeof parsed.seq === "number" ? parsed.seq : lastSeq + 1;
          if (seq <= lastSeq) return;
          lastSeq = seq;
          if (onProgress) onProgress(eventType, parsed);

          if (eventType === "awaiting_supplement" || eventType === "completed" || eventType === "error") {
            settled = true;
            es.close();
            const full = await this.getInvestigation(runId);
            if (eventType === "error" && (!full || full.status === "FAILED")) {
              if (onError) onError(parsed.payload || parsed, full);
            } else if (onComplete) {
              onComplete(full);
            }
          }
        } catch (err) {
          if (onError) onError({ message: String(err) });
        }
      };

      for (const evtName of ["step_started", "tool_called", "tool_result", "ledger_updated", "hypothesis_updated", "awaiting_supplement", "completed", "error"]) {
        es.addEventListener(evtName, (e) => handleMsg(evtName, e.data));
      }

      es.onerror = async () => {
        if (settled) return;
        settled = true;
        es.close();
        const recovered = await this.getInvestigation(runId);
        if (recovered && ["COMPLETED", "AWAITING_SUPPLEMENT"].includes(recovered.status)) {
          if (onComplete) onComplete(recovered);
        } else if (onError) {
          onError({ message: "SSE stream interrupted before completion." }, recovered);
        }
      };

      return () => {
        settled = true;
        es.close();
      };
    }

    // Offline static preview progressive replay
    const targetSnap = previewStore.get(runId) || createReplayInc001V1();
    const evKeys = Object.keys(targetSnap.evidences || {});
    let idx = 0;
    const timer = setInterval(() => {
      if (idx < evKeys.length) {
        const eid = evKeys[idx];
        const ev = targetSnap.evidences[eid];
        if (onProgress) {
          onProgress("tool_result", {
            seq: idx + 1,
            payload: { evidence_id: eid, tool_name: ev.tool_name, summary: ev.summary_text }
          });
        }
        idx += 1;
      } else {
        clearInterval(timer);
        if (onComplete) onComplete(targetSnap);
      }
    }, 160);
    return () => clearInterval(timer);
  }

  async getInvestigation(runId) {
    if (this.backendReachable && !String(runId).startsWith("preview_")) {
      const r = await fetchJsonWithTimeout(`/api/investigations/${encodeURIComponent(runId)}`, {}, 5000);
      if (r.ok && r.data) return r.data;
      return null;
    }
    return previewStore.get(runId) || null;
  }

  async uploadSupplement(parentRunId, { file = null, preset_supplement_id = null, demo_case = null }, execMode) {
    if (this.backendReachable && execMode !== "offline_preview" && !String(parentRunId).startsWith("preview_")) {
      // Synthesize real multipart CSVs for the 2 guardrail test actions against FastAPI validation
      let uploadFile = file;
      if (!uploadFile && demo_case === "invalid422") {
        const badCsv = [
          "date,hour,placement_id,dsp_id,media_type,responses,valid_responses,wins,timeout_count,top_filter_reason_code,top_filter_count",
          "2026-11-18,9,P01_NativeFeed,DSP_PartnerA,Utility_App,38000,42000,20000,1000,ERR_SIZE_MAPPING_MISMATCH,1000"
        ].join("\n") + "\n";
        uploadFile = new File([badCsv], "demo_invalid_422.csv", { type: "text/csv" });
      } else if (!uploadFile && demo_case === "partial") {
        const partialCsv = [
          "date,hour,placement_id,dsp_id,media_type,responses,valid_responses,wins,timeout_count,top_filter_reason_code,top_filter_count",
          "2026-11-18,9,P01_NativeFeed,DSP_PartnerA,Utility_App,353844,,,,,,"
        ].join("\n") + "\n";
        uploadFile = new File([partialCsv], "demo_partial_1h.csv", { type: "text/csv" });
      }

      if (uploadFile) {
        const fd = new FormData();
        fd.append("file", uploadFile);
        const controller = new AbortController();
        const t = setTimeout(() => controller.abort(), 12000);
        try {
          const res = await fetch(`/api/investigations/${encodeURIComponent(parentRunId)}/supplement`, {
            method: "POST",
            body: fd,
            signal: controller.signal
          });
          const data = await res.json().catch(() => ({}));
          clearTimeout(t);
          if (!res.ok) return { ok: false, status: res.status, detail: data.detail || data };
          return { ok: true, status: res.status, data };
        } catch (err) {
          clearTimeout(t);
          return { ok: false, status: 0, detail: { message: String(err) } };
        }
      }

      const r = await fetchJsonWithTimeout(`/api/investigations/${encodeURIComponent(parentRunId)}/supplement`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preset_supplement_id })
      }, 10000);
      if (!r.ok) return { ok: false, status: r.status, detail: (r.data && r.data.detail) || r.data };
      return { ok: true, status: r.status, data: r.data };
    }

    // Offline static preview mode
    if (demo_case === "invalid422") {
      return {
        ok: false,
        status: 422,
        detail: {
          error_code: "FUNNEL_INVARIANT_VIOLATION",
          message: "Preview 422: valid_responses (42,000) > responses (38,000). Parent pause snapshot preserved untouched."
        }
      };
    }
    if (demo_case === "partial") {
      const parent = previewStore.get(parentRunId) || createReplayInc001V1();
      const child = JSON.parse(JSON.stringify(parent));
      child.run_id = `preview_partial_${Date.now()}`;
      child.parent_run_id = parentRunId;
      child.snapshot_version = (parent.snapshot_version || 1) + 1;
      child.status = "AWAITING_SUPPLEMENT";
      child.coverage_report = {
        coverage_status: "PARTIAL",
        covered_keys_count: 1,
        expected_keys_count: 144,
        coverage_ratio: 0.0069,
        matched_both_windows_keys_count: 0,
        covered_fields: ["responses"],
        missing_fields: ["valid_responses", "wins", "timeout_count", "top_filter_reason_code"]
      };
      previewStore.set(child.run_id, child);
      return {
        ok: true,
        status: 200,
        isOfflinePreview: true,
        data: { run_id: child.run_id, parent_run_id: parentRunId, snapshot_version: child.snapshot_version, status: "AWAITING_SUPPLEMENT", deduplicated: false, coverage_report: child.coverage_report }
      };
    }

    if (file) {
      const txt = await file.text();
      if (!txt.includes("responses") || !txt.includes("placement_id")) {
        return {
          ok: false,
          status: 422,
          detail: { error_code: "MISSING_REQUIRED_COLUMNS", message: `CSV "${file.name}" missing required columns.` }
        };
      }
      preset_supplement_id = file.name.toLowerCase().includes("2") || file.name.toLowerCase().includes("timeout") ? "sup_opt_2" : "sup_opt_1";
    }

    const parent = previewStore.get(parentRunId) || createReplayInc001V1();
    const child = createReplayInc001Child(parent, preset_supplement_id || "sup_opt_1");
    child.run_id = `preview_${child.run_id}_${Date.now()}`;
    previewStore.set(child.run_id, child);
    return {
      ok: true,
      status: 200,
      isOfflinePreview: true,
      data: { run_id: child.run_id, parent_run_id: parentRunId, snapshot_version: child.snapshot_version, status: "RUNNING", deduplicated: false }
    };
  }

  async sendFollowupMessage(runId, snapshot, { message }, execMode, lang) {
    if (this.backendReachable && execMode !== "offline_preview" && !String(runId).startsWith("preview_")) {
      const model_profile = execMode === "live_fallback" ? "fallback" : (execMode === "live_primary" ? "primary" : null);
      const r = await fetchJsonWithTimeout(`/api/investigations/${encodeURIComponent(runId)}/message`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message, model_profile })
      }, 35000);
      if (!r.ok) {
        return {
          ok: false,
          status: r.status,
          detail: (r.data && (r.data.detail || r.data)) || { error_code: `HTTP_${r.status}`, message: r.error || "Follow-up request failed." }
        };
      }
      return { ok: true, data: r.data };
    }
    return { ok: true, data: mockFollowupAnswer(snapshot, message, lang) };
  }

  async getEvalSummary(execMode) {
    if (this.backendReachable && execMode !== "offline_preview") {
      const r = await fetchJsonWithTimeout("/api/eval/summary", {}, 4000);
      if (r.ok && r.data) return r.data;
    }
    return { status: "pending" };
  }

  async getEvalComparison(execMode) {
    if (this.backendReachable && execMode !== "offline_preview") {
      const r = await fetchJsonWithTimeout("/api/eval/comparison", {}, 4000);
      if (r.ok && r.data) return r.data;
    }
    return { status: "pending" };
  }
}
