# Painel de ciberameaças

Página em `docs/ciber/` (GitHub Pages: `/ciber/`), alimentada por `docs/ciber/dados.json`.

```bash
python ciber/coletar.py                      # atualiza os dados, sem dependencias
python -m pytest tests/test_ciber.py
python -m http.server -d docs/ciber 8000     # abrir localmente (a pagina usa fetch)
```

| Fonte | O que traz |
|---|---|
| CISA KEV | falhas com exploracao confirmada (fonte principal) |
| FIRST EPSS | chance de exploracao em 30 dias |
| ransomware.live | vitimas no Brasil, **so agregados**: nomes nao sao gravados |

O SANS ISC recusa acesso automatizado; por isso aparece no painel so como link.

O workflow `ciber.yml` roda a cada 6 horas. Fonte fora do ar mantem o dado anterior,
com a data original no rodape. Os numeros de relatorios (Check Point, IBM, Verizon) e as
noticias da secao "Cenario no Brasil" sao texto fixo em `index.html`: revisar a mao.
As respostas da avaliacao de risco ficam no navegador de quem responde.
