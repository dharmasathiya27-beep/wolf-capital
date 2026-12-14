import Link from "next/link";
import { PageHeading } from "@/components/ui";
import { ScreeningWorkspace } from "@/components/screening-workspace";
import { Button } from "@/components/ui/button";
export default function CryptoPage() { return <><PageHeading eyebrow="HIGH VOLATILITY, CLEAR EVIDENCE" title="Crypto intelligence" description="Research supported digital assets with liquidity, volatility and concentration in view." action={<Button asChild><Link href="/markets">Explore crypto prices</Link></Button>}/><div className="notice warning"><p>Cryptocurrency can experience substantial or total losses. Research scores do not provide protection against volatility or provider outages.</p></div><ScreeningWorkspace strategy="crypto"/></>; }
