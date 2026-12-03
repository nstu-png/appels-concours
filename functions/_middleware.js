// Toutes les pages du site passent par ici : sans session valide, on renvoie
// vers la page de connexion.
import { isLoggedIn } from "../lib/auth.js";

const OPEN = new Set(["/login", "/login.html", "/api/login", "/favicon.ico"]);

export async function onRequest({ request, env, next }) {
  const url = new URL(request.url);
  if (OPEN.has(url.pathname)) return next();
  if (!env.SITE_PASSWORD) {
    return new Response("Site pas encore configuré : le mot de passe (SITE_PASSWORD) manque dans Cloudflare.",
      { status: 503, headers: { "content-type": "text/plain; charset=utf-8" } });
  }
  if (await isLoggedIn(request, env.SITE_PASSWORD)) {
    const res = await next();
    const out = new Response(res.body, res);
    out.headers.set("Cache-Control", "no-store");
    out.headers.set("X-Robots-Tag", "noindex");
    return out;
  }
  if (url.pathname.startsWith("/api/")) return new Response("unauthorized", { status: 401 });
  return Response.redirect(`${url.origin}/login`, 302);
}
