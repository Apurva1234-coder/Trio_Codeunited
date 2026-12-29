import { type NextRequest } from "next/server";

// Same-origin gateway keeps the API session cookie first-party on Vercel.
async function proxy(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const backend = process.env.BRIEFREADY_BACKEND_URL ?? process.env.NEXT_PUBLIC_API_URL ??
    (process.env.NODE_ENV === "development" ? "http://127.0.0.1:8000" : undefined);
  if (!backend) return Response.json({ detail: "The API gateway is not configured." }, { status: 503 });
  const { path } = await context.params;
  if (path[0] !== "api" || path[1] !== "v1" || path.some(part => !/^[a-zA-Z0-9_-]+$/.test(part)))
    return Response.json({ detail: "Invalid API path." }, { status: 400 });
  const headers = new Headers();
  for (const name of ["content-type", "authorization", "cookie", "origin", "idempotency-key",
    "x-briefready-ai-consent"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const url = new URL(backend.replace(/\/$/, "") + "/" + path.join("/"));
  url.search = request.nextUrl.search;
  try {
    const init: RequestInit & { duplex?: "half" } = {
      method: request.method, headers, cache: "no-store", redirect: "error",
      ...(request.method !== "GET" && request.method !== "HEAD" && request.body
        ? { body: request.body, duplex: "half" as const } : {}),
    };
    const upstream = await fetch(url, init);
    const output = new Headers({ "Cache-Control": "private, no-store" });
    for (const name of ["content-type", "content-disposition", "retry-after", "x-content-type-options"]) {
      const value = upstream.headers.get(name);
      if (value) output.set(name, value);
    }
    for (const cookie of upstream.headers.getSetCookie()) output.append("set-cookie", cookie);
    return new Response(upstream.body, { status: upstream.status, headers: output });
  } catch {
    return Response.json({ detail: "The BriefReady API is unreachable. Please retry shortly." }, { status: 502 });
  }
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as DELETE };
