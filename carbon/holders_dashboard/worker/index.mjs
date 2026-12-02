// carbon-holders Worker (`holders.carbonphysics.ai`).
//
// Serves the standalone Holdernomics static site built by
// `python -m carbon.holders_dashboard.build --out <dir>` with strict CSP and
// optional server-side caching of `/data/loyalty.json` from `LOYALTY_JSON_URL`.

const SECURITY_HEADERS = {
  "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "X-Frame-Options": "DENY",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
};

function withHeaders(response, extra = {}) {
  const out = new Response(response.body, response);
  for (const [k, v] of Object.entries({ ...SECURITY_HEADERS, ...extra })) {
    out.headers.set(k, v);
  }
  return out;
}

export default {
  async fetch(request, env) {
    if (request.method !== "GET" && request.method !== "HEAD") {
      return withHeaders(new Response("Method Not Allowed\n", { status: 405 }));
    }
    const url = new URL(request.url);
    if (url.pathname === "/data/loyalty.json" && env.LOYALTY_JSON_URL && String(env.LOYALTY_JSON_URL).startsWith("https://")) {
      const ttl = Math.max(0, Math.min(300, Number(env.CACHE_SECONDS ?? 60) || 0));
      try {
        const upstream = await fetch(env.LOYALTY_JSON_URL, {
          cf: { cacheTtl: ttl, cacheEverything: true },
          signal: AbortSignal.timeout(10000),
        });
        if (upstream.ok) {
          const doc = await upstream.json();
          if (doc && doc.schema === "carbon.loyalty.dashboard.v2") {
            return withHeaders(
              new Response(JSON.stringify(doc) + "\n", {
                status: 200,
                headers: { "Content-Type": "application/json; charset=utf-8" },
              }),
              { "Cache-Control": ttl ? `public, max-age=${ttl}` : "no-store" }
            );
          }
        }
      } catch (_) {
        // Fall back cleanly to bundled static /data/loyalty.json (or 404 -> preview mode)
      }
    }

    const res = await env.ASSETS.fetch(request);
    return withHeaders(res);
  },
};
