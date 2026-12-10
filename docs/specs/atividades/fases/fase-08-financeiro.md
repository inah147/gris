# Fase 8 — Financeiro: lista, repasse e finalização

> RFs: 39–42 · Plano §3.7 (repasses)

## Entregas

1. **`/financeiro/atividades`** (card no hub, sidebar e `PAGE_ROLES` com Gestor e Visualizador Financeiro): abas
   Recebendo, A finalizar e Finalizadas; colunas arrecadado, repassado, saldo, pagos/total e prazo; lista no celular.
2. **Na aba Pagamentos da página da atividade** (mesma página, controles extras para `eh_gestor_financeiro`):
   - "Registrar repasse" (valor sugerido = saldo, datepicker, destino em combobox de Carteira e Instituição Financeira
     ativas, observação);
   - lista de repasses;
   - "Finalizar", com conferência e justificativa quando houver saldo (ou bloqueio, conforme a decisão de
     [../design.md](../design.md));
   - depois de finalizada, a cobrança fica só leitura.
3. **Extrato**: transferência do repasse (`TRF-AT-*`), com os dois lados quando o destino é uma Carteira.
4. **`financeiro.py`**: `listar_atividades_financeiro(aba)` em consulta agregada, `registrar_repasse` e `finalizar`.

## Testes

Repasse maior que o saldo; soma dos repasses; transações criadas com os ids determinísticos; finalizar fora do status;
Visualizador só lê; o coordenador não vê os controles do financeiro.

## Critérios de aceite

- [ ] O financeiro registra 2 repasses parciais, finaliza, e o extrato mostra as transferências.
- [ ] A lista bate com a soma dos participantes pagos.

## Prompt de abertura

```text
Vamos executar a Fase 8 da spec docs/specs/atividades (Financeiro). Confira que as fases 6 e 7 estão em origin/main.
Leia fases/README.md, spec.md, plano.md, design.md (canvas: página Financeiro) e fases/fase-08-financeiro.md. Crie
feat/atividades-f08-financeiro e implemente. Termine com testes, lint, prints e PR.
```
