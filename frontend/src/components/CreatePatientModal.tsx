"use client";

import React, { useState } from "react";
import { X } from "lucide-react";

interface Props {
  open: boolean;
  onClose: () => void;
  onCreate: (payload: Record<string, unknown>) => Promise<void>;
}

export function CreatePatientModal({ open, onClose, onCreate }: Props) {
  const [age, setAge] = useState("58");
  const [sex, setSex] = useState<"MALE" | "FEMALE">("FEMALE");
  const [weight, setWeight] = useState("172");
  const [weightUnit, setWeightUnit] = useState<"lb" | "kg">("lb");
  const [height, setHeight] = useState("65");
  const [heightUnit, setHeightUnit] = useState<"in" | "cm">("in");
  const [primaryCondition, setPrimaryCondition] = useState("type_2_diabetes");
  const [hba1c, setHba1c] = useState("8.2");
  const [egfr, setEgfr] = useState("68");
  const [includeEgfr, setIncludeEgfr] = useState(true);
  const [documentNegatives, setDocumentNegatives] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const labs: Record<string, unknown> = {};
      if (hba1c.trim()) {
        labs.hba1c = { value: parseFloat(hba1c), unit: "%", measured_at: new Date().toISOString() };
      }
      if (includeEgfr && egfr.trim()) {
        labs.egfr = { value: parseFloat(egfr), unit: "mL/min/1.73m2", measured_at: new Date().toISOString() };
      }

      const conditions: Array<Record<string, unknown>> = [
        { code: primaryCondition, status: "PRESENT", duration_days: 540 },
      ];
      if (documentNegatives) {
        for (const neg of [
          "type_1_diabetes",
          "diabetic_ketoacidosis",
          "heart_failure",
          "myocardial_infarction",
          "stroke",
          "pregnancy",
          "lactation",
          "hepatitis_b",
          "hepatitis_c",
          "hiv",
          "cirrhosis",
          "active_infection",
          "malignancy",
        ]) {
          if (neg !== primaryCondition) {
            conditions.push({ code: neg, status: "ABSENT" });
          }
        }
      }

      await onCreate({
        cohort: "interactive",
        age_years: parseFloat(age),
        sex,
        vitals: {
          weight: { value: parseFloat(weight), unit: weightUnit },
          height: { value: parseFloat(height), unit: heightUnit },
        },
        labs,
        conditions,
        medications:
          primaryCondition === "type_2_diabetes"
            ? [{ code: "metformin", status: "PRESENT", duration_days: 365 }]
            : [],
        clinical_notes: `Interactive synthetic patient (${primaryCondition}) created via operations UI.`,
      });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create synthetic patient.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="w-full max-w-lg rounded-xl bg-white shadow-xl border border-slate-200">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <h3 className="text-base font-semibold text-slate-900">Create Synthetic Patient Profile</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-700" aria-label="Close modal">
            <X className="h-5 w-5" />
          </button>
        </div>
        <form onSubmit={handleSubmit} className="space-y-4 p-5 text-sm">
          {error && <div className="rounded-lg bg-rose-50 p-3 text-rose-700 border border-rose-200">{error}</div>}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Age (years)</label>
              <input
                type="number"
                value={age}
                onChange={(e) => setAge(e.target.value)}
                min={1}
                max={110}
                step="0.5"
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
                required
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Sex</label>
              <select
                value={sex}
                onChange={(e) => setSex(e.target.value as "MALE" | "FEMALE")}
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              >
                <option value="FEMALE">FEMALE</option>
                <option value="MALE">MALE</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Weight</label>
              <div className="flex gap-1">
                <input
                  type="number"
                  value={weight}
                  onChange={(e) => setWeight(e.target.value)}
                  step="0.1"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                  required
                />
                <select
                  value={weightUnit}
                  onChange={(e) => setWeightUnit(e.target.value as "lb" | "kg")}
                  className="rounded-lg border border-slate-300 px-2 py-2"
                >
                  <option value="lb">lb</option>
                  <option value="kg">kg</option>
                </select>
              </div>
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Height</label>
              <div className="flex gap-1">
                <input
                  type="number"
                  value={height}
                  onChange={(e) => setHeight(e.target.value)}
                  step="0.1"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                  required
                />
                <select
                  value={heightUnit}
                  onChange={(e) => setHeightUnit(e.target.value as "in" | "cm")}
                  className="rounded-lg border border-slate-300 px-2 py-2"
                >
                  <option value="in">in</option>
                  <option value="cm">cm</option>
                </select>
              </div>
            </div>
          </div>

          <div>
            <label className="block font-medium text-slate-700 mb-1">Primary Condition</label>
            <select
              value={primaryCondition}
              onChange={(e) => setPrimaryCondition(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2"
            >
              <option value="type_2_diabetes">Type 2 Diabetes Mellitus</option>
              <option value="heart_failure">Heart Failure</option>
              <option value="nsclc">Non-Small Cell Lung Cancer (NSCLC)</option>
              <option value="breast_cancer">Breast Cancer</option>
              <option value="copd">COPD</option>
              <option value="asthma">Asthma</option>
              <option value="rheumatoid_arthritis">Rheumatoid Arthritis</option>
              <option value="chronic_kidney_disease">Chronic Kidney Disease</option>
            </select>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">HbA1c (%)</label>
              <input
                type="number"
                value={hba1c}
                onChange={(e) => setHba1c(e.target.value)}
                step="0.1"
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>
            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="font-medium text-slate-700">eGFR (mL/min)</label>
                <label className="flex items-center gap-1 text-xs text-slate-500">
                  <input
                    type="checkbox"
                    checked={includeEgfr}
                    onChange={(e) => setIncludeEgfr(e.target.checked)}
                  />
                  Available
                </label>
              </div>
              <input
                type="number"
                value={egfr}
                disabled={!includeEgfr}
                onChange={(e) => setEgfr(e.target.value)}
                step="1"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 disabled:bg-slate-100"
              />
            </div>
          </div>

          <label className="flex items-start gap-2 rounded-lg bg-slate-50 p-3 border border-slate-200 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={documentNegatives}
              onChange={(e) => setDocumentNegatives(e.target.checked)}
              className="mt-0.5"
            />
            <span>
              Document explicit negative baseline exclusions (unchecking simulates missing chart history and triggers{" "}
              <strong>INSUFFICIENT_EVIDENCE</strong> abstention).
            </span>
          </label>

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
              {submitting ? "Normalizing & Saving..." : "Create Synthetic Patient"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
