// Porte de parte de ciber/coletar.py (CISA KEV, EPSS e NVD).
// O ransomware.live nao atende a rede do Supabase: ransomware e imprensa ficam so com o GitHub.
// tests/test_ciber_supabase.py confere que os dois dao o mesmo resultado.
const KEV_URLS = [
  "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json",
  "https://raw.githubusercontent.com/cisagov/kev-data/main/known_exploited_vulnerabilities.json",
];
const EPSS = "https://api.first.org/data/v1/epss?cve=";
const NVD = "https://services.nvd.nist.gov/rest/json/cves/2.0";
const DIA = 864e5;
const espera = (ms) => new Promise((r) => setTimeout(r, ms));

export async function baixar(url, tentativas = 2) {
  for (let n = 1; ; n++) {
    try {
      const r = await fetch(url, { headers: { "User-Agent": "painel-ciber/1.0" }, signal: AbortSignal.timeout(40000) });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return await r.json();
    } catch (e) {
      if (n >= tentativas) throw e;
      await espera(n * 1000);
    }
  }
}

const iso = (d, n) => d.toISOString().slice(0, n);
const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const conta = (xs) => xs.reduce((m, x) => m.set(x, (m.get(x) ?? 0) + 1), new Map());

export function mesesAte(fim, n) {
  let a = fim.getUTCFullYear(), m = fim.getUTCMonth() + 1;
  const out = [];
  for (let i = 0; i < n; i++) {
    out.push(`${a}-${String(m).padStart(2, "0")}`);
    [a, m] = m === 1 ? [a - 1, 12] : [a, m - 1];
  }
  return out.reverse();
}

export function resumirKev(bruto, agora) {
  const vs = bruto.vulnerabilities;
  if (!vs.length) throw new Error("catalogo KEV vazio");
  const porMes = conta(vs.map((v) => v.dateAdded.slice(0, 7)));
  const corte = iso(new Date(agora - 365 * DIA), 10);
  const conhecida = (v) => v.knownRansomwareCampaignUse === "Known";
  const itens = vs.filter((v) => v.dateAdded >= corte).map((v) => ({
    cve: v.cveID, forn: v.vendorProject.trim(), prod: v.product.trim(), nome: v.vulnerabilityName.trim(),
    data: v.dateAdded, prazo: v.dueDate ?? "", ransom: conhecida(v), cwe: v.cwes?.[0] ?? "",
  }));
  itens.sort((a, b) => cmp(b.data, a.data) || cmp(b.cve, a.cve));
  return {
    total: vs.length, total_ransom: vs.filter(conhecida).length, publicado: bruto.dateReleased ?? "",
    meses: mesesAte(agora, 24).map((m) => [m, porMes.get(m) ?? 0]), itens,
  };
}

async function coletarKev(agora) {
  let erro;
  for (const u of KEV_URLS) try { return resumirKev(await baixar(u), agora); } catch (e) { erro = e; }
  throw erro;
}

async function coletarEpss(cves) {
  const notas = {};
  for (let i = 0; i < cves.length; i += 80) {
    const lote = await baixar(`${EPSS}${cves.slice(i, i + 80).join(",")}&limit=100`);
    for (const d of lote.data) notas[d.cve] = Number(Number(d.epss).toFixed(4));
  }
  if (!Object.keys(notas).length) throw new Error("EPSS sem dados");
  return { notas };
}

export function resumirNvd(d) {
  const nota = (c) => Math.max(0, ...Object.entries(c.metrics ?? {})
    .filter(([k]) => /^cvssMetricV[34]/.test(k)).flatMap(([, ms]) => ms.map((m) => m.cvssData.baseScore)));
  const itens = d.vulnerabilities.map((v) => v.cve).filter((c) => c.vulnStatus !== "Rejected").map((c) => ({
    c: c.id, t: c.published.slice(0, 16), n: nota(c),
    x: (c.descriptions.find((x) => x.lang === "en")?.value ?? "").slice(0, 260),
  })).filter((i) => i.n >= 7).sort((a, b) => cmp(b.t, a.t));
  return { itens, total: d.totalResults };
}

// Fonte que falha mantem o dado e a data anteriores.
export async function montar(anterior, agora) {
  const saida = { ...anterior }, falhas = [];
  const fonte = async (nome, fn) => {
    try { saida[nome] = { ...(await fn()), coletado: iso(agora, 16) + "Z" }; }
    catch (e) { falhas.push(`${nome}: ${e.message}`); }
  };
  await Promise.all([
    fonte("kev", () => coletarKev(agora))
      .then(() => fonte("epss", () => coletarEpss((saida.kev?.itens ?? []).map((i) => i.cve)))),
    fonte("nvd", async () => resumirNvd(await baixar(
      `${NVD}?pubStartDate=${iso(new Date(agora - 2 * DIA), 19)}.000&pubEndDate=${iso(agora, 19)}.000&resultsPerPage=2000`))),
  ]);
  return { saida, falhas };
}
