"""A coleta do Supabase (JavaScript) tem de dar o mesmo resultado que a do GitHub (Python)."""
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from ciber import coletar as c

RAIZ = Path(__file__).parents[1]
AGORA = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
KEV = {"dateReleased": "2026-01-14", "vulnerabilities": [
    {"cveID": f"CVE-2026-{n}", "vendorProject": " Fortinet ", "product": "FortiOS", "vulnerabilityName": "Falha ",
     "dateAdded": d, "dueDate": "2026-02-01", "knownRansomwareCampaignUse": r, "cwes": w}
    for n, d, r, w in ((1, "2026-01-10", "Known", ["CWE-1"]), (2, "2026-01-10", "Unknown", []), (3, "2024-05-01", "Known", []))]}
NVD = {"totalResults": 3, "vulnerabilities": [
    {"cve": {"id": "CVE-A", "published": "2026-01-14T10:00:00.000", "vulnStatus": s, "descriptions": [{"lang": "en", "value": "x" * 300}],
             "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": n}}], "cvssMetricV2": [{"cvssData": {"baseScore": 10}}]}}}
    for s, n in (("Received", 9.8), ("Rejected", 9.8), ("Received", 5))]}

JS = """
import * as c from %s;
const d = JSON.parse(process.argv[1]), a = new Date(d.agora);
console.log(JSON.stringify([c.resumirKev(d.kev, a), c.resumirNvd(d.nvd)]));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="precisa do node")
def test_js_igual_ao_python(monkeypatch):
    monkeypatch.setattr(c, "baixar", lambda *_: NVD)
    esperado = [c.resumir_kev(KEV, AGORA), c.coletar_nvd(AGORA)]
    entrada = json.dumps({"agora": AGORA.isoformat(), "kev": KEV, "nvd": NVD})
    r = subprocess.run(["node", "--input-type=module", "-e", JS % json.dumps((RAIZ / "ciber/supabase/coleta.js").as_uri()), entrada],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == json.loads(json.dumps(esperado))
