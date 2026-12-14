"use client";

import {
  ArrowUpRight,
  CircleHelp,
  Compass,
  Crosshair,
  LayoutDashboard,
  Menu,
  Settings2,
  ShieldCheck,
  Star,
  X,
  BrainCircuit, ChartNoAxesCombined, CircleDollarSign, Coins, FlaskConical, BookOpen, Wallet, CalendarDays, LogOut,
  Radar, ShieldAlert, Activity, RotateCcw, FlaskRound,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import type { ReactNode } from "react";
import { api } from "@/lib/api";

const navigation = [
  { href: "/", label: "Command centre", icon: LayoutDashboard },
  { href: "/portfolio", label: "My portfolio", icon: Wallet },
  { href: "/planner", label: "Monthly investment plan", icon: CalendarDays },
  { href: "/markets", label: "Market explorer", icon: Compass },
  { href: "/radar", label: "Opportunity radar", icon: Radar },
  { href: "/multibagger", label: "Multibagger hunter", icon: FlaskConical },
  { href: "/turnaround", label: "Turnaround hunter", icon: RotateCcw },
  { href: "/growth", label: "Growth engine", icon: ChartNoAxesCombined },
  { href: "/wealth", label: "Wealth builder", icon: CircleDollarSign },
  { href: "/crypto", label: "Crypto intelligence", icon: Coins },
  { href: "/research", label: "AI research", icon: BrainCircuit },
  { href: "/risk", label: "Risk intelligence", icon: ShieldAlert },
  { href: "/goals", label: "Goal simulator", icon: Crosshair },
  { href: "/journal", label: "Decision journal", icon: BookOpen },
  { href: "/backtests", label: "Strategy backtesting", icon: FlaskRound },
  { href: "/watchlist", label: "Watchlist", icon: Star },
  { href: "/pipeline", label: "Data pipeline", icon: Activity },
  { href: "/settings", label: "Settings", icon: Settings2 },
];

function WolfMark() {
  return (
    <svg viewBox="0 0 44 44" fill="none" aria-hidden="true">
      <path
        d="M7 6l15 8L37 6l-4 22-11 11L11 28 7 6Z"
        stroke="currentColor"
        strokeWidth="1.8"
      />
      <path
        d="m7 6 11 18-7 4m26-22L26 24l7 4M18 24l4 15 4-15M15 20l7 4 7-4"
        stroke="currentColor"
        strokeWidth="1.8"
      />
    </svg>
  );
}

export function Shell({ children, docsUrl = "http://localhost:8000/docs" }: { children: ReactNode; docsUrl?: string }) {
  const path = usePathname();
  const [open, setOpen] = useState(false);
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <aside className={`sidebar ${open ? "is-open" : ""}`}>
        <Link className="brand" href="/" onClick={() => setOpen(false)}>
          <div className="brand-mark">
            <WolfMark />
          </div>
          <div>
            WOLF<span>CAPITAL</span>
          </div>
        </Link>
        <div className="workspace-label">
          PERSONAL WORKSPACE <span>01</span>
        </div>
        <nav aria-label="Main navigation">
          {navigation.map(({ href, label, icon: Icon }) => (
            <Link
              key={href}
              href={href}
              onClick={() => setOpen(false)}
              className={`nav-link ${path === href ? "active" : ""}`}
              aria-current={path === href ? "page" : undefined}
            >
              <Icon size={18} strokeWidth={1.7} />
              {label}
              {path === href && <span className="active-dot" />}
            </Link>
          ))}
        </nav>
        <div className="sidebar-note">
          <ShieldCheck size={21} />
          <strong>Your research. Your decisions.</strong>
          <p>
            A private workspace for a more considered approach to investing.
          </p>
          <span className="tiny-label">RESEARCH & PLANNING</span>
        </div>
        <a
          className="help-link"
          href={docsUrl}
          target="_blank"
          rel="noreferrer"
        >
          <CircleHelp size={17} /> API documentation <ArrowUpRight size={14} />
        </a>
        <div className="profile">
          <span className="avatar">WC</span>
          <div>
            <strong>Personal investor</strong>
            <span>Owner session</span>
          </div>
          <button className="icon-button" aria-label="Sign out" onClick={async () => { await api("auth/logout", { method: "POST", body: "{}" }); window.location.assign("/login"); }}><LogOut size={16}/></button>
        </div>
      </aside>
      {open && (
        <button
          className="mobile-overlay"
          aria-label="Close navigation"
          onClick={() => setOpen(false)}
        />
      )}
      <div className="main-shell">
        <header className="topbar">
          <div className="topbar-left">
            <button
              className="icon-button mobile-menu"
              aria-label={open ? "Close navigation" : "Open navigation"}
              aria-expanded={open}
              onClick={() => setOpen(!open)}
            >
              {open ? <X size={20} /> : <Menu size={20} />}
            </button>
            <span className="breadcrumb">
              Workspace <span>/</span>{" "}
              <strong>
                {navigation.find((item) => item.href === path)?.label ??
                  "Wolf Capital"}
              </strong>
            </span>
          </div>
          <span className="workspace-status">
            <span /> PRIVATE WORKSPACE
          </span>
        </header>
        <main id="main-content">{children}</main>
        <footer className="footer">
          <span>
            WOLF CAPITAL <span className="footer-dot">·</span> Invest with
            perspective.
          </span>
          <span>Research and planning tools. Returns are uncertain.</span>
        </footer>
      </div>
    </div>
  );
}
