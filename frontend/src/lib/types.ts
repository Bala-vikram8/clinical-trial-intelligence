export type Role = "coordinator" | "clinician_reviewer" | "auditor" | "admin";

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  role: Role;
  subject: string;
  expires_at: string;
}

export interface PatientRecord {
  id: string;
  patient_code: string;
  cohort: string;
  age_years: number;
  sex: string;
  raw_profile: {
    demographics?: { age_years?: number; sex?: string };
    vitals?: Record<string, { value: number; unit?: string; measured_at?: string }>;
    labs?: Record<string, { value: number; unit?: string; measured_at?: string }>;
    conditions?: Array<{ code: string; status: string; label?: string; duration_days?: number; days_since_event?: number }>;
    medications?: Array<{ code: string; status: string; label?: string; duration_days?: number; days_since_last_dose?: number }>;
    clinical_notes?: string;
  };
  normalized_profile: {
    age_years: number;
    sex: string;
    labs: Record<string, { value: number; unit: string; age_days?: number | null; raw_value?: number; raw_unit?: string }>;
    conditions: Record<string, { status: string; duration_days?: number | null; days_since_event?: number | null; label?: string }>;
    medications: Record<string, { status: string; duration_days?: number | null; days_since_last_dose?: number | null; label?: string }>;
    query_summary: string;
  };
  created_at: string;
}

export interface ProtocolSummary {
  id: string;
  nct_id: string;
  title: string;
  phase: string | null;
  status: string | null;
  study_type: string | null;
  conditions: string[];
  active_version_id: string | null;
  updated_at: string;
}

export interface TrialCandidate {
  nct_id: string;
  protocol_id: string;
  protocol_version_id: string;
  version_number: number;
  title: string;
  phase: string | null;
  status: string | null;
  conditions: string[];
  best_passage: string;
  bm25_rank: number | null;
  bm25_score: number | null;
  dense_rank: number | null;
  dense_score: number | null;
  rrf_rank: number | null;
  rrf_score: number | null;
  rerank_rank: number | null;
  rerank_score: number | null;
}

export interface CriterionEvaluation {
  id: string;
  polarity: string;
  raw_text: string;
  rule_summary: string;
  status: string;
  patient_evidence: Record<string, unknown>;
  citation_chunk_id: string | null;
  citation_verified: boolean;
  reason: string;
}

export interface ScreeningRunDetail {
  id: string;
  batch_id: string | null;
  patient_id: string;
  protocol_version_id: string;
  nct_id: string;
  outcome: "POTENTIALLY_ELIGIBLE" | "INELIGIBLE" | "INSUFFICIENT_EVIDENCE";
  bm25_rank: number | null;
  bm25_score: number | null;
  dense_rank: number | null;
  dense_score: number | null;
  rrf_rank: number | null;
  rrf_score: number | null;
  rerank_rank: number | null;
  rerank_score: number | null;
  matched_inclusion_count: number;
  failed_inclusion_count: number;
  triggered_exclusion_count: number;
  unknown_count: number;
  unsupported_count: number;
  citation_verified: boolean;
  requires_human_review: boolean;
  latency_ms: number;
  created_at: string;
  missing_checklist: Array<{ item: string; kind: string; required: string; reason: string }>;
  citations: Array<{
    nct_id: string;
    protocol_version_id: string;
    chunk_id: string | null;
    polarity: string;
    quoted_text: string;
  }>;
  explanation_text: string | null;
  explanation_provider: string | null;
  criterion_evaluations: CriterionEvaluation[];
}

export interface ScreenResponse {
  batch_id: string;
  patient_id: string;
  query_text: string;
  retrieval_mode: string;
  total_latency_ms: number;
  runs: ScreeningRunDetail[];
}

export interface HumanReviewItem {
  id: string;
  screening_run_id: string;
  patient_id: string;
  nct_id: string;
  protocol_version_id: string;
  trigger_reasons: string[];
  status: "PENDING" | "APPROVED_FOR_OUTREACH" | "DECLINED_INELIGIBLE" | "NEEDS_MORE_DATA";
  assigned_role: string;
  reviewer_subject: string | null;
  reviewer_notes: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface AuditEventRecord {
  id: string;
  event_type: string;
  actor_subject: string;
  actor_role: string;
  resource_type: string;
  resource_id: string;
  http_method: string | null;
  http_path: string | null;
  status_code: number | null;
  outcome: string;
  details: Record<string, unknown>;
  previous_hash: string;
  event_hash: string;
  created_at: string;
}

export interface MetricsSummaryResponse {
  telemetry: {
    uptime_seconds: number;
    total_requests: number;
    requests_per_minute_recent: number;
    avg_rps_since_boot: number;
    status_counts: Record<string, number>;
    error_counts: Record<string, number>;
    stages: Array<{
      stage: string;
      count: number;
      p50_ms: number;
      p95_ms: number;
      mean_ms: number;
      max_ms: number;
    }>;
  };
  corpus: {
    protocols: number;
    protocol_versions: number;
    chunks: number;
    synthetic_patients: number;
    screening_runs: number;
    pending_human_reviews: number;
    audit_events: number;
  };
  health: {
    database_connected: boolean;
    embedding_healthy: boolean;
    embedding_provider: string;
  };
}

export interface EvaluationBenchmarkArtifact {
  run_name?: string;
  generated_at?: string;
  dataset_split?: string;
  corpus_protocol_count?: number;
  query_count?: number;
  pair_count?: number;
  systems?: Array<Record<string, unknown>>;
}
