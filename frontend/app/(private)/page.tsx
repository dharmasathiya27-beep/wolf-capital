"use client";

import Link from "next/link";
import {
  ArrowRight,
  ArrowUpRight,
  Banknote,
  Compass,
  Crosshair,
  LockKeyhole,
  Plus,
  Star,
  TrendingUp,
} from "lucide-react";
import { CommandCentre } from "@/components/command-centre";
import { GoalCard } from "@/components/goal-card";
import {
  ErrorState,
  FixtureNotice,
  Loading,
  PageHeading,
  Panel,
  SectionTitle,
  Tag,
} from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { money } from "@/lib/format";
import type { Dashboard, Settings } from "@/types/api";

const allocationLabels: Record<string, { name: string; color: string }> = {
  wealth_builder: { name: "Wealth builder", color: "#72d7b2" },
  growth: { name: "Growth", color: "#709ef0" },
  multibagger: { name: "Multibagger", color: "#ae94e0" },
  crypto: { name: "Cryptocurrency", color: "#e1b96d" },
  cash: { name: "Cash reserve", color: "#71807a" },
};

export default function DashboardPage() {
  const { data, error, loading, reload } = useApi<Dashboard>("dashboard");
  const settings = useApi<Settings>("settings");
  return (
    <>
      <PageHeading
        eyebrow="INVESTMENT COMMAND CENTRE"
        title="Build your financial future."
        description="What you own, what to invest in next, what changed and whether you are on track."
        action={
          <Link className="button primary" href="/planner">
            <Plus size={17} />
            Monthly plan
          </Link>
        }
      />
      <CommandCentre />
      {loading && <Loading />}
      {error && <ErrorState message={error} retry={reload} />}
      {data && (
        <>
          {data.market_mode === "fixture" && <FixtureNotice />}
          <div className="stats-grid">
            <Panel className="stat-card">
              <div className="stat-title">
                Monthly investment <Banknote size={18} />
              </div>
              <div className="stat-value">
                {money(data.monthly_budget_gbp, "GBP", true)}
                <span>/ month</span>
              </div>
              <div className="stat-foot">
                <span className="subtle-dot" />
                Your contribution budget
                <Link href="/settings" aria-label="Edit monthly budget">
                  <ArrowUpRight size={16} />
                </Link>
              </div>
            </Panel>
            <Panel className="stat-card">
              <div className="stat-title">
                Your watchlist <Star size={18} />
              </div>
              <div className="stat-value">
                {data.watchlist_count.toString().padStart(2, "0")}
                <span>investments</span>
              </div>
              <div className="stat-foot">
                Ideas worth following
                <Link href="/watchlist" aria-label="View watchlist">
                  <ArrowUpRight size={16} />
                </Link>
              </div>
            </Panel>
            <Panel className="stat-card">
              <div className="stat-title">
                Financial goals <Crosshair size={18} />
              </div>
              <div className="stat-value">
                {data.goals.length.toString().padStart(2, "0")}
                <span>active targets</span>
              </div>
              <div className="stat-foot">
                Your next milestones
                <Link href="/goals" aria-label="View financial goals">
                  <ArrowUpRight size={16} />
                </Link>
              </div>
            </Panel>
          </div>
          <div className="dashboard-main-grid">
            <Panel className="research-panel">
              <SectionTitle
                title="Opportunity starts with research"
                subtitle="MARKET EXPLORER"
              >
                <Tag color={data.market_mode === "live" ? "green" : "amber"}>
                  {data.market_mode === "live"
                    ? "Live data mode"
                    : "Fixture mode"}
                </Tag>
              </SectionTitle>
              <div className="research-body">
                <div className="orbital-art" aria-hidden="true">
                  <div className="orbit orbit-one" />
                  <div className="orbit orbit-two" />
                  <div className="orbit orbit-three" />
                  <div className="orbit-core">
                    <TrendingUp size={36} strokeWidth={1.3} />
                  </div>
                  <span className="orbit-dot one" />
                  <span className="orbit-dot two" />
                  <span className="orbit-dot three" />
                </div>
                <div className="research-copy">
                  <h3>
                    A world of possibilities.
                    <br />
                    <span>One focused workspace.</span>
                  </h3>
                  <p>
                    Explore supported global equities, funds and crypto. Inspect
                    available prices and the evidence behind every observation.
                  </p>
                  <Link className="button primary" href="/markets">
                    Open market explorer <ArrowUpRight size={16} />
                  </Link>
                </div>
              </div>
              <div className="research-bottom">
                <span>
                  <span className="subtle-dot" />
                  Source attribution & timestamps
                </span>
                <span>Historical prices · Basic metrics</span>
              </div>
            </Panel>
            <Panel className="allocation-panel">
              <SectionTitle
                title="Your monthly blueprint"
                subtitle="TARGET ALLOCATION"
              >
                <Link
                  href="/settings"
                  className="text-button"
                  aria-label="View allocation settings"
                >
                  <ArrowUpRight size={17} />
                </Link>
              </SectionTitle>
              {settings.loading ? (
                <Loading text="Loading allocation…" />
              ) : settings.error ? (
                <ErrorState message={settings.error} retry={settings.reload} />
              ) : (
                settings.data && (
                  <>
                    <div className="allocation-total">
                      <span>Planned contribution</span>
                      <strong>
                        {money(data.monthly_budget_gbp, "GBP", true)}
                      </strong>
                    </div>
                    <div
                      className="allocation-bar"
                      aria-label="Target budget allocation"
                    >
                      {Object.entries(settings.data.allocation).map(
                        ([key, value]) => (
                          <span
                            key={key}
                            style={{
                              width: `${value}%`,
                              background: allocationLabels[key]?.color,
                            }}
                          />
                        ),
                      )}
                    </div>
                    <div className="allocation-legend">
                      {Object.entries(settings.data.allocation).map(
                        ([key, value]) => (
                          <div key={key}>
                            <span
                              style={{
                                background: allocationLabels[key]?.color,
                              }}
                            />
                            <span>{allocationLabels[key]?.name ?? key}</span>
                            <strong>{value}%</strong>
                            <span>
                              {money(
                                (Number(data.monthly_budget_gbp) * value) / 100,
                                "GBP",
                                true,
                              )}
                            </span>
                          </div>
                        ),
                      )}
                    </div>
                    <p className="fine-print">
                      Planning split only. This is not a purchase
                      recommendation.
                    </p>
                  </>
                )
              )}
            </Panel>
          </div>
          <div className="section-title goals-heading">
            <div>
              <div className="eyebrow plain">MAKE THE LONG TERM TANGIBLE</div>
              <h2>Your next milestones</h2>
            </div>
            <Link className="text-button" href="/goals">
              Manage goals <ArrowRight size={16} />
            </Link>
          </div>
          <div className="goal-grid">
            {data.goals.map((goal) => (
              <GoalCard key={goal.id} goal={goal} />
            ))}
            {!data.goals.length && (
              <Panel>
                <p>
                  No goals yet.{" "}
                  <Link href="/goals">Create your first goal.</Link>
                </p>
              </Panel>
            )}
            <div className="goal-context">
              <Crosshair size={25} />
              <h3>
                Make room for
                <br />
                your future self.
              </h3>
              <p>
                Explore the contribution needed to reach your targets under
                explicit return assumptions.
              </p>
              <Link className="text-button" href="/goals">
                Explore your scenarios <ArrowUpRight size={15} />
              </Link>
            </div>
          </div>
          <div className="foundation-note">
            <LockKeyhole size={18} />
            <div>
              <strong>A foundation for better decisions</strong>
              <p>
                {data.portfolio_tracking_available ? "Portfolio holdings and returns come from your recorded transaction ledger. " : "Create a portfolio to begin recording transactions. "}
                Goal opening balances remain hypothetical planning inputs, and projections are scenarios rather than forecasts. AI research uses validated evidence and requires a configured provider.
              </p>
            </div>
            <Compass size={25} />
          </div>
        </>
      )}
    </>
  );
}
