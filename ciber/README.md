# Central de ciberameaças

- `docs/ciber/index.html`: a central, com os modos Meu painel, Mapa, Fluxo ao vivo, Falhas novas, Meus alvos, Prevenção e resposta e plantão (tela cheia).
- `docs/ciber/guia.html`: prevenção, avaliação de risco e plano de resposta. Os números de relatórios e as notícias dali são texto fixo: revisar à mão.

```bash
python ciber/coletar.py                      # atualiza docs/ciber/{dados,vivo}.json, sem dependências
python -m pytest tests/test_ciber.py
python -m http.server -d docs/ciber 8000     # abrir em http://localhost:8000
```

| Fonte | Como chega | Atraso típico |
|---|---|---|
| ransomware.live (vítimas e imprensa) | coletor no GitHub Actions | 10 a 20 min; o agendador do GitHub pode atrasar mais |
| CISA KEV, FIRST EPSS | coletor | idem |
| NVD | coletor e consulta direta do navegador | 5 min após a publicação |
| DNS dos domínios da pessoa | navegador, via dns.google | a cada 30 min |

O workflow `ciber.yml` publica na branch `ciber-dados`, sempre com um único commit, e a página lê de lá.
Fonte fora do ar mantém o dado anterior e a data original; a central mostra amarelo após 45 minutos.

Privacidade: nomes de vítimas não são gravados. O domínio delas vira hash, e o navegador compara com os
fornecedores cadastrados. Isso evita exibir nomes, mas não é anonimização forte. A lista de cada pessoa
fica só no navegador dela.

`mapa.json` foi gerado de world-atlas 110m (Natural Earth, domínio público). O SANS ISC recusa acesso
automatizado e por isso aparece só como link no guia.
