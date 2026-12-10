# Fase 9 — Fechamento

## Entregas

1. **E2E Playwright** (memórias `playwright-no-devcontainer`, `e2e-leitura-obsoleta-do-banco`, `e2e-festas-dev-gris-efeitos-reais`).
   Perfis: coordenador, responsável (login emprestado em transação com rollback, memória `dev-gris-beneficiario-sem-user`),
   financeiro e visualizador. Jornada completa: criar atividade com endereço → gerar participantes → plano de
   segurança → ofício → configurar cobrança → abrir janela (job) → pagar pelo token (webhook simulado) → encerrar →
   repasse → finalizar. Desktop 1280 e mobile 390.
2. **Revisões**: `web-design-guidelines` nas páginas novas; `impeccable detect --changed`; `frappe-security-performance`
   (endpoints guest, `ignore_permissions` justificados, SQL, N+1); semgrep; pip-audit.
3. **Evidências** anonimizadas em `docs/evidencias/atividades/` e o README da spec com o status "implementada".
4. **Tutorial no Outline** (coleção Gris › Gris - Tutoriais): "Preparar uma atividade", "Pagar uma atividade
   (responsáveis)" e "Repasse e fechamento (financeiro)". Use "administrativo da UEL".

## Prompt de abertura

```text
Vamos executar a Fase 9 da spec docs/specs/atividades (Fechamento). Confira que as fases 1–8 estão em origin/main. Leia
fases/README.md, spec.md e fases/fase-09-fechamento.md, além das memórias de E2E e Outline. Crie
feat/atividades-f09-fechamento e execute.
```
