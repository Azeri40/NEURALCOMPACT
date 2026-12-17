/**
 * Vercel Function: same-origin API proxy for the deployed CompactAI site.
 *
 *   browser ──/api/*──▶ this function ──HTTPS + X-CompactAI-Proxy-Key──▶ Cloudflare Tunnel ──▶ gateway :8080 (lab PC)
 *
 * - The backend address (BACKEND_URL) and the shared key (COMPACTAI_PROXY_KEY) are server-side environment
 *   variables; neither ever reaches the browser.
 * - Only API paths are forwarded, only with an allow-list of headers, with a body-size limit and timeouts.
 * - GPU job submission/cancellation is refused here as well as on the gateway.
 * - Fizi answers (Server-Sent Events) are streamed through unbuffered.
 */

export const config = { runtime: 'nodejs' };

const FORWARD_REQUEST_HEADERS = ['content-type', 'accept', 'authorization', 'x-request-id', 'x-fizi-client', 'last-event-id'];
const FORWARD_RESPONSE_HEADERS = ['content-type', 'cache-control', 'content-disposition', 'content-security-policy', 'x-request-id', 'retry-after', 'x-content-type-options'];
const MAX_BODY = 64 * 1024;
const JOB_CONTROL = /^\/?(runs\/[^/]+\/cancel|experiments\/submit|knowledge\/reindex)\/?$/;
const SAFE_PATH = /^[A-Za-z0-9._~\-/%:@]*$/;
const STREAM = /^\/?fizi\/conversations\/[^/]+\/messages\/?$/;

function json(status: number, code: string, message: string, extra: Record<string, string> = {}) {
  return new Response(JSON.stringify({ error: { code, message, request_id: null, details: {} }, status, message }), {
    status,
    headers: { 'content-type': 'application/json', 'cache-control': 'no-store', ...extra },
  });
}

async function handle(request: Request): Promise<Response> {
  const backend = (process.env.BACKEND_URL ?? '').replace(/\/+$/, '');
  const key = process.env.COMPACTAI_PROXY_KEY ?? '';
  if (!/^https:\/\/[a-z0-9.-]+$/i.test(backend) || key.length < 32) return json(503, 'backend_offline', 'Backend offline');

  const url = new URL(request.url);
  // vercel.json rewrites /api/<path> to /api/proxy?__p=<path>; the remaining query string is the client's.
  const path = (url.searchParams.get('__p') ?? '').replace(/^\/+/, '');
  url.searchParams.delete('__p');
  // Vercel also appends the rewrite's named capture (:path*) as ?path=…; it is routing, not the client's query.
  const captured = url.searchParams.get('path');
  if (captured !== null && captured.replace(/^\/+/, '') === path) url.searchParams.delete('path');
  if (!SAFE_PATH.test(path) || /(^|\/)\.\.?(\/|$)/.test(decodeURIComponent(path)) || /%2f|%5c/i.test(path)) {
    return json(400, 'unsafe_path', 'Invalid API path.');
  }
  if (JOB_CONTROL.test(path)) return json(403, 'forbidden', 'GPU job control is available only on the lab computer.');

  const method = request.method.toUpperCase();
  if (!['GET', 'POST', 'DELETE'].includes(method)) return json(405, 'method_not_allowed', 'Method not allowed.');

  const headers = new Headers();
  for (const h of FORWARD_REQUEST_HEADERS) {
    const v = request.headers.get(h);
    if (v) headers.set(h, v);
  }
  headers.set('x-compactai-proxy-key', key);
  const ip = (request.headers.get('x-forwarded-for') ?? request.headers.get('x-real-ip') ?? '').split(',')[0]!.trim();
  if (/^[0-9A-Fa-f:.]{2,45}$/.test(ip)) headers.set('x-compactai-client-ip', ip);

  let body: ArrayBuffer | undefined;
  if (method === 'POST') {
    const declared = Number(request.headers.get('content-length') ?? 0);
    if (declared > MAX_BODY) return json(413, 'request_too_large', 'Request body too large.');
    body = await request.arrayBuffer();
    if (body.byteLength > MAX_BODY) return json(413, 'request_too_large', 'Request body too large.');
  }

  const streaming = STREAM.test(path);
  const target = `${backend}/api/${path}${url.search}`;
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method,
      headers,
      body,
      redirect: 'manual',
      // Fizi streams may run for minutes; everything else must answer quickly.
      signal: AbortSignal.timeout(streaming ? 290_000 : 30_000),
    });
  } catch {
    return json(503, 'backend_offline', 'Backend offline');
  }
  // Cloudflare answers 530/1033 when the tunnel is down.
  if (upstream.status === 530 || upstream.status === 1033) return json(503, 'backend_offline', 'Backend offline');

  const out = new Headers();
  for (const h of FORWARD_RESPONSE_HEADERS) {
    const v = upstream.headers.get(h);
    if (v) out.set(h, v);
  }
  if (!out.has('cache-control')) out.set('cache-control', 'no-store');
  if (streaming) {
    out.set('x-accel-buffering', 'no');
    out.set('cache-control', 'no-cache, no-transform');
  }
  return new Response(upstream.body, { status: upstream.status, headers: out });
}

export const GET = handle;
export const POST = handle;
export const DELETE = handle;
export function OPTIONS() {
  return new Response(null, { status: 204, headers: { allow: 'GET, POST, DELETE' } });
}
