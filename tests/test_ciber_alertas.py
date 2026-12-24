import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ciber"))
import alertar as a  # noqa: E402
from coletar import marca  # noqa: E402

AGORA = datetime(2026, 1, 15, tzinfo=timezone.utc)
ALVOS = {"chave": "c" * 32, "forn": ["Fortinet"], "dom": ["minha.com.br"], "sup": ["https://www.Parceiro.com.br"]}
ENV = {"CIBER_ALVOS": json.dumps(ALVOS), "SMTP_USER": "u@x", "SMTP_PASSWORD": "p", "ALERT_EMAIL_TO": "destino@x"}


def _kev(cve, forn="Fortinet", data="2026-01-14"):
    return {"cve": cve, "forn": forn, "prod": "FortiOS", "data": data, "ransom": False}


@pytest.fixture
def cena(tmp_path, monkeypatch):
    """Pasta com dados, DNS falso e caixa de saida."""
    class C:
        pasta, saida, mx, falhar = tmp_path, [], ["10 mx1"], False

        def dados(self, kev=(), ransom=()):
            a.gravar(tmp_path / "dados.json", {"kev": {"itens": list(kev)}})
            a.gravar(tmp_path / "vivo.json", {"ransom": {"itens": list(ransom)}})

        def rodar(self, env=ENV):
            return a.rodar(tmp_path, env, AGORA)
    c = C()

    def enviar(m, env):
        if c.falhar:
            raise OSError("destino@x recusado")
        c.saida.append(m)
    monkeypatch.setattr(a, "enviar", enviar)
    monkeypatch.setattr(a, "consultar_dns", lambda n, t: c.mx if t == "MX" else ["ns1"])
    c.dados()
    return c


def test_sem_segredos_nao_faz_nada(cena):
    assert cena.rodar({}) == 0
    assert not cena.saida and not (cena.pasta / "alertas.json").exists()


def test_sem_segredo_de_alvos_usa_lista_publica_e_troca_confirma(cena):
    sem = {k: v for k, v in ENV.items() if k != "CIBER_ALVOS"}
    cena.dados(kev=[_kev("CVE-1", "Microsoft"), _kev("CVE-2")])
    cena.rodar(sem), cena.rodar(sem)
    assert len(cena.saida) == 1
    assert "CVE-1" in cena.saida[0].get_content() and "CVE-2" not in cena.saida[0].get_content()
    cena.rodar()
    assert "ativos" in cena.saida[1].get_content() and "CVE-2" in cena.saida[1].get_content()


def test_lista_publica_so_tem_marcas():
    assert set(json.loads(a.PUBLICOS.read_text())) == {"forn"}


def test_confirma_ativacao_uma_vez(cena):
    cena.rodar(), cena.rodar()
    assert [m["Subject"] for m in cena.saida] == ["Alertas da central de ciberameaças ativados"]


def test_avisa_falha_do_fornecedor_so_uma_vez(cena):
    cena.rodar()
    cena.dados(kev=[_kev("CVE-1"), _kev("CVE-2", "Outro"), _kev("CVE-3", data="2025-12-01")])
    cena.rodar(), cena.rodar()
    assert len(cena.saida) == 2
    corpo = cena.saida[1].get_content()
    assert "CVE-1" in corpo and "CVE-2" not in corpo and "CVE-3" not in corpo


def test_avisa_fornecedor_citado(cena):
    cena.rodar()
    cena.dados(ransom=[{"i": "x", "g": "grupo", "d": marca("parceiro.com.br")}, {"i": "y", "g": "", "d": ""}])
    cena.rodar()
    assert cena.saida[1]["Subject"] == "[Crítico] parceiro.com.br foi citado por um grupo de ransomware"


def test_avisa_mudanca_de_dns(cena):
    cena.rodar()
    cena.mx = ["10 estranho"]
    cena.rodar(), cena.rodar()
    assert len(cena.saida) == 2 and "MX" in cena.saida[1]["Subject"]


def test_falha_de_dns_nao_e_mudanca(cena, monkeypatch):
    cena.rodar()
    antes = a.ler(cena.pasta / "alertas.json")["dns"]
    monkeypatch.setattr(a, "consultar_dns", lambda n, t: 1 / 0)
    cena.rodar()
    assert len(cena.saida) == 1 and a.ler(cena.pasta / "alertas.json")["dns"] == antes


def test_envio_com_falha_tenta_de_novo(cena):
    cena.rodar()
    cena.dados(kev=[_kev("CVE-1")])
    cena.falhar = True
    assert cena.rodar() == 1
    cena.falhar = False
    assert cena.rodar() == 0 and "CVE-1" in cena.saida[1].get_content()


def test_nada_privado_no_log_nem_no_estado(cena, capsys):
    cena.dados(kev=[_kev("CVE-1")])
    cena.falhar = True
    cena.rodar()
    cena.falhar = False
    cena.rodar()
    cena.rodar({**ENV, "CIBER_ALVOS": "{minha.com.br"})
    log = "".join(capsys.readouterr())
    publico = log + (cena.pasta / "alertas.json").read_text()
    for segredo in ("minha.com", "arceiro", "ortinet", "destino@x", "cccc"):
        assert segredo not in publico


def test_agrupa_falhas_do_mesmo_produto(cena):
    cena.dados(kev=[_kev("CVE-1"), _kev("CVE-2")])
    cena.rodar()
    assert cena.saida[0]["Subject"] == "[Crítico] Fortinet FortiOS: 2 falhas já usadas em ataques"
