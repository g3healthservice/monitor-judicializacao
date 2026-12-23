"""Coleta de fontes publicas de ameacas ciberneticas para docs/ciber/dados.json.

Somente biblioteca padrao. Cada fonte e independente: se uma falhar, o dado da
coleta anterior e mantido com a data original, e o painel mostra essa data.

Uso: python ciber/coletar.py [--saida docs/ciber/dados.json]
"""
from __future__ import annotations

import argparse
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
JANELA_DIAS = 365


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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--saida", default="docs/ciber/dados.json")
    alvo = Path(ap.parse_args().saida)
    anterior = json.loads(alvo.read_text("utf-8")) if alvo.exists() else {}
    saida, falhas = montar(anterior, datetime.now(timezone.utc))
    if "kev" not in saida:
        print("Sem a fonte principal (CISA KEV); nada gravado.", file=sys.stderr)
        return 1
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")), "utf-8")
    # KEV e a fonte principal: falha nela deixa a execucao vermelha no Actions.
    return 1 if "kev" in falhas else 0


if __name__ == "__main__":
    raise SystemExit(main())
