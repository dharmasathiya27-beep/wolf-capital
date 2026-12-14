import { AlertCircle, ArrowUpRight, LoaderCircle } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

export function PageHeading({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow: string;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="page-heading">
      <div>
        <div className="eyebrow">
          <span />
          {eyebrow}
        </div>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      {action}
    </div>
  );
}

export function Panel({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <section className={`panel ${className}`}>{children}</section>;
}

export function SectionTitle({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children?: ReactNode;
}) {
  return (
    <div className="section-title">
      <div>
        <h2>{title}</h2>
        {subtitle && <p>{subtitle}</p>}
      </div>
      {children}
    </div>
  );
}

export function Loading({
  text = "Connecting to your data…",
}: {
  text?: string;
}) {
  return (
    <div className="state-card" role="status">
      <LoaderCircle className="spinner" size={24} />
      <p>{text}</p>
    </div>
  );
}

export function ErrorState({
  message,
  retry,
}: {
  message: string;
  retry?: () => void;
}) {
  return (
    <div className="notice error" role="alert">
      <AlertCircle size={19} />
      <div>
        <strong>We couldn’t load this data</strong>
        <p>{message}</p>
        {retry && (
          <button className="text-button" onClick={retry}>
            Try again <ArrowUpRight size={14} />
          </button>
        )}
      </div>
    </div>
  );
}

export function FixtureNotice() {
  return (
    <div className="notice warning" role="status">
      <AlertCircle size={18} />
      <div>
        <strong>Development fixtures are active</strong>
        <p>
          Illustrative market data for testing. These prices are not live market
          observations.
        </p>
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  detail,
  href,
  action,
}: {
  title: string;
  detail: string;
  href?: string;
  action?: string;
}) {
  return (
    <div className="state-card">
      <div className="empty-mark">◇</div>
      <h3>{title}</h3>
      <p>{detail}</p>
      {href && (
        <Link className="button primary" href={href}>
          {action}
          <ArrowUpRight size={16} />
        </Link>
      )}
    </div>
  );
}

export function Tag({
  children,
  color = "neutral",
}: {
  children: ReactNode;
  color?: "neutral" | "green" | "amber" | "red";
}) {
  return <span className={`tag ${color}`}>{children}</span>;
}
