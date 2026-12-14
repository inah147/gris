# Fases — Atividades do calendário

Cada fase é **uma sessão do Claude Code e um PR**. Abra a sessão nova colando o "Prompt de abertura" do arquivo da fase.

Regras para todas as fases:

- Leia antes: [../spec.md](../spec.md), [../plano.md](../plano.md), [../design.md](../design.md) (link do canvas aprovado) e o
  arquivo da fase.
- Siga as skills do projeto por tipo de tarefa (`frappe-doctype-schema`, `frappe-server-logic`, `frappe-web-portal`,
  `frappe-api-design`, `frappe-security-performance`, `gris-brand-guide`). Portal com Basecoat; Desk nativo.
- Branch a partir de `origin/main` atualizado: `feat/atividades-fNN-<slug>`. Antes de começar, confira se o PR da fase
  anterior foi mergeado (o usuário faz merge por rebase sem avisar).
- Ao terminar: `bench --site dev.gris migrate`, testes da fase, `git add -A` + pre-commit, semgrep com as regras do
  Frappe, `graphify update .`, prints anonimizados em `docs/evidencias/atividades-fNN/` e PR. Marque a fase como
  concluída na tabela abaixo, no mesmo PR.
- Não use `frappe.cache`. Não dispare WhatsApp, cobrança ou Google real a partir de teste ou de E2E.

## Limpeza no fim

`docs/specs/atividades/` é andaime da implementação, não documentação permanente. Na fase 9, depois do último merge:

- remover `docs/specs/atividades/` inteiro (spec, plano, fases, design, mensagens, ofícios, riscos, `referencia/`), levando antes para
  o código o que precisar sobreviver: textos das mensagens e dos ofícios já estarão nos seeds/patches; o catálogo de
  riscos, no patch do Anexo 3; regras importantes, em docstrings;
- remover `docs/evidencias/atividades-*` se as evidências já estiverem nos PRs;
- fora do repo: `propostas/atividades-calendario/` (gerador do canvas) pode ser apagado no bench;
- confirmar com o usuário antes de apagar.

| Fase | Arquivo | Depende de | Status |
|---|---|---|---|
| 1 | [Fundação e mapas](fase-01-fundacao-e-mapas.md) | 0 | concluída (#211) |
| 2 | [Página e participantes](fase-02-pagina-e-participantes.md) | 1 | concluída (#212) |
| 3 | [Locais e visitas](fase-03-locais-e-visitas.md) | 1 | concluída (#213) |
| 4 | [Plano de segurança](fase-04-plano-de-seguranca.md) | 2 (3 opcional) | concluída (#215) |
| 5 | [Ofícios](fase-05-oficios.md) | 2 | concluída (#216) |
| 6 | [Cobrança](fase-06-cobranca.md) | 2 | concluída (#218) |
| 7 | [Pagamento e mensagens](fase-07-pagamento-e-mensagens.md) | 6 | concluída (#219) |
| 8 | [Financeiro](fase-08-financeiro.md) | 6, 7 | concluída (#220) |
| 9 | [Fechamento](fase-09-fechamento.md) | 1–8 | concluída (#221) |
