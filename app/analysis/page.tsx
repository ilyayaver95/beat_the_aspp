import { redirect } from "next/navigation";

import { auth } from "@/auth";
import { AppShell } from "@/components/AppShell";
import type { Costs } from "@/components/CostPanel";
import type { AnalysisSummary, Quota } from "@/lib/analysis-types";

import type { GridRow } from "./FavoritesGrid";
import { PyApiError, pyFetch } from "@/lib/pyapi";

import { AnalysisClient, type Provider } from "./AnalysisClient";

export const dynamic = "force-dynamic";

/**
 * app/analysis/page.tsx
 * =====================
 * Ticker analysis. Ports the main panel of app.py.
 *
 * The stored list, quota and favourites are fetched server-side so the
 * page arrives populated; running an analysis is a client action,
 * because it takes up to a minute and needs live progress.
 */
export default async function AnalysisPage() {
  const session = await auth();
  if (!session?.user) redirect("/login");

  let stored: AnalysisSummary[] = [];
  let quota: Quota | null = null;
  let favorites: GridRow[] = [];
  let costs: Costs | null = null;
  let providers: Provider[] = [];

  try {
    // None of these is essential — the page must still render if the
    // list or the quota lookup fails, so the ticker box stays usable.
    [stored, quota, favorites, costs, providers] = await Promise.all([
      pyFetch<AnalysisSummary[]>("/api/py/analyses").catch(() => []),
      pyFetch<Quota>("/api/py/analysis-quota").catch(() => null),
      pyFetch<GridRow[]>("/api/py/favorites-grid").catch(() => []),
      pyFetch<Costs>("/api/py/costs").catch(() => null),
      pyFetch<{ providers: Provider[] }>("/api/py/models")
        .then((r) => r.providers)
        .catch(() => []),
    ]);
  } catch (err) {
    if (err instanceof PyApiError && err.status === 401) redirect("/login");
  }

  return (
    <AppShell title="Analysis" subtitle="Ticker research">
      <div className="mx-auto max-w-3xl">
        <AnalysisClient
          initialStored={stored}
          initialQuota={quota}
          initialFavorites={favorites}
          initialCosts={costs}
          costsAllScope={
            String(session.user.id) === (process.env.OWNER_USER_ID ?? "1")
          }
          providers={providers}
        />
      </div>
    </AppShell>
  );
}
