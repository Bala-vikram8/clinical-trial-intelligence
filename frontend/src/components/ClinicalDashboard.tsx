"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  ClipboardCheck,
  Database,
  FileSearch,
  History,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserPlus,
} from "lucide-react";

import * as api from "@/lib/api";
import type {
  AuditEventRecord,
  AuditVerifyResult,
  AuthConfigResponse,
  HumanReviewItem,
  MetricsSummaryResponse,
  PatientRecord,
  ProtocolSummary,
  Role,
  ScreeningRunDetail,
  TrialCandidate,
} from "@/lib/types";
import { CreatePatientModal } from "./CreatePatientModal";
import { IngestProtocolModal } from "./IngestProtocolModal";
import { CriterionStatusBadge, OutcomeBadge, ReviewStatusBadge } from "./StatusBadges";

type TabId = "workbench" | "reviews" | "protocols" | "audit" | "telemetry";

export function ClinicalDashboard() {
  // Auth & RBAC state (strict dev vs production separation)
  const [authConfig, setAuthConfig] = useState<AuthConfigResponse | null>(null);
  const [role, setRole] = useState<Role>("clinician_reviewer");
  const [token, setToken] = useState<string | null>(null);
  const [oidcTokenInput, setOidcTokenInput] = useState<string>("");
  const [subject, setSubject] = useState<string>("dr.patel@demo.local");
  const [authError, setAuthError] = useState<string | null>(null);

  // Navigation & Feedback
  const [activeTab, setActiveTab] = useState<TabId>("workbench");
  const [bannerMsg, setBannerMsg] = useState<{ kind: "info" | "error" | "success"; text: string } | null>(null);

  // Patients & Protocols
  const [patients, setPatients] = useState<PatientRecord[]>([]);
  const [cohortFilter, setCohortFilter] = useState<string>("");
  const [patientSearch, setPatientSearch] = useState<string>("");
  const [selectedPatient, setSelectedPatient] = useState<PatientRecord | null>(null);
  const [createPatientOpen, setCreatePatientOpen] = useState(false);

  const [protocols, setProtocols] = useState<ProtocolSummary[]>([]);
  const [protocolSearch, setProtocolSearch] = useState("");
  const [ingestOpen, setIngestOpen] = useState(false);

  // Search & Screening
  const [retrievalMode, setRetrievalMode] = useState<
    "hybrid_adaptive" | "hybrid_rerank" | "hybrid_rrf" | "dense" | "bm25"
  >("hybrid_adaptive");
  const [searchQuery, setSearchQuery] = useState("");
  const [topK, setTopK] = useState(5);
  const [searchCandidates, setSearchCandidates] = useState<TrialCandidate[]>([]);
  const [screeningRuns, setScreeningRuns] = useState<ScreeningRunDetail[]>([]);
  const [selectedRun, setSelectedRun] = useState<ScreeningRunDetail | null>(null);
  const [screeningBusy, setScreeningBusy] = useState(false);
  const [explainingRunId, setExplainingRunId] = useState<string | null>(null);

  // Human Review Queue
  const [reviews, setReviews] = useState<HumanReviewItem[]>([]);
  const [reviewFilter, setReviewFilter] = useState<string>("PENDING");
  const [reviewNotesById, setReviewNotesById] = useState<Record<string, string>>({});

  // Audit History
  const [auditEvents, setAuditEvents] = useState<AuditEventRecord[]>([]);
  const [auditOutcomeFilter, setAuditOutcomeFilter] = useState<string>("");
  const [auditChainState, setAuditChainState] = useState<AuditVerifyResult | null>(null);

  // Telemetry & Evaluations
  const [metricsSummary, setMetricsSummary] = useState<MetricsSummaryResponse | null>(null);
  const [evalPayload, setEvalPayload] = useState<{
    latest_benchmark_artifact: Record<string, unknown> | null;
    baseline_benchmark_artifact?: Record<string, unknown> | null;
    stored_runs: Array<Record<string, unknown>>;
  } | null>(null);

  const authenticateDevPersona = useCallback(async (targetRole: Role) => {
    const devCreds: Record<Role, { username: string; password: string }> = {
      coordinator: { username: "coord.miller@demo.local", password: "coord-demo-2026!" },
      clinician_reviewer: { username: "dr.patel@demo.local", password: "reviewer-demo-2026!" },
      auditor: { username: "audit.jones@demo.local", password: "auditor-demo-2026!" },
      admin: { username: "admin.ops@demo.local", password: "admin-demo-2026!" },
    };
    const creds = devCreds[targetRole];
    try {
      setAuthError(null);
      const res = await api.devLogin(creds.username, creds.password);
      setToken(res.access_token);
      setRole(res.role);
      setSubject(res.subject);
      return res.access_token;
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed.");
      return null;
    }
  }, []);

  const refreshCoreData = useCallback(
    async (tok: string) => {
      try {
        const [pts, protos, revs, metrics] = await Promise.all([
          api.fetchPatients(tok, cohortFilter || undefined, patientSearch || undefined),
          api.fetchProtocols(tok, protocolSearch || undefined),
          api.fetchReviews(tok, reviewFilter || undefined),
          api.fetchMetricsSummary(tok),
        ]);
        setPatients(pts);
        if (!selectedPatient && pts.length > 0) {
          setSelectedPatient(pts[0]);
        }
        setProtocols(protos);
        setReviews(revs);
        setMetricsSummary(metrics);
      } catch (err) {
        setBannerMsg({
          kind: "error",
          text: err instanceof Error ? err.message : "Failed to load clinical operations data.",
        });
      }
    },
    [cohortFilter, patientSearch, protocolSearch, reviewFilter, selectedPatient]
  );

  useEffect(() => {
    api
      .fetchAuthConfig()
      .then((cfg) => {
        setAuthConfig(cfg);
        if (cfg.dev_auth_enabled) {
          authenticateDevPersona("clinician_reviewer").then((tok) => {
            if (tok) refreshCoreData(tok);
          });
        }
      })
      .catch((err) => {
        setAuthError(err instanceof Error ? err.message : "Failed to load auth configuration.");
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!token) return;
    if (activeTab === "audit") {
      api.fetchAuditEvents(token, auditOutcomeFilter || undefined).then(setAuditEvents).catch(() => {});
    } else if (activeTab === "telemetry") {
      api.fetchMetricsSummary(token).then(setMetricsSummary).catch(() => {});
      api.fetchEvaluations(token).then(setEvalPayload).catch(() => {});
    } else if (activeTab === "reviews") {
      api.fetchReviews(token, reviewFilter || undefined).then(setReviews).catch(() => {});
    }
  }, [activeTab, token, auditOutcomeFilter, reviewFilter]);

  async function handleRoleSwitch(nextRole: Role) {
    if (!authConfig?.dev_auth_enabled) {
      setAuthError("Demo persona switching is disabled in production Entra ID authentication mode.");
      return;
    }
    const tok = await authenticateDevPersona(nextRole);
    if (tok) {
      setBannerMsg({ kind: "info", text: `Authenticated dev persona with server-bound role '${nextRole}'.` });
    }
  }

  async function handleOidcTokenSignIn() {
    const cleaned = oidcTokenInput.trim();
    if (!cleaned) return;
    try {
      setAuthError(null);
      const principal = await api.fetchCurrentPrincipal(cleaned);
      setToken(cleaned);
      setRole(principal.role);
      setSubject(principal.subject);
      setBannerMsg({ kind: "success", text: `Authenticated via ${principal.auth_provider} as ${principal.subject}.` });
      refreshCoreData(cleaned);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "OIDC token verification failed.");
    }
  }

  async function handleRunTrialSearch() {
    if (!token) return;
    setScreeningBusy(true);
    setBannerMsg(null);
    try {
      const res = await api.searchTrials(token, {
        query: searchQuery.trim() || undefined,
        patient_id: !searchQuery.trim() && selectedPatient ? selectedPatient.id : undefined,
        mode: retrievalMode,
        top_k: topK,
      });
      setSearchCandidates(res.candidates);
      setBannerMsg({
        kind: "success",
        text: `Retrieved ${res.candidates.length} ranked protocols using mode '${res.mode}'.`,
      });
    } catch (err) {
      setBannerMsg({ kind: "error", text: err instanceof Error ? err.message : "Trial search failed." });
    } finally {
      setScreeningBusy(false);
    }
  }

  async function handleRunScreening(explicitNctIds?: string[]) {
    if (!token || !selectedPatient) return;
    setScreeningBusy(true);
    setBannerMsg(null);
    try {
      const res = await api.screenPatient(token, {
        patient_id: selectedPatient.id,
        retrieval_mode: retrievalMode,
        top_k: topK,
        nct_ids: explicitNctIds,
        include_explanation: true,
      });
      setScreeningRuns(res.runs);
      setSelectedRun(res.runs[0] || null);
      setBannerMsg({
        kind: "success",
        text: `Screened ${selectedPatient.patient_code} against ${res.runs.length} trials in ${res.total_latency_ms.toFixed(
          1
        )} ms (batch ${res.batch_id.slice(0, 8)}).`,
      });
      refreshCoreData(token);
    } catch (err) {
      setBannerMsg({ kind: "error", text: err instanceof Error ? err.message : "Screening failed." });
    } finally {
      setScreeningBusy(false);
    }
  }

  async function handleExplain(runId: string) {
    if (!token) return;
    setExplainingRunId(runId);
    try {
      const res = await api.generateExplanation(token, runId);
      setScreeningRuns((prev) =>
        prev.map((r) =>
          r.id === runId
            ? { ...r, explanation_text: res.explanation_text, explanation_provider: res.explanation_provider }
            : r
        )
      );
      if (selectedRun?.id === runId) {
        setSelectedRun((prev) =>
          prev
            ? { ...prev, explanation_text: res.explanation_text, explanation_provider: res.explanation_provider }
            : null
        );
      }
    } catch (err) {
      setBannerMsg({ kind: "error", text: err instanceof Error ? err.message : "Explanation failed." });
    } finally {
      setExplainingRunId(null);
    }
  }

  async function handleClaimReview(review: HumanReviewItem) {
    if (!token) return;
    try {
      await api.claimReview(token, review.id, review.version);
      setBannerMsg({ kind: "info", text: `Claimed review ${review.id.slice(0, 8)} (now IN_REVIEW, v${review.version + 1}).` });
      const revs = await api.fetchReviews(token, reviewFilter || undefined);
      setReviews(revs);
    } catch (err) {
      setBannerMsg({ kind: "error", text: err instanceof Error ? err.message : "Unable to claim review." });
    }
  }

  async function handleReviewDecision(
    review: HumanReviewItem,
    decision: "APPROVED_FOR_OUTREACH" | "DECLINED_INELIGIBLE" | "NEEDS_MORE_DATA"
  ) {
    if (!token) return;
    const notes =
      (reviewNotesById[review.id] || "").trim() ||
      `Clinician verification completed (${decision}) after reviewing criterion evidence.`;
    try {
      await api.submitReviewDecision(token, review.id, decision, notes, review.version);
      setBannerMsg({ kind: "success", text: `Review ${review.id.slice(0, 8)} marked ${decision} (v${review.version + 1}).` });
      const [revs, metrics] = await Promise.all([
        api.fetchReviews(token, reviewFilter || undefined),
        api.fetchMetricsSummary(token),
      ]);
      setReviews(revs);
      setMetricsSummary(metrics);
    } catch (err) {
      setBannerMsg({ kind: "error", text: err instanceof Error ? err.message : "Review submission denied." });
    }
  }

  async function handleReopenReview(review: HumanReviewItem) {
    if (!token) return;
    const reason =
      (reviewNotesById[review.id] || "").trim().length >= 10
        ? (reviewNotesById[review.id] || "").trim()
        : "Admin audited reopen requested after updated laboratory documentation arrived.";
    try {
      await api.reopenReview(token, review.id, review.version, reason);
      setBannerMsg({ kind: "info", text: `Admin reopened review ${review.id.slice(0, 8)} to IN_REVIEW.` });
      const revs = await api.fetchReviews(token, reviewFilter || undefined);
      setReviews(revs);
    } catch (err) {
      setBannerMsg({ kind: "error", text: err instanceof Error ? err.message : "Reopen denied." });
    }
  }

  async function handleVerifyAuditChain() {
    if (!token) return;
    try {
      const res = await api.verifyAuditChain(token);
      setAuditChainState(res);
    } catch (err) {
      setBannerMsg({ kind: "error", text: err instanceof Error ? err.message : "Audit verification failed." });
    }
  }

  const evalSystems = useMemo(() => {
    const art = evalPayload?.latest_benchmark_artifact as { systems?: Array<Record<string, unknown>> } | null;
    if (art?.systems) return art.systems;
    const stored = evalPayload?.stored_runs?.[0] as { results?: { systems?: Array<Record<string, unknown>> } } | undefined;
    return stored?.results?.systems || [];
  }, [evalPayload]);

  const patientPresentConds = useMemo(() => {
    if (!selectedPatient) return [];
    return Object.entries(selectedPatient.normalized_profile.conditions || {})
      .filter(([, v]) => v.status === "PRESENT")
      .map(([k, v]) => ({ code: k, ...v }));
  }, [selectedPatient]);

  const patientAbsentConds = useMemo(() => {
    if (!selectedPatient) return [];
    return Object.entries(selectedPatient.normalized_profile.conditions || {})
      .filter(([, v]) => v.status === "ABSENT")
      .map(([k]) => k);
  }, [selectedPatient]);

  return (
    <div className="min-h-screen flex flex-col">
      {/* Safety & Independence Banner */}
      <div className="bg-slate-900 text-slate-100 px-4 py-2 text-xs border-b border-slate-800">
        <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-amber-400 shrink-0" />
            <span>
              <strong>Clinical Decision Support Only (Synthetic Data):</strong> Never makes autonomous clinical
              eligibility or enrollment decisions. Independent implementation referencing public Walgreens clinical
              research initiatives as business context only — not an internal Walgreens system or HIPAA-certified product.
            </span>
          </div>
          <div className="flex items-center gap-2">
            {authConfig?.dev_auth_enabled ? (
              <>
                <span className="text-amber-300 font-medium">Dev Persona:</span>
                <select
                  aria-label="Switch active development persona"
                  value={role}
                  onChange={(e) => handleRoleSwitch(e.target.value as Role)}
                  className="rounded bg-slate-800 border border-slate-700 px-2 py-1 text-xs text-white"
                >
                  <option value="clinician_reviewer">clinician_reviewer (dr.patel)</option>
                  <option value="coordinator">coordinator (coord.miller)</option>
                  <option value="auditor">auditor (audit.jones)</option>
                  <option value="admin">admin (admin.ops)</option>
                </select>
                <span className="text-slate-400 hidden sm:inline">({subject})</span>
              </>
            ) : (
              <div className="flex items-center gap-1.5">
                <span className="text-emerald-300 font-medium">Entra ID OIDC:</span>
                {token ? (
                  <span className="text-slate-200">
                    {subject} ({role})
                  </span>
                ) : (
                  <>
                    <input
                      type="password"
                      placeholder="Paste Entra ID Bearer JWT"
                      value={oidcTokenInput}
                      onChange={(e) => setOidcTokenInput(e.target.value)}
                      className="rounded bg-slate-800 border border-slate-700 px-2 py-0.5 text-xs text-white w-44"
                    />
                    <button
                      onClick={handleOidcTokenSignIn}
                      className="rounded bg-sky-700 px-2 py-0.5 text-xs text-white hover:bg-sky-600"
                    >
                      Sign In
                    </button>
                  </>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Main Header & Navigation */}
      <header className="bg-white border-b border-slate-200 sticky top-0 z-30">
        <div className="max-w-7xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-lg bg-sky-700 text-white flex items-center justify-center font-bold text-sm">
              CTI
            </div>
            <div>
              <h1 className="text-base font-bold text-slate-900 leading-tight">
                Enterprise Clinical Trial Intelligence
              </h1>
              <p className="text-xs text-slate-500">
                Hybrid BM25 + MedCPT + Cross-Encoder Reranking + Deterministic Tri-State Eligibility
              </p>
            </div>
          </div>

          <nav className="flex flex-wrap gap-1.5">
            {[
              { id: "workbench", label: "Screening Workbench", icon: FileSearch },
              {
                id: "reviews",
                label: `Human Review (${metricsSummary?.corpus.pending_human_reviews ?? reviews.length})`,
                icon: ClipboardCheck,
              },
              { id: "protocols", label: `Protocols (${metricsSummary?.corpus.protocols ?? protocols.length})`, icon: Database },
              { id: "audit", label: "Audit Trail", icon: History },
              { id: "telemetry", label: "Performance & Evaluation", icon: BarChart3 },
            ].map((item) => {
              const Icon = item.icon;
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => setActiveTab(item.id as TabId)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition ${
                    active
                      ? "bg-sky-700 text-white shadow-sm"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {item.label}
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      {/* Alerts */}
      <main className="max-w-7xl w-full mx-auto px-4 py-5 flex-1 space-y-5">
        {authError && (
          <div className="rounded-lg bg-rose-50 border border-rose-200 p-3 text-sm text-rose-800">{authError}</div>
        )}
        {bannerMsg && (
          <div
            className={`rounded-lg border p-3 text-sm flex items-center justify-between ${
              bannerMsg.kind === "error"
                ? "bg-rose-50 border-rose-200 text-rose-800"
                : bannerMsg.kind === "success"
                ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                : "bg-sky-50 border-sky-200 text-sky-800"
            }`}
          >
            <span>{bannerMsg.text}</span>
            <button onClick={() => setBannerMsg(null)} className="text-xs underline ml-4">
              Dismiss
            </button>
          </div>
        )}

        {/* TAB 1: WORKBENCH */}
        {activeTab === "workbench" && (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            {/* Left Column: Patient Selection & Summary */}
            <section className="lg:col-span-4 space-y-4">
              <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-semibold text-slate-900">1. Synthetic Patient Selection</h2>
                  <button
                    onClick={() => setCreatePatientOpen(true)}
                    className="inline-flex items-center gap-1 rounded-lg bg-sky-50 text-sky-700 border border-sky-200 px-2.5 py-1 text-xs font-medium hover:bg-sky-100"
                  >
                    <UserPlus className="h-3.5 w-3.5" />
                    New Patient
                  </button>
                </div>

                <div className="flex gap-2">
                  <input
                    type="text"
                    placeholder="Filter code (e.g. SYN-DEV-0001)"
                    value={patientSearch}
                    onChange={(e) => setPatientSearch(e.target.value)}
                    className="flex-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                  />
                  <select
                    value={cohortFilter}
                    onChange={(e) => setCohortFilter(e.target.value)}
                    className="rounded-lg border border-slate-300 px-2 py-1.5 text-xs"
                  >
                    <option value="">All cohorts</option>
                    <option value="dev">dev</option>
                    <option value="test">test</option>
                    <option value="interactive">interactive</option>
                  </select>
                  <button
                    onClick={() => token && refreshCoreData(token)}
                    className="rounded-lg border border-slate-300 p-1.5 text-slate-600 hover:bg-slate-50"
                    title="Refresh patients"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                  </button>
                </div>

                <div className="max-h-52 overflow-y-auto divide-y divide-slate-100 border border-slate-200 rounded-lg">
                  {patients.map((p) => {
                    const active = selectedPatient?.id === p.id;
                    return (
                      <button
                        key={p.id}
                        onClick={() => {
                          setSelectedPatient(p);
                          setScreeningRuns([]);
                          setSelectedRun(null);
                          setSearchCandidates([]);
                        }}
                        className={`w-full text-left px-3 py-2 text-xs transition ${
                          active ? "bg-sky-50 border-l-4 border-l-sky-600" : "hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex items-center justify-between font-semibold text-slate-900">
                          <span>{p.patient_code}</span>
                          <span className="text-[10px] uppercase px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">
                            {p.cohort}
                          </span>
                        </div>
                        <div className="text-slate-500 mt-0.5 truncate">
                          {p.age_years}y {p.sex} ·{" "}
                          {Object.entries(p.normalized_profile.conditions || {})
                            .filter(([, v]) => v.status === "PRESENT")
                            .map(([k]) => k.replace(/_/g, " "))
                            .join(", ") || "No active diagnoses"}
                        </div>
                      </button>
                    );
                  })}
                  {patients.length === 0 && (
                    <div className="p-3 text-xs text-slate-500 text-center">No synthetic patients loaded yet.</div>
                  )}
                </div>
              </div>

              {/* 2. Patient Profile Summary */}
              {selectedPatient && (
                <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4 space-y-3 text-xs">
                  <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                    <h2 className="text-sm font-semibold text-slate-900">2. Normalized Patient Summary</h2>
                    <span className="font-mono text-[11px] text-slate-500">{selectedPatient.patient_code}</span>
                  </div>
                  <div className="grid grid-cols-3 gap-2 text-center">
                    <div className="rounded-lg bg-slate-50 p-2 border border-slate-200">
                      <div className="text-[10px] text-slate-500">Age</div>
                      <div className="font-semibold text-slate-900">{selectedPatient.age_years} yrs</div>
                    </div>
                    <div className="rounded-lg bg-slate-50 p-2 border border-slate-200">
                      <div className="text-[10px] text-slate-500">Sex</div>
                      <div className="font-semibold text-slate-900">{selectedPatient.sex}</div>
                    </div>
                    <div className="rounded-lg bg-slate-50 p-2 border border-slate-200">
                      <div className="text-[10px] text-slate-500">BMI</div>
                      <div className="font-semibold text-slate-900">
                        {selectedPatient.normalized_profile.labs?.bmi?.value ?? "N/A"} kg/m²
                      </div>
                    </div>
                  </div>

                  <div>
                    <div className="font-medium text-slate-700 mb-1">Active Conditions</div>
                    <div className="flex flex-wrap gap-1">
                      {patientPresentConds.map((c) => (
                        <span
                          key={c.code}
                          className="px-2 py-0.5 rounded bg-sky-50 text-sky-800 border border-sky-200 text-[11px]"
                        >
                          {c.code.replace(/_/g, " ")}
                          {c.duration_days ? ` (${Math.round(c.duration_days)}d)` : ""}
                        </span>
                      ))}
                    </div>
                  </div>

                  <div>
                    <div className="font-medium text-slate-700 mb-1">Normalized Labs & Vitals</div>
                    <div className="grid grid-cols-2 gap-1.5">
                      {Object.entries(selectedPatient.normalized_profile.labs || {})
                        .filter(([k]) => !["age", "bmi", "height", "weight"].includes(k))
                        .map(([k, v]) => (
                          <div key={k} className="rounded border border-slate-200 px-2 py-1 bg-slate-50/70">
                            <span className="font-semibold uppercase text-slate-700">{k}:</span>{" "}
                            <span className="text-slate-900">
                              {v.value} {v.unit}
                            </span>
                          </div>
                        ))}
                    </div>
                  </div>

                  <div>
                    <div className="font-medium text-slate-700 mb-1">
                      Explicitly Documented Negative History ({patientAbsentConds.length})
                    </div>
                    <div className="text-[11px] text-slate-500 leading-relaxed">
                      {patientAbsentConds.length > 0
                        ? patientAbsentConds.map((c) => c.replace(/_/g, " ")).join(", ")
                        : "None documented (exclusions will trigger INSUFFICIENT_EVIDENCE abstention)."}
                    </div>
                  </div>
                </div>
              )}
            </section>

            {/* Right Column: Search, Ranked Candidates, Criterion Evaluation, Citations, Checklist */}
            <section className="lg:col-span-8 space-y-4">
              {/* 3. Trial Search & Screening Trigger */}
              <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-slate-900">
                    3. Clinical Trial Retrieval & Candidate Screening
                  </h2>
                  <button
                    onClick={() => setIngestOpen(true)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Ingest CT.gov Protocol
                  </button>
                </div>

                <div className="flex flex-wrap gap-2">
                  <div className="flex-1 min-w-[220px] relative">
                    <Search className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
                    <input
                      type="text"
                      placeholder="Optional search query (leave blank to construct from selected patient)"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 pl-9 pr-3 py-2 text-xs"
                    />
                  </div>
                  <select
                    aria-label="Retrieval mode"
                    value={retrievalMode}
                    onChange={(e) =>
                      setRetrievalMode(
                        e.target.value as "hybrid_adaptive" | "hybrid_rerank" | "hybrid_rrf" | "dense" | "bm25"
                      )
                    }
                    className="rounded-lg border border-slate-300 px-2.5 py-2 text-xs"
                  >
                    <option value="hybrid_adaptive">Hybrid RRF + Adaptive Rerank</option>
                    <option value="hybrid_rerank">Hybrid RRF + Cross-Encoder</option>
                    <option value="hybrid_rrf">Hybrid RRF Only</option>
                    <option value="dense">Dense MedCPT Only</option>
                    <option value="bm25">BM25 Lexical Only</option>
                  </select>
                  <select
                    aria-label="Top K candidates"
                    value={topK}
                    onChange={(e) => setTopK(parseInt(e.target.value, 10))}
                    className="rounded-lg border border-slate-300 px-2 py-2 text-xs"
                  >
                    <option value={3}>Top 3</option>
                    <option value={5}>Top 5</option>
                    <option value={10}>Top 10</option>
                  </select>
                  <button
                    onClick={handleRunTrialSearch}
                    disabled={screeningBusy}
                    className="rounded-lg border border-sky-700 text-sky-700 px-3 py-2 text-xs font-medium hover:bg-sky-50 disabled:opacity-50"
                  >
                    Search Only
                  </button>
                  <button
                    onClick={() => handleRunScreening()}
                    disabled={screeningBusy || !selectedPatient}
                    className="rounded-lg bg-sky-700 text-white px-4 py-2 text-xs font-semibold hover:bg-sky-800 disabled:opacity-50"
                  >
                    {screeningBusy ? "Running Pipeline B..." : "Screen Patient"}
                  </button>
                </div>

                {/* Search-only results preview */}
                {searchCandidates.length > 0 && screeningRuns.length === 0 && (
                  <div className="border-t border-slate-100 pt-3 space-y-2">
                    <div className="text-xs font-medium text-slate-600">
                      Search Results (Click &ldquo;Screen Protocol&rdquo; to evaluate eligibility deterministically)
                    </div>
                    {searchCandidates.map((c) => (
                      <div
                        key={c.nct_id}
                        className="rounded-lg border border-slate-200 p-3 flex items-start justify-between gap-3 text-xs"
                      >
                        <div>
                          <div className="font-semibold text-slate-900">
                            {c.nct_id} · {c.title}
                          </div>
                          <div className="text-slate-500 mt-0.5">
                            BM25 #{c.bm25_rank ?? "-"} | Dense #{c.dense_rank ?? "-"} | RRF{" "}
                            {c.rrf_score?.toFixed(4) ?? "-"} | Rerank {c.rerank_score?.toFixed(3) ?? "-"}
                          </div>
                        </div>
                        <button
                          onClick={() => handleRunScreening([c.nct_id])}
                          disabled={!selectedPatient}
                          className="shrink-0 rounded bg-sky-700 text-white px-2.5 py-1 text-xs font-medium hover:bg-sky-800"
                        >
                          Screen Trial
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* 4 & 5. Ranked Trial Candidates with Eligibility Status Indicators */}
              {screeningRuns.length > 0 && (
                <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <h2 className="text-sm font-semibold text-slate-900">
                      4 & 5. Ranked Trial Candidates & Eligibility Verdicts
                    </h2>
                    <span className="text-xs text-slate-500">Click any trial to inspect criterion evidence</span>
                  </div>
                  <div className="grid grid-cols-1 gap-2">
                    {screeningRuns.map((run) => {
                      const active = selectedRun?.id === run.id;
                      return (
                        <button
                          key={run.id}
                          onClick={() => setSelectedRun(run)}
                          className={`text-left rounded-lg border p-3 transition ${
                            active
                              ? "border-sky-600 bg-sky-50/40 ring-1 ring-sky-600"
                              : "border-slate-200 hover:bg-slate-50"
                          }`}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <span className="font-mono text-xs font-bold text-slate-900">{run.nct_id}</span>
                              <OutcomeBadge outcome={run.outcome} />
                              {run.requires_human_review && (
                                <span className="text-[11px] font-medium text-amber-700 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded-full">
                                  Human Review Required
                                </span>
                              )}
                            </div>
                            <div className="text-[11px] text-slate-500">
                              BM25 #{run.bm25_rank ?? "-"} · Dense #{run.dense_rank ?? "-"} · RRF{" "}
                              {run.rrf_score?.toFixed(4) ?? "-"} · Rerank {run.rerank_score?.toFixed(3) ?? "-"} ·{" "}
                              {run.latency_ms.toFixed(1)}ms
                            </div>
                          </div>
                          <div className="mt-2 flex flex-wrap gap-3 text-xs text-slate-600">
                            <span className="text-emerald-700 font-medium">
                              Met: {run.matched_inclusion_count}
                            </span>
                            <span className="text-rose-700 font-medium">
                              Failed/Excluded: {run.failed_inclusion_count + run.triggered_exclusion_count}
                            </span>
                            <span className="text-amber-700 font-medium">Missing/Unknown: {run.unknown_count}</span>
                            <span className="text-purple-700 font-medium">
                              Unsupported: {run.unsupported_count}
                            </span>
                            <span className="flex items-center gap-1">
                              {run.citation_verified ? (
                                <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
                              ) : (
                                <AlertTriangle className="h-3.5 w-3.5 text-rose-600" />
                              )}
                              Citations {run.citation_verified ? "Verified" : "Unverified"}
                            </span>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* 6, 7, 8. Criterion Evaluation, Citations, Missing Checklist */}
              {selectedRun && (
                <div className="space-y-4">
                  {/* Grounded Explanation + Missing Checklist */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4 space-y-2">
                      <div className="flex items-center justify-between">
                        <h3 className="text-sm font-semibold text-slate-900">
                          7. Grounded Explanation & Citations
                        </h3>
                        <button
                          onClick={() => handleExplain(selectedRun.id)}
                          disabled={explainingRunId === selectedRun.id}
                          className="inline-flex items-center gap-1 text-xs font-medium text-sky-700 hover:underline"
                        >
                          <Sparkles className="h-3.5 w-3.5" />
                          {explainingRunId === selectedRun.id ? "Generating..." : "Refresh Explanation"}
                        </button>
                      </div>
                      <pre className="whitespace-pre-wrap font-sans text-xs text-slate-700 bg-slate-50 rounded-lg p-3 border border-slate-200 max-h-48 overflow-y-auto">
                        {selectedRun.explanation_text || "Click Refresh Explanation to synthesize grounded rationale."}
                      </pre>
                      {selectedRun.explanation_provider && (
                        <div className="text-[11px] text-slate-500">
                          Provider: <span className="font-mono">{selectedRun.explanation_provider}</span>
                        </div>
                      )}
                    </div>

                    <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4 space-y-2">
                      <h3 className="text-sm font-semibold text-slate-900">
                        8. Missing Information Checklist ({selectedRun.missing_checklist.length})
                      </h3>
                      {selectedRun.missing_checklist.length === 0 ? (
                        <div className="text-xs text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg p-3 flex items-center gap-2">
                          <CheckCircle2 className="h-4 w-4" />
                          All required clinical items for evaluated criteria are documented.
                        </div>
                      ) : (
                        <ul className="space-y-1.5 max-h-48 overflow-y-auto text-xs">
                          {selectedRun.missing_checklist.map((m, idx) => (
                            <li
                              key={`${m.item}-${idx}`}
                              className="rounded-lg border border-amber-200 bg-amber-50/70 p-2"
                            >
                              <div className="font-semibold text-amber-900">
                                {m.item} <span className="font-normal text-amber-700">({m.kind})</span>
                              </div>
                              <div className="text-amber-800">{m.required}</div>
                              <div className="text-[11px] text-amber-700">{m.reason}</div>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>

                  {/* 6. Criterion-by-Criterion Table */}
                  <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4 space-y-3">
                    <h3 className="text-sm font-semibold text-slate-900">
                      6. Criterion-by-Criterion Deterministic Evaluation ({selectedRun.criterion_evaluations.length})
                    </h3>
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs border-collapse">
                        <thead>
                          <tr className="border-b border-slate-200 text-slate-500">
                            <th className="py-2 pr-3 font-medium">Polarity</th>
                            <th className="py-2 pr-3 font-medium">Source Criterion Passage (CT.gov)</th>
                            <th className="py-2 pr-3 font-medium">Status</th>
                            <th className="py-2 pr-3 font-medium">Rationale & Normalized Evidence</th>
                            <th className="py-2 font-medium">Citation</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {selectedRun.criterion_evaluations.map((ce) => (
                            <tr key={ce.id} className="align-top">
                              <td className="py-2.5 pr-3 font-mono text-[11px] text-slate-600">{ce.polarity}</td>
                              <td className="py-2.5 pr-3 text-slate-900 max-w-sm">{ce.raw_text}</td>
                              <td className="py-2.5 pr-3">
                                <CriterionStatusBadge status={ce.status} />
                              </td>
                              <td className="py-2.5 pr-3 text-slate-600 max-w-sm">
                                <div>{ce.reason}</div>
                                <div className="text-[10px] font-mono text-slate-400 mt-0.5">
                                  {JSON.stringify(ce.patient_evidence)}
                                </div>
                              </td>
                              <td className="py-2.5 text-[11px]">
                                {ce.citation_verified ? (
                                  <span className="text-emerald-700 font-medium">
                                    Verified ({ce.citation_chunk_id?.slice(0, 8) ?? "ver"}
                                    {ce.citation_char_start !== null && ce.citation_char_start !== undefined
                                      ? ` [${ce.citation_char_start}:${ce.citation_char_end}]`
                                      : ""}
                                    )
                                  </span>
                                ) : (
                                  <span className="text-rose-700 font-medium">Unverified</span>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              )}
            </section>
          </div>
        )}

        {/* TAB 2: HUMAN REVIEW QUEUE */}
        {activeTab === "reviews" && (
          <section className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold text-slate-900">9. Authorized Human Review Queue</h2>
                <p className="text-xs text-slate-500">
                  Mandatory clinician gate before any outreach or clinical escalation. Requires role{" "}
                  <code>clinician_reviewer</code> or <code>admin</code>.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <select
                  value={reviewFilter}
                  onChange={(e) => setReviewFilter(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                >
                  <option value="PENDING">PENDING</option>
                  <option value="IN_REVIEW">IN_REVIEW</option>
                  <option value="NEEDS_MORE_DATA">NEEDS_MORE_DATA</option>
                  <option value="APPROVED_FOR_OUTREACH">APPROVED_FOR_OUTREACH</option>
                  <option value="DECLINED_INELIGIBLE">DECLINED_INELIGIBLE</option>
                  <option value="">All statuses</option>
                </select>
                <button
                  onClick={() => token && api.fetchReviews(token, reviewFilter || undefined).then(setReviews)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs hover:bg-slate-50"
                >
                  Refresh
                </button>
              </div>
            </div>

            <div className="space-y-3">
              {reviews.map((rev) => (
                <div key={rev.id} className="rounded-xl border border-slate-200 p-4 space-y-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-slate-900">{rev.nct_id}</span>
                      <ReviewStatusBadge status={rev.status} />
                      <span className="font-mono text-[11px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-700">
                        v{rev.version}
                      </span>
                      <span className="text-slate-500">Run {rev.screening_run_id.slice(0, 8)}</span>
                      {rev.claimed_by_subject && (
                        <span className="text-indigo-700 text-[11px]">Claimed: {rev.claimed_by_subject}</span>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {rev.trigger_reasons.map((tr) => (
                        <span
                          key={tr}
                          className="px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[11px]"
                        >
                          {tr}
                        </span>
                      ))}
                    </div>
                  </div>

                  {["PENDING", "IN_REVIEW", "NEEDS_MORE_DATA"].includes(rev.status) ? (
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      <input
                        type="text"
                        placeholder="Clinician reviewer rationale (min 5 chars)..."
                        value={reviewNotesById[rev.id] || ""}
                        onChange={(e) =>
                          setReviewNotesById((prev) => ({ ...prev, [rev.id]: e.target.value }))
                        }
                        className="flex-1 min-w-[240px] rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                      />
                      {rev.status !== "IN_REVIEW" && (
                        <button
                          onClick={() => handleClaimReview(rev)}
                          className="rounded-lg bg-indigo-700 text-white px-3 py-1.5 font-medium hover:bg-indigo-800"
                        >
                          Claim
                        </button>
                      )}
                      <button
                        onClick={() => handleReviewDecision(rev, "APPROVED_FOR_OUTREACH")}
                        className="rounded-lg bg-emerald-700 text-white px-3 py-1.5 font-medium hover:bg-emerald-800"
                      >
                        Approve Outreach
                      </button>
                      <button
                        onClick={() => handleReviewDecision(rev, "NEEDS_MORE_DATA")}
                        className="rounded-lg bg-sky-700 text-white px-3 py-1.5 font-medium hover:bg-sky-800"
                      >
                        Request Labs
                      </button>
                      <button
                        onClick={() => handleReviewDecision(rev, "DECLINED_INELIGIBLE")}
                        className="rounded-lg bg-rose-700 text-white px-3 py-1.5 font-medium hover:bg-rose-800"
                      >
                        Decline
                      </button>
                    </div>
                  ) : (
                    <div className="space-y-2">
                      <div className="text-slate-600 bg-slate-50 rounded-lg p-2.5 border border-slate-200 flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <strong>Reviewer:</strong> {rev.reviewer_subject} · <strong>Notes:</strong>{" "}
                          {rev.reviewer_notes}
                        </div>
                        {role === "admin" && (
                          <button
                            onClick={() => handleReopenReview(rev)}
                            className="rounded bg-amber-700 text-white px-2.5 py-1 text-[11px] font-medium hover:bg-amber-800"
                          >
                            Admin Reopen
                          </button>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              ))}
              {reviews.length === 0 && (
                <div className="text-center py-8 text-xs text-slate-500">
                  No review items match the selected filter.
                </div>
              )}
            </div>
          </section>
        )}

        {/* TAB 3: PROTOCOLS REGISTRY */}
        {activeTab === "protocols" && (
          <section className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-slate-900">
                Ingested ClinicalTrials.gov v2 Protocol Corpus
              </h2>
              <div className="flex gap-2">
                <input
                  type="text"
                  placeholder="Search NCT ID or title..."
                  value={protocolSearch}
                  onChange={(e) => setProtocolSearch(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                />
                <button
                  onClick={() => token && api.fetchProtocols(token, protocolSearch || undefined).then(setProtocols)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs hover:bg-slate-50"
                >
                  Filter
                </button>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="py-2 pr-3">NCT ID</th>
                    <th className="py-2 pr-3">Title</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Phase</th>
                    <th className="py-2">Conditions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {protocols.map((p) => (
                    <tr key={p.id}>
                      <td className="py-2.5 pr-3 font-mono font-semibold text-sky-800">{p.nct_id}</td>
                      <td className="py-2.5 pr-3 text-slate-900 max-w-md">{p.title}</td>
                      <td className="py-2.5 pr-3">{p.status}</td>
                      <td className="py-2.5 pr-3">{p.phase || "N/A"}</td>
                      <td className="py-2.5 text-slate-600">{(p.conditions || []).slice(0, 3).join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {/* TAB 4: AUDIT HISTORY */}
        {activeTab === "audit" && (
          <section className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  10. Tamper-Evident Append-Only Audit History
                </h2>
                <p className="text-xs text-slate-500">
                  Every authentication event, ingestion, screening batch, access denial, and review transition is
                  sequence-numbered, hash-chained via SHA-256, and protected by PostgreSQL append-only triggers
                  (tamper-evident; external WORM storage required for true immutability).
                </p>
              </div>
              <div className="flex items-center gap-2">
                <select
                  value={auditOutcomeFilter}
                  onChange={(e) => setAuditOutcomeFilter(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                >
                  <option value="">All outcomes</option>
                  <option value="SUCCESS">SUCCESS</option>
                  <option value="DENIED">DENIED (RBAC/Auth)</option>
                  <option value="FAILED_CLOSED">FAILED_CLOSED</option>
                </select>
                <button
                  onClick={handleVerifyAuditChain}
                  className="rounded-lg bg-slate-900 text-white px-3 py-1.5 text-xs font-medium hover:bg-slate-800"
                >
                  Verify Hash Chain
                </button>
              </div>
            </div>

            {auditChainState && (
              <div
                className={`rounded-lg border p-3 text-xs space-y-1 ${
                  auditChainState.chain_valid
                    ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                    : "bg-rose-50 border-rose-200 text-rose-800"
                }`}
              >
                <div className="font-medium">
                  Tamper-Evident Hash Chain Integrity:{" "}
                  {auditChainState.chain_valid ? "VALID" : "TAMPERING DETECTED"} across{" "}
                  {auditChainState.event_count} append-only events (DB Trigger:{" "}
                  {auditChainState.db_append_only_trigger_active ? "ACTIVE" : "INACTIVE"}).
                </div>
                {auditChainState.integrity_scope_note && (
                  <div className="text-[11px] opacity-85">{auditChainState.integrity_scope_note}</div>
                )}
              </div>
            )}

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="py-2 pr-3">Timestamp</th>
                    <th className="py-2 pr-3">Event Type</th>
                    <th className="py-2 pr-3">Actor (Role)</th>
                    <th className="py-2 pr-3">Resource</th>
                    <th className="py-2 pr-3">Outcome</th>
                    <th className="py-2">SHA-256 Prefix</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {auditEvents.map((ev) => (
                    <tr key={ev.id}>
                      <td className="py-2 pr-3 font-mono text-[11px] text-slate-500">
                        {new Date(ev.created_at).toLocaleString()}
                      </td>
                      <td className="py-2 pr-3 font-medium text-slate-900">{ev.event_type}</td>
                      <td className="py-2 pr-3 text-slate-700">
                        {ev.actor_subject} <span className="text-slate-400">({ev.actor_role})</span>
                      </td>
                      <td className="py-2 pr-3 font-mono text-[11px]">
                        {ev.resource_type}:{ev.resource_id}
                      </td>
                      <td className="py-2 pr-3">
                        <span
                          className={`px-2 py-0.5 rounded text-[11px] font-semibold ${
                            ev.outcome === "SUCCESS"
                              ? "bg-emerald-50 text-emerald-700"
                              : "bg-rose-50 text-rose-700"
                          }`}
                        >
                          {ev.outcome}
                        </span>
                      </td>
                      <td className="py-2 font-mono text-[11px] text-slate-500">{ev.event_hash.slice(0, 14)}…</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {/* TAB 5: SYSTEM PERFORMANCE & EVALUATION */}
        {activeTab === "telemetry" && (
          <div className="space-y-5">
            {/* 11. System Performance */}
            <section className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                  <Activity className="h-4 w-4 text-sky-700" />
                  11. System Performance & OpenTelemetry Metrics
                </h2>
                <button
                  onClick={() => {
                    if (!token) return;
                    api.fetchMetricsSummary(token).then(setMetricsSummary);
                    api.fetchEvaluations(token).then(setEvalPayload);
                  }}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs hover:bg-slate-50"
                >
                  Refresh Metrics
                </button>
              </div>

              {metricsSummary && (
                <>
                  <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3 text-center text-xs">
                    {[
                      { label: "Protocols", val: metricsSummary.corpus.protocols },
                      { label: "Versions", val: metricsSummary.corpus.protocol_versions },
                      { label: "Vector Chunks", val: metricsSummary.corpus.chunks },
                      { label: "Synthetic Patients", val: metricsSummary.corpus.synthetic_patients },
                      { label: "Screening Runs", val: metricsSummary.corpus.screening_runs },
                      { label: "Pending Reviews", val: metricsSummary.corpus.pending_human_reviews },
                      { label: "Audit Events", val: metricsSummary.corpus.audit_events },
                    ].map((card) => (
                      <div key={card.label} className="rounded-lg bg-slate-50 border border-slate-200 p-3">
                        <div className="text-[11px] text-slate-500">{card.label}</div>
                        <div className="text-lg font-bold text-slate-900 mt-0.5">{card.val}</div>
                      </div>
                    ))}
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                    <div className="rounded-lg border border-slate-200 p-3 space-y-1">
                      <div className="font-semibold text-slate-800">Service Health</div>
                      <div>
                        PostgreSQL + pgvector:{" "}
                        <strong className={metricsSummary.health.database_connected ? "text-emerald-700" : "text-rose-700"}>
                          {metricsSummary.health.database_connected ? "Connected" : "Disconnected"}
                        </strong>
                      </div>
                      <div>
                        Embedding Service:{" "}
                        <strong className={metricsSummary.health.embedding_healthy ? "text-emerald-700" : "text-rose-700"}>
                          {metricsSummary.health.embedding_provider}
                        </strong>
                      </div>
                      <div>
                        Total HTTP Requests: <strong>{metricsSummary.telemetry.total_requests}</strong> · Recent/min:{" "}
                        <strong>{metricsSummary.telemetry.requests_per_minute_recent}</strong>
                      </div>
                    </div>

                    <div className="rounded-lg border border-slate-200 p-3 overflow-x-auto">
                      <div className="font-semibold text-slate-800 mb-2">Pipeline Stage Latencies (ms)</div>
                      <table className="w-full text-left">
                        <thead>
                          <tr className="text-slate-500 border-b border-slate-200">
                            <th className="py-1 pr-2">Stage</th>
                            <th className="py-1 pr-2">N</th>
                            <th className="py-1 pr-2">P50</th>
                            <th className="py-1 pr-2">P95</th>
                            <th className="py-1">Max</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {metricsSummary.telemetry.stages.map((st) => (
                            <tr key={st.stage}>
                              <td className="py-1 pr-2 font-mono">{st.stage}</td>
                              <td className="py-1 pr-2">{st.count}</td>
                              <td className="py-1 pr-2">{st.p50_ms.toFixed(1)}</td>
                              <td className="py-1 pr-2">{st.p95_ms.toFixed(1)}</td>
                              <td className="py-1">{st.max_ms.toFixed(1)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </>
              )}
            </section>

            {/* 12. Evaluation Results Dashboard */}
            <section className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 space-y-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  12. Independent Retrieval, Eligibility & Complete Pipeline Benchmark (Configs A–G)
                </h2>
                <p className="text-xs text-slate-500">
                  Separated retrieval evaluation (A–E), isolated deterministic eligibility (F), and complete end-to-end
                  screening pipeline (G, where missed eligible trials count as pipeline failures) with 95% CIs.
                </p>
              </div>

              {evalSystems.length === 0 ? (
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600">
                  No benchmark results loaded yet. Run <code>python scripts/run_benchmarks.py</code> inside the backend
                  container to execute Systems A–E and populate <code>results/benchmark_latest.json</code>.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-slate-200 text-slate-500">
                        <th className="py-2 pr-3">System Configuration</th>
                        <th className="py-2 pr-3">Recall@5</th>
                        <th className="py-2 pr-3">Recall@10</th>
                        <th className="py-2 pr-3">P@5</th>
                        <th className="py-2 pr-3">MRR</th>
                        <th className="py-2 pr-3">Elig. F1</th>
                        <th className="py-2 pr-3">False Elig. Rate</th>
                        <th className="py-2 pr-3">FNR</th>
                        <th className="py-2 pr-3">Abst. P/R</th>
                        <th className="py-2 pr-3">Citation Valid.</th>
                        <th className="py-2">P50 / P95 ms</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {evalSystems.map((sysRow, idx) => (
                        <tr key={idx}>
                          <td className="py-2.5 pr-3 font-semibold text-slate-900">
                            {String(sysRow.label || sysRow.system_id)}
                          </td>
                          <td className="py-2.5 pr-3">{sysRow.recall_at_5 !== null && sysRow.recall_at_5 !== undefined ? String(sysRow.recall_at_5) : "N/A"}</td>
                          <td className="py-2.5 pr-3">{sysRow.recall_at_10 !== null && sysRow.recall_at_10 !== undefined ? String(sysRow.recall_at_10) : "N/A"}</td>
                          <td className="py-2.5 pr-3">{sysRow.precision_at_5 !== null && sysRow.precision_at_5 !== undefined ? String(sysRow.precision_at_5) : "N/A"}</td>
                          <td className="py-2.5 pr-3">{sysRow.mrr !== null && sysRow.mrr !== undefined ? String(sysRow.mrr) : "N/A"}</td>
                          <td className="py-2.5 pr-3 font-semibold text-sky-800">
                            {sysRow.eligibility_f1 !== null && sysRow.eligibility_f1 !== undefined ? String(sysRow.eligibility_f1) : "N/A"}
                          </td>
                          <td className="py-2.5 pr-3 text-rose-700">
                            {sysRow.false_eligibility_rate !== null && sysRow.false_eligibility_rate !== undefined ? String(sysRow.false_eligibility_rate) : "N/A"}
                          </td>
                          <td className="py-2.5 pr-3">{sysRow.false_negative_rate !== null && sysRow.false_negative_rate !== undefined ? String(sysRow.false_negative_rate) : "N/A"}</td>
                          <td className="py-2.5 pr-3">
                            {sysRow.abstention_precision !== null && sysRow.abstention_precision !== undefined
                              ? `${String(sysRow.abstention_precision)} / ${String(sysRow.abstention_recall ?? "-")}`
                              : "N/A"}
                          </td>
                          <td className="py-2.5 pr-3">{sysRow.citation_validity !== null && sysRow.citation_validity !== undefined ? String(sysRow.citation_validity) : "N/A"}</td>
                          <td className="py-2.5">
                            {String(sysRow.p50_latency_ms ?? "-")} / {String(sysRow.p95_latency_ms ?? "-")}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </div>
        )}
      </main>

      <CreatePatientModal
        open={createPatientOpen}
        onClose={() => setCreatePatientOpen(false)}
        onCreate={async (payload) => {
          if (!token) return;
          const created = await api.createPatient(token, payload);
          setSelectedPatient(created);
          setBannerMsg({ kind: "success", text: `Created synthetic patient ${created.patient_code}.` });
          refreshCoreData(token);
        }}
      />

      <IngestProtocolModal
        open={ingestOpen}
        onClose={() => setIngestOpen(false)}
        onIngest={async (payload) => {
          if (!token) return;
          const res = await api.ingestProtocol(token, payload);
          setBannerMsg({
            kind: "success",
            text: `Ingested ${res.total_processed} protocol(s): ${res.ingested.map((i) => i.nct_id).join(", ")}`,
          });
          refreshCoreData(token);
        }}
      />
    </div>
  );
}
