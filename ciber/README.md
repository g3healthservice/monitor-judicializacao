# Central de ciberameaças

- `docs/ciber/index.html`: a central, com as seções Hoje (situação e tarefas), Mapa, Novidades, Empresa (marcas, parceiros, domínios e avisos), Proteção (checklist e resposta a ataque) e modo TV. Os endereços antigos (`#alvos`, `#fluxo`…) continuam valendo.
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

## Alertas por e-mail

`ciber/alertar.py` roda depois de cada coleta e envia e-mail só quando algo **crítico** novo atinge a lista.
Segredos: `CIBER_ALVOS` (botão "Copiar minha lista", em Empresa, Avançado) e os mesmos `SMTP_USER`, `SMTP_PASSWORD`
e `ALERT_EMAIL_TO` do monitor de licitações. Sem os de SMTP, a etapa apenas avisa que está
desligada. Sem `CIBER_ALVOS`, vale `alvos_publicos.json`: só marcas comuns, nunca parceiros ou domínios.

Repositório e logs são públicos: o script não imprime lista, destinatários nem o que casou. O estado
(`alertas.json`) guarda os ids de todos os eventos vistos e HMACs do DNS, com chave que só existe no segredo.
Para desligar, remova a etapa "Alertar por e-mail" do workflow.

## Coleta rápida (Supabase)

O agendador do GitHub atrasa horas neste repositório. Por isso, o projeto Supabase `central-ciber` coleta
CISA KEV, EPSS e NVD a cada 10 minutos (`ciber/supabase/`) e publica `rapido.json`. A página usa, fonte a fonte,
o dado mais novo entre ele e o do GitHub; se o Supabase parar, tudo segue pelo GitHub. Ransomware, imprensa e
e-mails dependem só do GitHub: o ransomware.live não atende a rede do Supabase. Ao mudar `coletar.py`,
mude também `coleta.js` e publique a função de novo.
