import importlib.util
from datetime import datetime, timezone
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "ciber_coletar", Path(__file__).resolve().parents[1] / "ciber" / "coletar.py"
)
c = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(c)
AGORA = datetime(2026, 1, 15, tzinfo=timezone.utc)


def _v(cve, data, ransom="Unknown"):
    return {"cveID": cve, "vendorProject": "X", "product": "Y", "vulnerabilityName": "Z",
            "dateAdded": data, "knownRansomwareCampaignUse": ransom}


def test_meses_atravessa_o_ano():
    assert c.meses_ate(AGORA, 3) == ["2025-11", "2025-12", "2026-01"]


def test_kev_janela_ordem_e_ransomware():
    r = c.resumir_kev({"vulnerabilities": [
        _v("CVE-1", "2021-01-01", "Known"), _v("CVE-2", "2025-12-01"), _v("CVE-3", "2026-01-10", "Known")]}, AGORA)
    assert (r["total"], r["total_ransom"]) == (3, 2)
    assert [i["cve"] for i in r["itens"]] == ["CVE-3", "CVE-2"]
    assert r["meses"][-1] == ["2026-01", 1]


def test_ransomware_nao_grava_nome_de_vitima():
    r = c.resumir_ransom([{"post_title": "Hospital Tal", "group_name": "g", "activity": "Healthcare",
                           "published": "2026-01-02T10:00:00+00:00"}], AGORA)
    assert r["total12m"] == r["saude12m"] == 1
    assert r["grupos"] == [("g", 1)]
    assert "Hospital Tal" not in str(r)


def test_fonte_fora_do_ar_mantem_dado_anterior(monkeypatch):
    def cai(*a, **k):
        raise OSError("fora")
    monkeypatch.setattr(c, "baixar", cai)
    antes = {"kev": {"itens": [], "coletado": "2026-01-01T00:00Z"}}
    saida, falhas = c.montar(antes, AGORA)
    assert saida == antes and falhas == ["kev", "epss", "ransom"]


def _vitima(url, quando):
    return {"url": url, "victim": "Hospital Tal", "domain": "https://www.Hospital.com.br/x", "country": "BR",
            "group": "g", "activity": "Healthcare", "discovered": quando}


def test_evento_guarda_so_o_hash_do_dominio():
    e = c.evento(_vitima("u1", "2026-01-14T10:00:00+00:00"))
    assert e["d"] == c.marca("hospital.com.br")
    assert "ospital" not in str(e)


def test_eventos_acumulam_sem_duplicar_e_descartam_antigos(monkeypatch):
    velho = c.evento(_vitima("u0", "2025-11-01T00:00:00"))
    um = c.evento(_vitima("u1", "2026-01-14T10:00:00"))
    monkeypatch.setattr(c, "baixar", lambda u: [_vitima("u1", "2026-01-14T10:00:00"), _vitima("u2", "2026-01-15T00:00:00")])
    itens = c.coletar_eventos([velho, um], AGORA)["itens"]
    assert [e["t"] for e in itens] == ["2026-01-15T00:00", "2026-01-14T10:00"]


def test_imprensa_recusa_link_que_nao_e_web(monkeypatch):
    monkeypatch.setattr(c, "baixar", lambda u: [
        {"title": "a", "url": "javascript:x", "date": "2026-01-01"},
        {"title": "b", "url": "https://x", "date": "2026-01-01"}])
    assert [i["n"] for i in c.coletar_imprensa()["itens"]] == ["b"]
