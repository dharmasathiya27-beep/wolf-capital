import { ArrowUpRight, Flag } from "lucide-react";
import Link from "next/link";
import { dateLabel, money } from "@/lib/format";
import type { Goal } from "@/types/api";

export function GoalCard({ goal }: { goal: Goal }) {
  return (
    <article className="goal-card">
      <div className="goal-card-top">
        <span className="square-icon">
          <Flag size={18} />
        </span>
        <span className="tiny-label">{dateLabel(goal.target_date)}</span>
      </div>
      <h3>{goal.name}</h3>
      <div className="goal-amount">
        {money(goal.target_gbp, "GBP", true)} <span>target</span>
      </div>
      <div
        className="progress-track"
        role="progressbar"
        aria-label={`${goal.name} scenario progress`}
        aria-valuenow={Math.min(100, Math.max(0, goal.progress_pct))}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <span
          style={{ width: `${Math.min(100, Math.max(0, goal.progress_pct))}%` }}
        />
      </div>
      <div className="goal-progress-label">
        <span>
          {money(goal.current_value_gbp, "GBP", true)} planning balance
        </span>
        <strong>{goal.progress_pct.toFixed(1)}%</strong>
      </div>
      <div className="goal-card-bottom">
        <div>
          <span>Required each month</span>
          <strong>
            {goal.required_monthly_gbp === null
              ? "No monthly payment dates"
              : money(goal.required_monthly_gbp)}
          </strong>
        </div>
        <Link
          className="circle-link"
          href="/goals"
          aria-label={`Edit ${goal.name}`}
        >
          <ArrowUpRight size={18} />
        </Link>
      </div>
    </article>
  );
}
