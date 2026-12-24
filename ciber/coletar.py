"""Coleta de fontes publicas de ameacas ciberneticas para docs/ciber/.

Grava dados.json (catalogos e agregados) e vivo.json (eventos dos ultimos 30 dias).

Somente biblioteca padrao. Cada fonte e independente: se uma falhar, o dado da
coleta anterior e mantido com a data original, e o painel mostra essa data.

Uso: python ciber/coletar.py [--dir docs/ciber]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

KEV_URLS = (
    "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json",
    # Espelho oficial da CISA no GitHub.
    "https://raw.githubusercontent.com/cisagov/kev-data/main/known_exploited_vulnerabilities.json",
)
EPSS_URL = "https://api.first.org/data/v1/epss?cve="
RANSOM_URL = "https://api.ransomware.live/v2/countryvictims/BR"
RANSOM_API = "https://api.ransomware.live/v2"
JANELA_DIAS = 365
NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
VIVO_DIAS = 30


def baixar(url: str, tentativas: int = 3):
    for n in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "painel-ciber/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception:
            if n == tentativas - 1:
                raise
            time.sleep(n + 1)


def meses_ate(fim: datetime, n: int) -> list[str]:
    a, m, out = fim.year, fim.month, []
    for _ in range(n):
        out.append(f"{a}-{m:02d}")
        a, m = (a - 1, 12) if m == 1 else (a, m - 1)
    return out[::-1]


def resumir_kev(bruto: dict, agora: datetime) -> dict:
    vs = bruto["vulnerabilities"]
    if not vs:
        raise ValueError("catalogo KEV vazio")
    por_mes = Counter(v["dateAdded"][:7] for v in vs)
    corte = (agora - timedelta(days=JANELA_DIAS)).strftime("%Y-%m-%d")
    itens = [
        {
            "cve": v["cveID"],
            "forn": v["vendorProject"].strip(),
            "prod": v["product"].strip(),
            "nome": v["vulnerabilityName"].strip(),
            "data": v["dateAdded"],
            "prazo": v.get("dueDate", ""),
            "ransom": v.get("knownRansomwareCampaignUse") == "Known",
            "cwe": (v.get("cwes") or [""])[0],
        }
        for v in vs
        if v["dateAdded"] >= corte
    ]
    itens.sort(key=lambda i: (i["data"], i["cve"]), reverse=True)
    return {
        "total": len(vs),
        "total_ransom": sum(v.get("knownRansomwareCampaignUse") == "Known" for v in vs),
        "publicado": bruto.get("dateReleased", ""),
        "meses": [[m, por_mes.get(m, 0)] for m in meses_ate(agora, 24)],
        "itens": itens,
    }


def coletar_kev(agora: datetime) -> dict:
    erro = None
    for url in KEV_URLS:
        try:
            return resumir_kev(baixar(url), agora)
        except Exception as e:  # tenta o espelho
            erro = e
    raise erro  # type: ignore[misc]


def coletar_epss(cves: list[str]) -> dict:
    notas: dict[str, float] = {}
    for i in range(0, len(cves), 80):
        lote = baixar(EPSS_URL + ",".join(cves[i : i + 80]) + "&limit=100")
        notas.update({d["cve"]: round(float(d["epss"]), 4) for d in lote["data"]})
    if not notas:
        raise ValueError("EPSS sem dados")
    return {"notas": notas}


def resumir_ransom(vitimas: list[dict], agora: datetime) -> dict:
    """So agregados: nomes de vitimas sao alegacoes de criminosos e nao sao gravados."""
    meses = meses_ate(agora, 12)
    corte = meses[0]
    recentes = []
    for v in vitimas:
        data = str(v.get("published") or v.get("discovered") or "")[:10]
        if data[:7] >= corte:
            recentes.append((data, v))
    if not recentes:
        raise ValueError("sem vitimas BR na janela (o formato da API mudou?)")
    por_mes = Counter(d[:7] for d, _ in recentes)

    def topo(campo):
        c = Counter(str(v.get(campo) or "").strip() for _, v in recentes)
        for vazio in ("", "Not Found", "None"):
            c.pop(vazio, None)
        return c.most_common(8)

    return {
        "total12m": len(recentes),
        "saude12m": sum("health" in str(v.get("activity") or "").lower() for _, v in recentes),
        "meses": [[m, por_mes.get(m, 0)] for m in meses],
        "grupos": topo("group_name"),
        "setores": topo("activity"),
    }


def coletar_ransom(agora: datetime) -> dict:
    d = baixar(RANSOM_URL)
    return resumir_ransom(d if isinstance(d, list) else d.get("victims", []), agora)


def marca(texto: str, n: int = 16) -> str:
    return hashlib.sha256(texto.encode()).hexdigest()[:n]


def dominio(v: str) -> str:
    """'https://www.Empresa.com.br/x' -> 'empresa.com.br' (mesma regra em index.html)."""
    v = str(v or "").strip().lower().split("://")[-1].split("/")[0].split(":")[0]
    v = v[4:] if v.startswith("www.") else v
    return v if "." in v else ""


def evento(v: dict) -> dict:
    """Evento sem o nome da vitima. O dominio vira hash so para a pessoa poder
    conferir, no proprio navegador, se um fornecedor dela foi citado."""
    dom = dominio(v.get("domain") or v.get("website"))
    limpo = lambda c: "" if v.get(c) in (None, "None", "Not Found") else str(v[c]).strip()
    return {
        "i": marca(str(v.get("url") or v.get("victim")), 10),
        "t": str(v.get("discovered") or v["attackdate"])[:16],
        "p": limpo("country").upper()[:2],
        "g": limpo("group"),
        "s": limpo("activity"),
        "d": marca(dom) if dom else "",
    }


def coletar_eventos(anteriores: list[dict], agora: datetime) -> dict:
    if anteriores:
        brutos = baixar(f"{RANSOM_API}/recentvictims")
    else:  # primeira carga: mes atual e anterior completos
        brutos = [v for m in meses_ate(agora, 2) for v in baixar(f"{RANSOM_API}/victims/{m.replace('-', '/')}")]
    corte = (agora - timedelta(days=VIVO_DIAS)).strftime("%Y-%m-%dT%H:%M")
    todos = {e["i"]: e for e in anteriores}
    for v in brutos:
        e = evento(v)
        todos.setdefault(e["i"], e)
    itens = sorted((e for e in todos.values() if e["t"] >= corte), key=lambda e: e["t"], reverse=True)
    if not itens:
        raise ValueError("nenhum evento na janela")
    return {"itens": itens}


def coletar_imprensa() -> dict:
    itens = [
        {"t": a["date"], "v": a.get("added", ""), "p": str(a.get("country") or "").upper()[:2],
         "n": str(a["title"]).strip()[:200], "u": a["url"]}
        for a in baixar(f"{RANSOM_API}/recentcyberattacks")
        if str(a.get("url", "")).startswith(("https://", "http://")) and a.get("title")
    ]
    if not itens:
        raise ValueError("sem noticias")
    itens.sort(key=lambda a: (a["t"], a["v"]), reverse=True)
    return {"itens": itens[:60]}


def nota_cvss(cve: dict) -> float:
    notas = [m["cvssData"]["baseScore"] for k, ms in cve.get("metrics", {}).items()
             if k.startswith(("cvssMetricV3", "cvssMetricV4")) for m in ms]
    return max(notas, default=0)


def coletar_nvd(agora: datetime) -> dict:
    f = "%Y-%m-%dT%H:%M:%S.000"
    d = baixar(f"{NVD_URL}?pubStartDate={(agora - timedelta(days=2)).strftime(f)}"
               f"&pubEndDate={agora.strftime(f)}&resultsPerPage=2000")
    itens = [
        {"c": v["cve"]["id"], "t": v["cve"]["published"][:16], "n": nota_cvss(v["cve"]),
         "x": next((x["value"] for x in v["cve"]["descriptions"] if x["lang"] == "en"), "")[:260]}
        for v in d["vulnerabilities"] if v["cve"].get("vulnStatus") != "Rejected"
    ]
    itens = sorted((i for i in itens if i["n"] >= 7), key=lambda i: i["t"], reverse=True)
    return {"itens": itens, "total": d["totalResults"]}


def montar_vivo(anterior: dict, agora: datetime) -> dict:
    """Mesma regra de montar(): fonte que falha mantem o dado e a data anteriores."""
    carimbo, saida = agora.strftime("%Y-%m-%dT%H:%MZ"), dict(anterior)
    antes = anterior.get("ransom", {}).get("itens", [])
    for nome, fn in (("ransom", lambda: coletar_eventos(antes, agora)), ("imprensa", coletar_imprensa),
                     ("nvd", lambda: coletar_nvd(agora))):
        try:
            saida[nome] = {**fn(), "coletado": carimbo}
            print(f"ok      vivo/{nome}")
        except Exception as e:
            print(f"FALHOU  vivo/{nome}: {e}", file=sys.stderr)
    return saida


def montar(anterior: dict, agora: datetime) -> tuple[dict, list[str]]:
    carimbo = agora.strftime("%Y-%m-%dT%H:%MZ")
    saida, falhas = dict(anterior), []

    def fonte(nome, fn):
        try:
            saida[nome] = {**fn(), "coletado": carimbo}
            print(f"ok      {nome}")
        except Exception as e:
            falhas.append(nome)
            print(f"FALHOU  {nome}: {e}", file=sys.stderr)

    fonte("kev", lambda: coletar_kev(agora))
    cves = [i["cve"] for i in saida.get("kev", {}).get("itens", [])]
    fonte("epss", lambda: coletar_epss(cves))
    fonte("ransom", lambda: coletar_ransom(agora))
    return saida, falhas


def ler(p: Path) -> dict:
    return json.loads(p.read_text("utf-8")) if p.exists() else {}


def gravar(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), "utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", default="docs/ciber")
    pasta = Path(ap.parse_args().dir)
    agora = datetime.now(timezone.utc)
    gravar(pasta / "vivo.json", montar_vivo(ler(pasta / "vivo.json"), agora))
    saida, falhas = montar(ler(pasta / "dados.json"), agora)
    if "kev" not in saida:
        print("Sem a fonte principal (CISA KEV); dados.json nao gravado.", file=sys.stderr)
        return 1
    gravar(pasta / "dados.json", saida)
    # KEV e a fonte principal: falha nela deixa a execucao vermelha no Actions.
    return 1 if "kev" in falhas else 0


if __name__ == "__main__":
    raise SystemExit(main())
