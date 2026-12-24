// Edge Function "coletar", chamada a cada 10 min pelo pg_cron. So dados publicos.
// Grava rapido.json no bucket publico "ciber"; a pagina usa o dado mais novo entre ele e o do GitHub.
import { createClient } from "npm:@supabase/supabase-js@2";
import { montar } from "./coleta.js";

const sb = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!);
const NOME = "rapido.json";

Deno.serve(async (req) => {
  const { data: ok } = await sb.rpc("ciber_autoriza", { token: req.headers.get("x-ciber-token") ?? "" });
  if (ok !== true) return new Response("nao autorizado", { status: 401 });
  const { data: antes } = await sb.storage.from("ciber").download(NOME);
  const { saida, falhas } = await montar(antes ? JSON.parse(await antes.text()) : {}, new Date());
  if (Object.keys(saida).length) {
    const { error } = await sb.storage.from("ciber").upload(
      NOME, new Blob([JSON.stringify(saida)], { type: "application/json" }),
      { upsert: true, cacheControl: "60", contentType: "application/json" });
    if (error) falhas.push(`gravar: ${error.message}`);
  }
  if (falhas.length) console.error("FALHOU", falhas.join(" | "));
  return Response.json({ falhas }, { status: falhas.length ? 502 : 200 });
});
