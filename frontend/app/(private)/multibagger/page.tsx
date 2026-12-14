"use client";
import { useState } from "react";
import { PageHeading } from "@/components/ui";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ScreeningWorkspace } from "@/components/screening-workspace";
const strategies = [["turnaround", "Turnarounds"], ["emerging_growth", "Emerging growth"], ["small_cap", "Undervalued small caps"], ["moonshot", "Moonshots"]];
export default function MultibaggerPage() { const [strategy, setStrategy] = useState("turnaround"); return <><PageHeading eyebrow="EXCEPTIONAL POSSIBILITIES. EXPLICIT RISKS." title="Multibagger hunter" description="Separate four research strategies and examine the evidence behind each opportunity."/><Tabs value={strategy} onValueChange={setStrategy}><TabsList aria-label="Screening strategy">{strategies.map(([id, label]) => <TabsTrigger key={id} value={id}>{label}</TabsTrigger>)}</TabsList></Tabs>{strategy === "moonshot" && <div className="notice warning"><p>Highly speculative research. Bankruptcy, dilution, illiquidity and total capital loss remain possible. Theoretical upside is not a forecast.</p></div>}<ScreeningWorkspace key={strategy} strategy={strategy}/></>; }
