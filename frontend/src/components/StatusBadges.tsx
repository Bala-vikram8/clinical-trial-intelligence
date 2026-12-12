import React from "react";

export function OutcomeBadge({ outcome }: { outcome: string }) {
  const styles: Record<string, string> = {
    POTENTIALLY_ELIGIBLE: "bg-emerald-50 text-emerald-800 border-emerald-200",
    INELIGIBLE: "bg-rose-50 text-rose-800 border-rose-200",
    INSUFFICIENT_EVIDENCE: "bg-amber-50 text-amber-800 border-amber-200",
  };
  const labels: Record<string, string> = {
    POTENTIALLY_ELIGIBLE: "POTENTIALLY ELIGIBLE",
    INELIGIBLE: "INELIGIBLE",
    INSUFFICIENT_EVIDENCE: "INSUFFICIENT EVIDENCE",
  };
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
        styles[outcome] || "bg-slate-100 text-slate-700 border-slate-200"
      }`}
    >
      {labels[outcome] || outcome}
    </span>
  );
}

export function CriterionStatusBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    MET: "bg-emerald-50 text-emerald-700 border-emerald-200",
    NOT_MET: "bg-rose-50 text-rose-700 border-rose-200",
    UNKNOWN: "bg-amber-50 text-amber-700 border-amber-200",
    UNSUPPORTED: "bg-purple-50 text-purple-800 border-purple-200",
    NEEDS_CONSENT_VERIFICATION: "bg-sky-50 text-sky-800 border-sky-200",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-semibold border ${
        styles[status] || "bg-slate-100 text-slate-700 border-slate-200"
      }`}
    >
      {status}
    </span>
  );
}

export function ReviewStatusBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    PENDING: "bg-amber-50 text-amber-800 border-amber-200",
    IN_REVIEW: "bg-indigo-50 text-indigo-800 border-indigo-200",
    APPROVED_FOR_OUTREACH: "bg-emerald-50 text-emerald-800 border-emerald-200",
    DECLINED_INELIGIBLE: "bg-rose-50 text-rose-800 border-rose-200",
    NEEDS_MORE_DATA: "bg-sky-50 text-sky-800 border-sky-200",
  };
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
        styles[status] || "bg-slate-100 text-slate-700 border-slate-200"
      }`}
    >
      {status}
    </span>
  );
}
