"use server";

/**
 * app/portfolio/actions.ts
 * ========================
 * Write paths for the Portfolio page. Ports the st.form blocks at
 * pages/1_Portfolio.py:613 (trade) and :678 (transfer).
 *
 * Every action forwards to the Python API rather than writing SQL here,
 * so portfolio_baseline_db's validators stay the only place the rules
 * live. Their messages come back as HTTP 400 and are returned verbatim
 * for display — a bad quantity says "Quantity must be a positive
 * number." in the browser exactly as it does in Streamlit.
 */
import { revalidatePath } from "next/cache";

import { PyApiError, pyFetch } from "@/lib/pyapi";

export type ActionState = { error?: string; ok?: string };

function str(fd: FormData, key: string): string {
  const v = fd.get(key);
  return typeof v === "string" ? v.trim() : "";
}

function num(fd: FormData, key: string): number {
  return Number(str(fd, key));
}

export async function addTrade(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  try {
    await pyFetch("/api/py/trades", {
      method: "POST",
      body: JSON.stringify({
        ticker: str(formData, "ticker"),
        action: str(formData, "action"),
        trade_date: str(formData, "trade_date"),
        quantity: num(formData, "quantity"),
        price_per_share: num(formData, "price_per_share"),
        notes: str(formData, "notes"),
      }),
    });
  } catch (err) {
    if (err instanceof PyApiError) return { error: err.message };
    throw err;
  }
  revalidatePath("/portfolio");
  return { ok: `${str(formData, "action")} ${str(formData, "ticker")} recorded.` };
}

export async function addTransfer(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  try {
    await pyFetch("/api/py/transfers", {
      method: "POST",
      body: JSON.stringify({
        direction: str(formData, "direction"),
        transfer_date: str(formData, "transfer_date"),
        amount: num(formData, "amount"),
        notes: str(formData, "notes"),
      }),
    });
  } catch (err) {
    if (err instanceof PyApiError) return { error: err.message };
    throw err;
  }
  revalidatePath("/portfolio");
  return { ok: `Transfer ${str(formData, "direction")} recorded.` };
}

export async function deleteTrade(tradeId: number): Promise<ActionState> {
  try {
    await pyFetch(`/api/py/trades?trade_id=${tradeId}`, { method: "DELETE" });
  } catch (err) {
    if (err instanceof PyApiError) return { error: err.message };
    throw err;
  }
  revalidatePath("/portfolio");
  return { ok: "Trade deleted." };
}

export async function deleteTransfer(transferId: number): Promise<ActionState> {
  try {
    await pyFetch(`/api/py/transfers?transfer_id=${transferId}`, {
      method: "DELETE",
    });
  } catch (err) {
    if (err instanceof PyApiError) return { error: err.message };
    throw err;
  }
  revalidatePath("/portfolio");
  return { ok: "Transfer deleted." };
}
