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

| Fase | Arquivo | Depende de | Status |
|---|---|---|---|
| 1 | [Fundação e mapas](fase-01-fundacao-e-mapas.md) | 0 | pendente |
| 2 | [Página e participantes](fase-02-pagina-e-participantes.md) | 1 | pendente |
| 3 | [Locais e visitas](fase-03-locais-e-visitas.md) | 1 | pendente |
| 4 | [Plano de segurança](fase-04-plano-de-seguranca.md) | 2 (3 opcional) | pendente |
| 5 | [Ofícios](fase-05-oficios.md) | 2 | pendente |
| 6 | [Cobrança](fase-06-cobranca.md) | 2 | pendente |
| 7 | [Pagamento e mensagens](fase-07-pagamento-e-mensagens.md) | 6 | pendente |
| 8 | [Financeiro](fase-08-financeiro.md) | 6, 7 | pendente |
| 9 | [Fechamento](fase-09-fechamento.md) | 1–8 | pendente |
