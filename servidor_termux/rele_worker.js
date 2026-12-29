/**
 * Relé fijo RMV Capital (Cloudflare Worker).
 * Reenvía cada petición al túnel del teléfono SIN parsear ni reescribir el cuerpo
 * ni las cabeceras, para que Conekta pueda verificar DIGEST sobre los bytes crudos.
 *
 * Variables / KV esperados (igual que el relé actual):
 *   TUNNEL_URL  — URL trycloudflare vigente
 *   REGISTRO_SECRET — secreto de POST /__registrar
 *
 * Este archivo no incluye secretos. Publícalo en el Worker rmv-api si hace falta
 * republicar el relé; el relé en vivo ya reenvía /api/* al teléfono.
 */
const HOP = new Set([
  "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
  "te", "trailers", "transfer-encoding", "upgrade", "host", "cf-connecting-ip",
  "cf-ray", "cf-visitor", "cf-ipcountry", "x-forwarded-proto", "x-real-ip",
]);

function cabecerasHaciaTunel(request) {
  const out = new Headers();
  for (const [k, v] of request.headers) {
    if (!HOP.has(k.toLowerCase())) out.append(k, v);
  }
  return out;
}

async function tunelActual(env) {
  if (env.TUNNEL_URL) return String(env.TUNNEL_URL).replace(/\/$/, "");
  if (env.RMV_TUNEL && typeof env.RMV_TUNEL.get === "function") {
    const u = await env.RMV_TUNEL.get("url");
    if (u) return String(u).replace(/\/$/, "");
  }
  return "";
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname === "/__registrar" && request.method === "POST") {
      const secreto = request.headers.get("X-Registro-Secret") || "";
      if (!env.REGISTRO_SECRET || secreto !== env.REGISTRO_SECRET) {
        return new Response("no autorizado", { status: 401 });
      }
      let cuerpo;
      try { cuerpo = await request.json(); } catch { return new Response("json invalido", { status: 400 }); }
      const destino = String((cuerpo && cuerpo.url) || "");
      if (!/^https:\/\/[a-z0-9-]+\.trycloudflare\.com$/i.test(destino)) {
        return new Response("url invalida", { status: 400 });
      }
      if (env.RMV_TUNEL && typeof env.RMV_TUNEL.put === "function") {
        await env.RMV_TUNEL.put("url", destino);
      }
      return new Response(JSON.stringify({ ok: true, url: destino }), {
        headers: { "content-type": "application/json" },
      });
    }

    const base = await tunelActual(env);
    if (!base) {
      return new Response(JSON.stringify({ error: "tunel_caido" }), {
        status: 503, headers: { "content-type": "application/json" },
      });
    }

    const destino = base + url.pathname + url.search;
    const init = {
      method: request.method,
      headers: cabecerasHaciaTunel(request),
      redirect: "manual",
    };
    if (request.method !== "GET" && request.method !== "HEAD") {
      init.body = await request.arrayBuffer();
    }
    return fetch(destino, init);
  },
};
