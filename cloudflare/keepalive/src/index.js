// Cloudflare Worker cron that keeps the Render free backend awake.
// Render sleeps a free web service after ~15 minutes without traffic, so this
// Worker pings /health every 13 minutes (minutes 2, 15, 28, 41, 54 UTC).
const DEFAULT_BACKEND_URL = 'https://vidgrab-w3nx.onrender.com';

async function pingHealth(backendUrl) {
  const url = `${String(backendUrl || DEFAULT_BACKEND_URL).replace(/\/+$/, '')}/health`;
  let lastError = null;
  for (let attempt = 1; attempt <= 3; attempt += 1) {
    try {
      const response = await fetch(url, {
        headers: { 'User-Agent': 'VidGrabKeepAlive/1.0', Accept: 'application/json' },
        cf: { cacheTtl: 0, cacheEverything: false },
      });
      const body = await response.text();
      if (response.ok) {
        return { ok: true, status: response.status, attempt, url, body: body.slice(0, 300) };
      }
      lastError = `HTTP ${response.status}: ${body.slice(0, 160)}`;
    } catch (error) {
      lastError = String(error && error.message ? error.message : error);
    }
    // Render cold starts can take ~30-60s; retry a dying/sleeping instance.
    await new Promise((resolve) => setTimeout(resolve, 8000));
  }
  return { ok: false, url, error: lastError };
}

export default {
  async scheduled(_controller, env, ctx) {
    ctx.waitUntil(
      pingHealth(env.BACKEND_URL).then((result) => {
        console.log(JSON.stringify({ event: 'keepalive', ...result }));
      }),
    );
  },

  async fetch(_request, env) {
    const result = await pingHealth(env.BACKEND_URL);
    return Response.json(result, { status: result.ok ? 200 : 502 });
  },
};
