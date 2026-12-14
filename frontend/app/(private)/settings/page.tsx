"use client";

import { Check, ShieldCheck, Wallet } from "lucide-react";
import { useState } from "react";
import type { FormEvent } from "react";
import {
  ErrorState,
  Loading,
  PageHeading,
  Panel,
  SectionTitle,
  Tag,
} from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { money } from "@/lib/format";
import type { Settings } from "@/types/api";

const labels: Record<string, string> = {
  wealth_builder: "Wealth builder",
  growth: "Growth",
  multibagger: "Multibagger",
  crypto: "Cryptocurrency",
  cash: "Cash reserve",
};

export default function SettingsPage() {
  const { data, error, loading, reload } = useApi<Settings>("settings");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setSaved(false);
    setSaveError(null);
    const fields = new FormData(event.currentTarget);
    try {
      await api("settings", {
        method: "PATCH",
        body: JSON.stringify({ monthly_budget_gbp: fields.get("budget") }),
      });
      setSaved(true);
      reload();
    } catch (error) {
      setSaveError(
        error instanceof Error ? error.message : "Could not update the budget.",
      );
    } finally {
      setSaving(false);
    }
  }
  return (
    <>
      <PageHeading
        eyebrow="MAKE IT YOURS"
        title="Workspace settings"
        description="Set a contribution rhythm that fits your life and your long-term goals."
      />
      {loading && <Loading />}
      {error && <ErrorState message={error} retry={reload} />}{" "}
      {data && (
        <div className="settings-layout">
          <Panel>
            <SectionTitle
              title="Your investment budget"
              subtitle="CONTRIBUTION SETTINGS"
            >
              <Wallet size={20} />
            </SectionTitle>
            <form onSubmit={submit} className="budget-form">
              <label htmlFor="monthly-budget">Monthly contribution (GBP)</label>
              <div className="currency-input">
                <span>£</span>
                <input
                  id="monthly-budget"
                  name="budget"
                  type="number"
                  min="0"
                  max="1000000"
                  step="0.01"
                  required
                  defaultValue={data.monthly_budget_gbp}
                />
                <span>/ month</span>
              </div>
              <p>
                Your budget informs your goal scenarios and the monthly
                allocation blueprint. Update it as your circumstances change.
              </p>
              {saveError && <ErrorState message={saveError} />}
              <div className="form-actions">
                <span className="saved-message" role="status">
                  {saved && (
                    <>
                      <Check size={15} />
                      Budget saved
                    </>
                  )}
                </span>
                <button
                  className="button primary"
                  type="submit"
                  disabled={saving}
                >
                  {saving ? "Saving…" : "Save budget"}
                  <Check size={16} />
                </button>
              </div>
            </form>
            <div className="settings-divider" />
            <SectionTitle
              title="Target allocation"
              subtitle="INITIAL PLANNING BLUEPRINT"
            >
              <Tag>100% TOTAL</Tag>
            </SectionTitle>
            <div className="settings-allocations">
              {Object.entries(data.allocation).map(([key, value]) => (
                <div key={key}>
                  <span>{labels[key] ?? key}</span>
                  <div className="mini-progress">
                    <span style={{ width: `${value}%` }} />
                  </div>
                  <strong>{value}%</strong>
                  <span>
                    {money((Number(data.monthly_budget_gbp) * value) / 100)}
                  </span>
                </div>
              ))}
            </div>
            <p className="fine-print">
              The foundation uses the initial allocation above. Editing category
              weights and risk preferences is planned for the investment
              planning phase.
            </p>
          </Panel>
          <Panel className="privacy-card">
            <span className="square-icon">
              <ShieldCheck size={24} />
            </span>
            <h2>A private foundation</h2>
            <p>
              Your settings and watchlist are stored by the backend.
              Market-provider and AI credentials stay in the server environment.
            </p>
            <dl>
              <div>
                <dt>Reporting currency</dt>
                <dd>GBP</dd>
              </div>
              <div>
                <dt>Application mode</dt>
                <dd>Local development</dd>
              </div>
              <div>
                <dt>Trade execution</dt>
                <dd>Not supported</dd>
              </div>
            </dl>
            <p className="fine-print">
              Authentication and deployment controls are configured through
              environment variables. The frontend contains no API keys.
            </p>
          </Panel>
        </div>
      )}
    </>
  );
}
