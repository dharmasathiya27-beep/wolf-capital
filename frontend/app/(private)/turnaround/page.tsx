"use client";
import { PageHeading } from "@/components/ui";
import { ScreeningWorkspace } from "@/components/screening-workspace";

export default function TurnaroundPage() {
  return (
    <>
      <PageHeading eyebrow="EVIDENCE OF RECOVERY" title="Turnaround hunter" description="Companies whose margins, cash flow and debt show measurable recovery. Required: an improving operating margin; one recovery story is never treated as a template." />
      <ScreeningWorkspace strategy="turnaround" />
    </>
  );
}
