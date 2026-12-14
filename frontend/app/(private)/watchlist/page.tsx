"use client";

import Link from "next/link";
import { ArrowUpRight, Plus, Star, Trash2 } from "lucide-react";
import { useState } from "react";
import {
  EmptyState,
  ErrorState,
  Loading,
  PageHeading,
  Panel,
  SectionTitle,
  Tag,
} from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import type { Asset } from "@/types/api";

export default function WatchlistPage() {
  const { data, error, loading, reload } = useApi<Asset[]>("watchlist");
  const [removing, setRemoving] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  async function remove(asset: Asset) {
    setRemoving(asset.id);
    setActionError(null);
    try {
      await api(`watchlist/${encodeURIComponent(asset.id)}`, {
        method: "DELETE",
      });
      reload();
    } catch (error) {
      setActionError(
        error instanceof Error
          ? error.message
          : "Could not remove this investment.",
      );
    } finally {
      setRemoving(null);
    }
  }
  return (
    <>
      <PageHeading
        eyebrow="IDEAS WORTH FOLLOWING"
        title="Your watchlist"
        description="Keep promising questions close. Return to them with fresh perspective."
        action={
          <Link href="/markets" className="button primary">
            <Plus size={17} />
            Add an investment
          </Link>
        }
      />
      <Panel>
        <SectionTitle
          title="Investments on your radar"
          subtitle={
            data
              ? `${data.length} SAVED INVESTMENTS`
              : "YOUR PERSONAL SHORTLIST"
          }
        >
          <Star size={19} />
        </SectionTitle>
        {loading && <Loading />}
        {error && <ErrorState message={error} retry={reload} />}{" "}
        {actionError && <ErrorState message={actionError} />}{" "}
        {data?.length === 0 && (
          <EmptyState
            title="Your next idea starts here"
            detail="Explore supported investments and save the ones you want to research further."
            href="/markets"
            action="Explore investments"
          />
        )}
        {!!data?.length && (
          <div className="table-scroll">
            <table className="watchlist-table">
              <thead>
                <tr>
                  <th>Investment</th>
                  <th>Type</th>
                  <th>Exchange</th>
                  <th>Quote currency</th>
                  <th>
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.map((asset) => (
                  <tr key={asset.id}>
                    <td>
                      <div className="table-investment">
                        <span className={`ticker-avatar ${asset.asset_type}`}>
                          {asset.ticker.slice(0, 2)}
                        </span>
                        <span>
                          <strong>{asset.ticker}</strong>
                          <span>{asset.name}</span>
                        </span>
                      </div>
                    </td>
                    <td>
                      <Tag>{asset.asset_type.toUpperCase()}</Tag>
                    </td>
                    <td>{asset.exchange ?? "Unavailable"}</td>
                    <td>{asset.currency}</td>
                    <td>
                      <button
                        className="icon-button danger"
                        aria-label={`Remove ${asset.name} from watchlist`}
                        onClick={() => remove(asset)}
                        disabled={removing !== null}
                      >
                        <Trash2 size={17} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="panel-bottom">
          <span>
            A watchlist records research interests. It does not represent
            portfolio holdings.
          </span>
          <Link href="/markets" className="text-button">
            Research prices <ArrowUpRight size={14} />
          </Link>
        </div>
      </Panel>
    </>
  );
}
