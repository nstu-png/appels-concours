import { makeCookie, sameText } from "../../lib/auth.js";

export async function onRequestPost({ request, env }) {
  let pw = "";
  try { pw = String((await request.formData()).get("password") || ""); } catch (e) {}
  if (env.SITE_PASSWORD && sameText(pw, env.SITE_PASSWORD)) {
    return new Response(null, { status: 303, headers: {
      Location: "/", "Set-Cookie": await makeCookie(env.SITE_PASSWORD) } });
  }
  await new Promise(r => setTimeout(r, 1000)); // ralentit les essais au hasard
  return new Response(null, { status: 303, headers: { Location: "/login?err=1" } });
}
