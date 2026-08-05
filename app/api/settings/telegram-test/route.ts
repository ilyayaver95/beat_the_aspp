import { NextResponse } from "next/server";

import { PyApiError, pyFetch } from "@/lib/pyapi";

/** Send a Telegram test message. Ports the Test button at app.py:316. */
export async function POST(request: Request) {
  const body = await request.json().catch(() => ({}));
  try {
    const data = await pyFetch("/api/py/telegram-test", {
      method: "POST",
      body: JSON.stringify({
        bot_token: String(body.bot_token ?? ""),
        chat_id: String(body.chat_id ?? ""),
      }),
    });
    return NextResponse.json(data);
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}
