"use client";

import React, { useState } from "react";
import { X } from "lucide-react";

interface Props {
  open: boolean;
  onClose: () => void;
  onIngest: (payload: { nct_ids?: string[]; query_cond?: string; max_studies?: number }) => Promise<void>;
}

export function IngestProtocolModal({ open, onClose, onIngest }: Props) {
  const [nctInput, setNctInput] = useState("");
  const [queryCond, setQueryCond] = useState("Type 2 Diabetes");
  const [maxStudies, setMaxStudies] = useState("3");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const nctIds = nctInput
        .split(",")
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean);
      await onIngest(
        nctIds.length > 0
          ? { nct_ids: nctIds }
          : { query_cond: queryCond.trim(), max_studies: parseInt(maxStudies, 10) || 3 }
      );
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ingestion failed.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="w-full max-w-md rounded-xl bg-white shadow-xl border border-slate-200">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <h3 className="text-base font-semibold text-slate-900">Ingest ClinicalTrials.gov v2 Protocol</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-700" aria-label="Close">
            <X className="h-5 w-5" />
          </button>
        </div>
        <form onSubmit={handleSubmit} className="space-y-4 p-5 text-sm">
          {error && <div className="rounded-lg bg-rose-50 p-3 text-rose-700 border border-rose-200">{error}</div>}
          <div>
            <label className="block font-medium text-slate-700 mb-1">Specific NCT IDs (comma-separated, optional)</label>
            <input
              type="text"
              placeholder="e.g. NCT05357235, NCT04512345"
              value={nctInput}
              onChange={(e) => setNctInput(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2"
            />
          </div>
          <div className="grid grid-cols-3 gap-2">
            <div className="col-span-2">
              <label className="block font-medium text-slate-700 mb-1">Or Search Condition</label>
              <input
                type="text"
                value={queryCond}
                disabled={nctInput.trim().length > 0}
                onChange={(e) => setQueryCond(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 disabled:bg-slate-100"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Max Studies</label>
              <input
                type="number"
                value={maxStudies}
                disabled={nctInput.trim().length > 0}
                onChange={(e) => setMaxStudies(e.target.value)}
                min={1}
                max={20}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 disabled:bg-slate-100"
              />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-300 px-4 py-2 text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg bg-sky-700 px-4 py-2 font-medium text-white hover:bg-sky-800 disabled:opacity-50"
            >
              {submitting ? "Ingesting & Embedding..." : "Ingest Protocol(s)"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
