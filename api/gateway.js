// All /api paths, including nested auth routes, reach this function via vercel.json.
// Browser clients never receive the proxy secret.
function createHandler({config = process.env, fetcher = fetch} = {}) {
  return async function handler(req, res) {
    const reply = (status, error) => {
      res.statusCode = status;
      res.setHeader('Content-Type', 'application/json');
      res.setHeader('Cache-Control', 'no-store');
      res.end(JSON.stringify({error}));
    };
    let origin;
    try {
      origin = new URL(config.SST_API_ORIGIN);
      if (origin.protocol !== 'https:' || origin.username || origin.password || !['', '/'].includes(origin.pathname) || origin.search || origin.hash) throw new Error();
      if (typeof config.SST_PROXY_SECRET !== 'string' || config.SST_PROXY_SECRET.length < 32) throw new Error();
    } catch { return reply(503, 'API connection is not configured'); }
    let appOrigin;
    try {
      appOrigin = new URL(config.SST_PUBLIC_APP_ORIGIN);
      if (appOrigin.protocol !== 'https:' || appOrigin.username || appOrigin.password || appOrigin.pathname !== '/' || appOrigin.search || appOrigin.hash) throw new Error();
    } catch { return reply(503, 'Workspace origin is not configured'); }
    if (!['GET', 'POST'].includes(req.method)) return reply(405, 'Method not supported');
    if (typeof req.url !== 'string' || !req.url.startsWith('/api/')) return reply(400, 'Invalid API path');
    const url = new URL(req.url, 'https://workspace.invalid');
    if (!url.pathname.startsWith('/api/')) return reply(400, 'Invalid API path');
    const contentType = req.headers['content-type'];
    const browserCallback = req.method === 'POST' && url.pathname === '/api/auth/google/complete'
      && typeof contentType === 'string'
      && contentType.split(';')[0].trim().toLowerCase() === 'application/x-www-form-urlencoded';
    if (req.method === 'POST' && req.headers.origin !== appOrigin.origin) return reply(403, 'Same-origin application request required');
    if (req.method === 'POST' && !browserCallback && req.headers['x-sst-request'] !== '1')
      return reply(403, 'Same-origin application request required');
    const target = new URL(url.pathname + url.search, origin.origin);
    const headers = {'X-SST-Proxy-Secret': config.SST_PROXY_SECRET};
    for (const key of ['cookie', 'content-type', 'origin', 'x-sst-request']) {
      if (typeof req.headers[key] === 'string') headers[key] = req.headers[key];
    }
    if (browserCallback) {
      // Native top-level forms cannot set a custom request header.
      headers['x-sst-request'] = '1';
    }
    let body;
    if (req.method === 'POST') {
      if (req.body !== undefined) {
        if (Buffer.isBuffer(req.body)) body = req.body;
        else if (typeof req.body === 'string') body = Buffer.from(req.body);
        else if (typeof req.headers['content-type'] === 'string' && req.headers['content-type'].startsWith('application/x-www-form-urlencoded') && req.body && typeof req.body === 'object') {
          const form = new URLSearchParams();
          for (const [key, value] of Object.entries(req.body)) if (typeof value === 'string') form.set(key, value);
          body = Buffer.from(form.toString());
        } else body = Buffer.from(JSON.stringify(req.body));
      } else {
        const chunks = []; let length = 0;
        for await (const chunk of req) {
          length += Buffer.byteLength(chunk);
          if (length > 65536) return reply(413, 'Request too large');
          chunks.push(Buffer.from(chunk));
        }
        body = Buffer.concat(chunks);
      }
      if (body.length > 65536) return reply(413, 'Request too large');
    }
    try {
      // Render Free may need time to start after idle. Only the read-only
      // sign-in configuration request gets the longer startup window.
      const timeout = req.method === 'GET' && target.pathname === '/api/auth/config' ? 70000 : 25000;
      const upstream = await fetcher(target, {method: req.method, headers, body, redirect: 'manual', signal: AbortSignal.timeout(timeout)});
      if (upstream.status >= 300 && upstream.status < 400) {
        const location = upstream.headers.get('location');
        const allowedAuthReturn = upstream.status === 303 && req.method === 'POST' && target.pathname === '/api/auth/google/complete'
          && (location === '/#updates' || location === '/?login=complete#updates' || location === '/?error=DomainNotAllowed' || location === '/?error=SignInFailed');
        if (!allowedAuthReturn) return reply(502, 'Unexpected API redirect');
      }
      res.statusCode = upstream.status;
      res.setHeader('Content-Type', upstream.headers.get('content-type') || 'application/json');
      res.setHeader('Cache-Control', 'no-store');
      res.setHeader('X-Content-Type-Options', 'nosniff');
      const requestId = upstream.headers.get('x-request-id');
      if (requestId && /^[a-f0-9]{32}$/.test(requestId)) res.setHeader('X-Request-Id', requestId);
      if (upstream.status === 303) res.setHeader('Location', upstream.headers.get('location'));
      let cookies = typeof upstream.headers.getSetCookie === 'function' ? upstream.headers.getSetCookie() : [];
      // Some fetch implementations expose getSetCookie() but return an empty
      // list for upstream responses. The fallback below preserves both SST
      // cookies if an older backend still emits the challenge-clear header.
      if (!cookies.length) {
        const cookie = upstream.headers.get('set-cookie');
        // Headers.get() may join multiple cookies with commas. Split only at
        // the starts of this service's cookie names, so Expires commas (if
        // ever added upstream) are not mistaken for cookie boundaries.
        if (cookie) cookies = cookie.split(/,\s*(?=__Host-sst_(?:session|google)=)/);
      }
      if (cookies.length) res.setHeader('Set-Cookie', cookies);
      res.end(Buffer.from(await upstream.arrayBuffer()));
    } catch { return reply(502, 'API is temporarily unavailable'); }
  };
}
module.exports = createHandler();
module.exports.createHandler = createHandler;
