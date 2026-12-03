// Authentification simple par mot de passe (variable SITE_PASSWORD de Cloudflare).
// Le cookie de session est signé (HMAC) avec ce mot de passe : le changer
// déconnecte tous les appareils.
const enc = new TextEncoder();
export const COOKIE = "ddb_s";
const MAX_AGE = 400 * 24 * 3600; // 400 jours, le maximum accepté par les navigateurs

async function hmac(secret, msg) {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret),
    { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode(msg));
  return [...new Uint8Array(sig)].map(b => b.toString(16).padStart(2, "0")).join("");
}

export function sameText(a, b) {
  a = String(a || ""); b = String(b || "");
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++)
    diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return diff === 0;
}

export async function makeCookie(secret) {
  const exp = String(Date.now() + MAX_AGE * 1000);
  const tok = exp + "." + await hmac(secret, exp);
  return `${COOKIE}=${tok}; Path=/; Max-Age=${MAX_AGE}; HttpOnly; Secure; SameSite=Lax`;
}

export function readCookie(request, name) {
  const h = request.headers.get("Cookie") || "";
  for (const part of h.split(";")) {
    const [k, ...v] = part.trim().split("=");
    if (k === name) return v.join("=");
  }
  return "";
}

export async function isLoggedIn(request, secret) {
  if (!secret) return false;
  const tok = readCookie(request, COOKIE);
  const [exp, sig] = tok.split(".");
  if (!exp || !sig || Number(exp) < Date.now()) return false;
  return sameText(await hmac(secret, exp), sig);
}
