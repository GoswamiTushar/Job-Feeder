module.exports = async function handler(req, res) {
  if (req.method !== "GET") {
    res.setHeader("Allow", "GET");
    return res.status(405).json({ detail: "Method not allowed" });
  }

  const backendBaseUrl = process.env.BACKEND_API_URL;
  if (!backendBaseUrl) {
    return res.status(503).json({
      detail: "BACKEND_API_URL is not configured in Vercel environment variables",
    });
  }

  let upstreamUrl;
  try {
    const normalizedBase = backendBaseUrl.endsWith("/")
      ? backendBaseUrl
      : `${backendBaseUrl}/`;
    upstreamUrl = new URL("jobs", normalizedBase);
  } catch {
    return res.status(500).json({ detail: "Invalid BACKEND_API_URL configuration" });
  }

  const query = req.query || {};
  for (const key of ["city", "q", "fresher_only"]) {
    const value = query[key];
    if (typeof value === "string" && value.trim() !== "") {
      upstreamUrl.searchParams.set(key, value);
    }
  }

  const headers = { Accept: "application/json" };
  if (process.env.BACKEND_API_KEY) {
    headers["X-API-Key"] = process.env.BACKEND_API_KEY;
  }

  try {
    const upstream = await fetch(upstreamUrl.toString(), {
      method: "GET",
      headers,
      signal: AbortSignal.timeout(8000),
    });

    const bodyText = await upstream.text();
    const xCache = upstream.headers.get("x-cache");
    if (xCache) {
      res.setHeader("X-Cache", xCache);
    }
    res.setHeader("Cache-Control", "no-store");
    res.setHeader("Content-Type", upstream.headers.get("content-type") || "application/json");
    return res.status(upstream.status).send(bodyText);
  } catch (err) {
    const isTimeout = err && err.name === "TimeoutError";
    return res.status(isTimeout ? 504 : 502).json({
      detail: isTimeout
        ? "Upstream backend timed out"
        : "Unable to reach Oracle backend service",
    });
  }
};
