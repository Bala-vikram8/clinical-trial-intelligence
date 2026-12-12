import type {
  AuditEventRecord,
  AuditVerifyResult,
  AuthConfigResponse,
  AuthTokenResponse,
  HumanReviewItem,
  MetricsSummaryResponse,
  PatientRecord,
  ProtocolSummary,
  Role,
  ScreenResponse,
  ScreeningRunDetail,
  TrialCandidate,
} from "./types";

const BASE = "/proxy/api/v1";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const res = await fetch(`${BASE}${path}`, {
    ...options,
    headers,
    cache: "no-store",
  });
  const text = await res.text();
  let parsed: Record<string, unknown> = {};
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = { detail: text };
    }
  }
  if (!res.ok) {
    const msg =
      (parsed.detail as string) ||
      (parsed.error as string) ||
      `HTTP ${res.status}`;
    throw new ApiError(res.status, msg);
  }
  return parsed as T;
}

export async function fetchAuthConfig(): Promise<AuthConfigResponse> {
  return apiFetch<AuthConfigResponse>("/auth/config");
}

export async function devLogin(username: string, password: string): Promise<AuthTokenResponse> {
  return apiFetch<AuthTokenResponse>("/auth/dev-login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export async function fetchCurrentPrincipal(
  token: string
): Promise<{ subject: string; role: Role; auth_provider: string; display_name: string }> {
  return apiFetch("/auth/me", {}, token);
}

export async function fetchPatients(token: string, cohort?: string, q?: string): Promise<PatientRecord[]> {
  const params = new URLSearchParams({ limit: "60" });
  if (cohort) params.set("cohort", cohort);
  if (q) params.set("q", q);
  return apiFetch<PatientRecord[]>(`/patients?${params.toString()}`, {}, token);
}

export async function createPatient(
  token: string,
  payload: Record<string, unknown>
): Promise<PatientRecord> {
  return apiFetch<PatientRecord>(
    "/patients",
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
}

export async function fetchProtocols(token: string, q?: string): Promise<ProtocolSummary[]> {
  const params = new URLSearchParams({ limit: "60" });
  if (q) params.set("q", q);
  return apiFetch<ProtocolSummary[]>(`/protocols?${params.toString()}`, {}, token);
}

export async function ingestProtocol(
  token: string,
  payload: { nct_ids?: string[]; query_cond?: string; max_studies?: number }
): Promise<{ total_processed: number; ingested: Array<{ nct_id: string; version_number: number; title: string }> }> {
  return apiFetch(
    "/protocols/ingest",
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
}

export async function searchTrials(
  token: string,
  payload: {
    query?: string;
    patient_id?: string;
    mode: string;
    top_k?: number;
    status_filter?: string;
    condition_filter?: string;
  }
): Promise<{ mode: string; query_used: string; candidates: TrialCandidate[] }> {
  return apiFetch("/trials/search", { method: "POST", body: JSON.stringify(payload) }, token);
}

export async function screenPatient(
  token: string,
  payload: {
    patient_id: string;
    retrieval_mode: string;
    top_k: number;
    status_filter?: string;
    condition_filter?: string;
    nct_ids?: string[];
    include_explanation?: boolean;
  }
): Promise<ScreenResponse> {
  return apiFetch<ScreenResponse>(
    "/screening/screen",
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
}

export async function generateExplanation(
  token: string,
  runId: string
): Promise<{ run_id: string; explanation_text: string; explanation_provider: string; citation_verified: boolean }> {
  return apiFetch(`/screening/runs/${runId}/explain`, { method: "POST" }, token);
}

export async function fetchScreeningRun(token: string, runId: string): Promise<ScreeningRunDetail> {
  return apiFetch<ScreeningRunDetail>(`/screening/runs/${runId}`, {}, token);
}

export async function fetchReviews(token: string, statusFilter?: string): Promise<HumanReviewItem[]> {
  const params = new URLSearchParams({ limit: "80" });
  if (statusFilter) params.set("status_filter", statusFilter);
  return apiFetch<HumanReviewItem[]>(`/reviews?${params.toString()}`, {}, token);
}

export async function claimReview(
  token: string,
  reviewId: string,
  expectedVersion: number
): Promise<HumanReviewItem> {
  return apiFetch<HumanReviewItem>(
    `/reviews/${reviewId}/claim`,
    {
      method: "POST",
      body: JSON.stringify({ expected_version: expectedVersion }),
    },
    token
  );
}

export async function submitReviewDecision(
  token: string,
  reviewId: string,
  decision: "APPROVED_FOR_OUTREACH" | "DECLINED_INELIGIBLE" | "NEEDS_MORE_DATA",
  reviewerNotes: string,
  expectedVersion: number
): Promise<HumanReviewItem> {
  return apiFetch<HumanReviewItem>(
    `/reviews/${reviewId}/decision`,
    {
      method: "POST",
      body: JSON.stringify({
        decision,
        reviewer_notes: reviewerNotes,
        expected_version: expectedVersion,
      }),
    },
    token
  );
}

export async function reopenReview(
  token: string,
  reviewId: string,
  expectedVersion: number,
  reopenReason: string
): Promise<HumanReviewItem> {
  return apiFetch<HumanReviewItem>(
    `/reviews/${reviewId}/reopen`,
    {
      method: "POST",
      body: JSON.stringify({
        expected_version: expectedVersion,
        reopen_reason: reopenReason,
      }),
    },
    token
  );
}

export async function fetchAuditEvents(token: string, outcome?: string): Promise<AuditEventRecord[]> {
  const params = new URLSearchParams({ limit: "100" });
  if (outcome) params.set("outcome", outcome);
  return apiFetch<AuditEventRecord[]>(`/audit?${params.toString()}`, {}, token);
}

export async function verifyAuditChain(token: string): Promise<AuditVerifyResult> {
  return apiFetch<AuditVerifyResult>("/audit/verify", {}, token);
}

export async function fetchMetricsSummary(token: string): Promise<MetricsSummaryResponse> {
  return apiFetch<MetricsSummaryResponse>("/metrics/summary", {}, token);
}

export async function fetchEvaluations(token: string): Promise<{
  latest_benchmark_artifact: Record<string, unknown> | null;
  baseline_benchmark_artifact?: Record<string, unknown> | null;
  stored_runs: Array<Record<string, unknown>>;
}> {
  return apiFetch("/evaluations", {}, token);
}
