import { NextResponse } from "next/server";

import { PyApiError, pyFetch } from "@/lib/pyapi";

/** Read and write the signed-in user's keys and alert settings. */
export async function GET() {
  try {
    return NextResponse.json(await pyFetch("/api/py/settings"));
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}

export async function PUT(request: Request) {
  const body = await request.json().catch(() => ({}));
  try {
    const data = await pyFetch("/api/py/settings", {
      method: "PUT",
      // Forward only the fields the client actually sent. The Python
      // side treats an absent field as "leave alone" and an empty
      // string as "clear", so passing "" for everything would wipe any
      // field this whitelist forgot — which is how gemini_key was being
      // discarded while the save still returned 200.
      body: JSON.stringify(
        Object.fromEntries(
          (
            [
              "anthropic_key",
              "groq_key",
              "gemini_key",
              "telegram_bot_token",
              "telegram_chat_id",
              "local_base_url",
              "local_model",
            ] as const
          )
            .filter((k) => k in body)
            .map((k) => [k, String(body[k] ?? "")]),
        ),
      ),
    });
    return NextResponse.json(data);
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}
