# Fase 8 — Financeiro: lista, repasse e finalização

> RFs: 39–42, 40a · Plano §3.7 (repasses)

## Entregas

1. **`/financeiro/atividades`** (card no hub, sidebar e `PAGE_ROLES` com Gestor e Visualizador Financeiro): abas
   Recebendo, A finalizar e Finalizadas; colunas arrecadado, repassado, saldo, pagos/total e prazo; lista no celular.
2. **Na aba Pagamentos da página da atividade** (mesma página, controles extras para `eh_gestor_financeiro`):
   - "Registrar repasse": destino (combobox de Carteira e Instituição Financeira ativas), transação de saída e
     transação de chegada escolhidas em listas de candidatas com sugestão (RF-40a), "Buscar outra transação",
     observação. Sem campo de valor: vale o da saída;
   - "Registrar só a saída" quando a chegada ainda não foi importada (status "Aguardando chegada");
   - lista de repasses com as duas pontas e o status; "Desfazer repasse";
   - "Finalizar", com conferência e justificativa quando houver saldo (decidido: permite com justificativa); recusa
     se houver repasse "Aguardando chegada";
   - depois de finalizada, a cobrança fica só leitura.
3. **Extrato**: nada é criado. Registrar marca as duas transações (`repasse_entre_contas`, `nome_atividade`,
   `transacao_revisada`) guardando o estado anterior; desfazer restaura. O job diário de conciliação fecha os
   "Aguardando chegada" com candidata única de valor igual.
4. **`financeiro.py`**: `listar_atividades_financeiro(aba)` em consulta agregada, `sugerir_saidas`, `sugerir_chegadas`,
   `buscar_transacoes`, `registrar_repasse`, `desfazer_repasse`, `vincular_chegadas_pendentes` (job) e `finalizar`.

## Testes

Ranking das candidatas (valor igual primeiro, janela de datas, carteira e sinal certos, fora de outro repasse, crédito
`COBIP-` fora); pré-seleção só com candidata única; repasse maior que o saldo (aporte: pede confirmação e fica à vista); mesma transação em dois repasses;
diferença de tarifa exige confirmação; desfazer restaura o estado anterior; job vincula só com candidata única;
finalizar com "Aguardando chegada" recusado; finalizar fora do status;
Visualizador só lê; o coordenador não vê os controles do financeiro.

## Critérios de aceite

- [x] O financeiro registra 2 repasses parciais escolhendo saída e chegada já importadas, finaliza, e o extrato
  mostra as 4 transações marcadas como repasse da atividade, sem nenhuma transação nova.
- [x] Com o extrato do destino importado depois, o job vincula a chegada pendente sozinho.
- [x] A lista bate com a soma dos participantes pagos.

## Prompt de abertura

```text
Vamos executar a Fase 8 da spec docs/specs/atividades (Financeiro). Confira que as fases 6 e 7 estão em origin/main.
Leia fases/README.md, spec.md, plano.md, design.md (canvas: página Financeiro) e fases/fase-08-financeiro.md. Crie
feat/atividades-f08-financeiro e implemente. Termine com testes, lint, prints e PR.
```
