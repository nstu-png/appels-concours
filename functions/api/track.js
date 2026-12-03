// Suivi de Dominique (statuts, notes, appels ajoutés), enregistré dans
// Cloudflare KV (liaison TRACK). Une copie par jour est gardée 90 jours.
const KEY = "dominique";
const json = (obj, status = 200) => new Response(JSON.stringify(obj),
  { status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" } });

export async function onRequestGet({ env }) {
  if (!env.TRACK) return json({ error: "stockage non configuré" }, 503);
  const v = await env.TRACK.get(KEY);
  return v ? new Response(v, { headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" } })
           : json({ track: {}, custom: [], saved: null });
}

export async function onRequestPut({ request, env }) {
  if (!env.TRACK) return json({ error: "stockage non configuré" }, 503);
  const body = await request.text();
  if (body.length > 1_000_000) return json({ error: "trop volumineux" }, 413);
  let d;
  try { d = JSON.parse(body); } catch (e) { return json({ error: "format invalide" }, 400); }
  if (!d || typeof d.track !== "object" || !Array.isArray(d.custom || [])) return json({ error: "format invalide" }, 400);
  const saved = new Date().toISOString();
  const value = JSON.stringify({ track: d.track, custom: d.custom || [], saved });
  await env.TRACK.put(KEY, value);
  await env.TRACK.put(`${KEY}:copie:${saved.slice(0, 10)}`, value, { expirationTtl: 90 * 24 * 3600 });
  return json({ ok: true, saved });
}
