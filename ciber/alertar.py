"""Alerta por e-mail quando algo CRITICO atinge a lista de alvos.

Le a lista do segredo CIBER_ALVOS (JSON copiado em "Empresa" na central). Sem o
segredo, usa alvos_publicos.json, que so pode ter marcas comuns: qualquer um le.
O repositorio e os logs sao publicos: este script NUNCA imprime a lista, os
destinatarios nem o que casou com ela.

O estado (alertas.json) tambem e publico, por isso guarda so:
- os ids de TODOS os eventos ja vistos, sem dizer quais interessam a alguem;
- HMACs do DNS dos dominios, com a chave aleatoria que vem dentro do segredo.
Se o envio falhar, o estado nao avanca e a proxima rodada tenta de novo.

Uso: python ciber/alertar.py --dir PASTA   (com dados.json e vivo.json)
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import smtplib
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

from coletar import baixar, dominio, gravar, ler, marca

PAINEL = "https://g3healthservice.github.io/monitor-judicializacao/ciber/"
PUBLICOS = Path(__file__).with_name("alvos_publicos.json")
TIPOS = {"MX": 15, "NS": 2}


def carregar_alvos(texto: str) -> dict:
    d = json.loads(texto)
    lista = lambda k: [str(x).strip() for x in d.get(k) or [] if str(x).strip()]
    alvos = {
        "chave": str(d.get("chave") or ""),
        "forn": {f.lower() for f in lista("forn")},
        "dom": sorted({dominio(x) for x in lista("dom")} - {""}),
        "sup": sorted({dominio(x) for x in lista("sup")} - {""}),
    }
    if alvos["dom"] and len(alvos["chave"]) < 32:
        raise ValueError("lista sem chave")
    return alvos


def ids(dados: dict, vivo: dict) -> list[str]:
    return sorted(["k" + i["cve"] for i in dados.get("kev", {}).get("itens", [])]
                  + ["r" + e["i"] for e in vivo.get("ransom", {}).get("itens", [])])


def criticos(dados: dict, vivo: dict, alvos: dict, vistos: set, agora: datetime) -> list[tuple[str, str]]:
    """Mesmos criterios de "Critico" da central, so para eventos ainda nao vistos."""
    saida = []
    hashes = {marca(d): d for d in alvos["sup"] + alvos["dom"]}
    for e in vivo.get("ransom", {}).get("itens", []):
        d = hashes.get(e["d"]) if e["d"] else None
        if d and "r" + e["i"] not in vistos:
            saida.append((f"{d} foi citado por um grupo de ransomware",
                          f"Grupo: {e['g'] or 'não identificado'}. É alegação dos criminosos: confirme com a empresa. "
                          "Enquanto isso, suspenda integrações e troque chaves e senhas compartilhadas."))
    corte = (agora - timedelta(days=7)).strftime("%Y-%m-%d")
    produtos: dict[str, list[dict]] = {}
    for i in dados.get("kev", {}).get("itens", []):
        if i["forn"].lower() in alvos["forn"] and i["data"] >= corte and "k" + i["cve"] not in vistos:
            produtos.setdefault(f"{i['forn']} {i['prod']}", []).append(i)
    for nome, itens in produtos.items():
        n = len(itens)
        saida.append((f"{nome}: " + ("falha já usada" if n == 1 else f"{n} falhas já usadas") + " em ataques",
                      "Atualize já ou tire o sistema da internet."
                      + (" Usada em ransomware." if any(i["ransom"] for i in itens) else "")
                      + "".join(f"\nhttps://nvd.nist.gov/vuln/detail/{i['cve']}" for i in itens)))
    return saida


def consultar_dns(nome: str, tipo: str) -> list[str]:
    r = baixar(f"https://dns.google/resolve?name={urllib.parse.quote(nome)}&type={tipo}")
    if r.get("Status") != 0:  # falha de DNS nao e mudanca
        raise ValueError("DNS sem resposta valida")
    return sorted(a["data"].lower().rstrip(".") for a in r.get("Answer", []) if a["type"] == TIPOS[tipo])


def conferir_dns(alvos: dict, antes: dict) -> tuple[list[tuple[str, str]], dict]:
    selo = lambda *p: hmac.new(alvos["chave"].encode(), "|".join(p).encode(), "sha256").hexdigest()[:32]
    achados, depois, falhas = [], {}, 0
    for d in alvos["dom"]:
        for tipo, nome in (("MX", "servidor de e-mail (MX)"), ("NS", "servidores DNS (NS)")):
            k = selo(d, tipo)
            try:
                agora = consultar_dns(d, tipo)
            except Exception:
                falhas += 1
                if k in antes:
                    depois[k] = antes[k]
                continue
            depois[k] = selo(d, tipo, *agora)
            if k in antes and antes[k] != depois[k]:
                achados.append((f"{d}: {nome} mudou",
                                f"Agora: {', '.join(agora) or 'nenhum'}. Se não foi você, trate como invasão "
                                "e fale com o registro do domínio."))
    if falhas:
        print(f"DNS: {falhas} consulta(s) sem resposta; valor anterior mantido.")
    return achados, depois


def mensagem(achados: list[tuple[str, str]], primeira: bool, de: str, para: str, marcas=()) -> EmailMessage:
    m = EmailMessage()
    n = len(achados)
    if n:
        assunto = achados[0][0] + (f" e mais {n - 1}" if n > 1 else "")
        m["Subject"] = " ".join(f"[Crítico] {assunto}".split())[:180]
    else:
        m["Subject"] = "Alertas da central de ciberameaças ativados"
    m["From"], m["To"] = de, para
    partes = []
    if primeira:
        partes.append("Os alertas por e-mail estão ativos. A partir de agora, você recebe uma mensagem "
                      "quando algo crítico atingir a sua lista."
                      + (f" Marcas vigiadas: {', '.join(marcas)}." if marcas else "") + (" Já há itens críticos:" if n else ""))
    partes += [f"{t}\n{x}" for t, x in achados]
    partes.append(f"Abrir a central: {PAINEL}")
    m.set_content("\n\n".join(partes) + "\n")
    return m


def enviar(m: EmailMessage, env) -> None:
    porta = int(env.get("SMTP_PORT") or 587)
    cls = smtplib.SMTP_SSL if porta == 465 else smtplib.SMTP
    with cls(env.get("SMTP_HOST") or "smtp.gmail.com", porta, timeout=30) as s:
        if porta != 465:
            s.starttls()
        s.login(env["SMTP_USER"], env["SMTP_PASSWORD"])
        s.send_message(m)


def rodar(pasta: Path, env, agora: datetime) -> int:
    falta = [k for k in ("SMTP_USER", "SMTP_PASSWORD", "ALERT_EMAIL_TO") if not env.get(k)]
    if falta:
        print("Alertas por e-mail desligados. Faltam os segredos: " + ", ".join(falta))
        return 0
    modo = "segredo" if env.get("CIBER_ALVOS") else "publica"
    print(f"Lista de alvos: {modo}.")
    try:
        alvos = carregar_alvos(env.get("CIBER_ALVOS") or PUBLICOS.read_text("utf-8"))
    except Exception:
        print("CIBER_ALVOS invalido: copie a lista de novo em Empresa, na central.", file=sys.stderr)
        return 1
    dados, vivo, estado = ler(pasta / "dados.json"), ler(pasta / "vivo.json"), ler(pasta / "alertas.json")
    if estado.get("modo") != modo:  # primeira vez, ou trocou de lista: confirma e reavalia tudo
        estado = {}
    primeira = not estado
    achados = criticos(dados, vivo, alvos, set(estado.get("vistos", [])), agora)
    mudou, dns = conferir_dns(alvos, estado.get("dns", {}))
    achados = mudou + achados
    if achados or primeira:
        try:
            enviar(mensagem(achados, primeira, env.get("SMTP_FROM") or env["SMTP_USER"], env["ALERT_EMAIL_TO"],
                            sorted(f.capitalize() for f in alvos["forn"])), env)
        except Exception as e:  # so o tipo: a mensagem de erro pode conter enderecos
            print(f"Falha no envio do e-mail ({type(e).__name__}); nova tentativa na proxima rodada.", file=sys.stderr)
            return 1
    gravar(pasta / "alertas.json", {"modo": modo, "vistos": ids(dados, vivo), "dns": dns})
    print("Alertas verificados.")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", required=True)
    raise SystemExit(rodar(Path(ap.parse_args().dir), os.environ, datetime.now(timezone.utc)))
