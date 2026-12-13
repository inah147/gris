# Fase 6 — Cobrança (configuração, InfinitePay e extrato)

> RFs: 14 (valores), 27–30 (aba só com `tem_cobranca`), 42 (crédito) · Plano §2 (Cobrança, Confirmação, Extrato) e §3.7–3.8
> Fase de dinheiro: cobertura de teste proporcional ao risco (CLAUDE.md).

## Entregas

1. **DocTypes**:
   - `Financeiro da Atividade` e as filhas `Categoria de Participacao`, `Secao Elegivel da Atividade` e
     `Repasse da Atividade` (esta é usada na fase 8);
   - `Cobranca Infinitepay`: `finalidade` "Atividade" + `participante_atividade`.
2. **Aba Pagamentos (coordenação)**:
   - switch "Cobrar pelo Gris";
   - categorias com `currency-input`;
   - datepicker + timepicker para início e limite;
   - seções elegíveis (combobox com Diretoria) e switch "Responsáveis também participam";
   - switch "Enviar mensagens";
   - salvar com prévia ("o que vai acontecer");
   - linha do tempo de status e resumo de pago, pendente e isento.
3. **Valores no participante**: `valor_categoria`/`valor_final` recalculados ao mudar a categoria, o preço ou o ajuste.
   Isenção e redução com justificativa (diálogo). Status `Não liberado`/`Isento` calculados.
4. **`cobranca.py`**:
   - `emitir_para_participante` e `gerar_link_pagamento(participante, origem)` (endpoint com permissão de
     destinatário ou de quem gere);
   - `on_cobranca_atualizada` registrado em `doc_events`;
   - `lancar_credito`;
   - transições de status Agendado/Recebendo calculadas ao salvar (o job da fase 7 faz a virada automática);
   - `conciliar_baixas_de_cobranca` estendido (ou um irmão) para `finalidade="Atividade"`.
5. **Testes de mesa** com o webhook simulado: `payment_check` mockado, idempotência e crédito único.
6. **Atividade para adultos** (`Calendario.publico = "Adultos"`, campo "Para quem", desde 2026-12-11): a cobrança
   vai para a própria pessoa, nunca para um responsável. **Revisto na fase 7 (#PR_F07):** quem paga é decidido pela
   categoria, não pelo público da atividade — adulto (todo associado que não é Beneficiário) paga por si; jovem
   incluído à mão numa atividade para adultos continua pagando pelo responsável. A geração da lista já sai só com adultos (sem
   beneficiários e sem responsáveis); o switch "Responsáveis também participam" fica escondido nesse caso, e
   `_config_da_geracao` ignora `responsaveis_participam` quando `so_adultos`.

## Testes

Cálculo de valores (integral, isento, reduzido inválido); reaproveitamento e substituição da cobrança; nome do
produto; `order_nsu` único; webhook duas vezes; crédito com a carteira e a categoria configuradas; `db.set_value` sem
sobrescrever o pai (teste com dois handlers em sequência); permissões de quem pode configurar.

## Critérios de aceite

- [ ] Configurar uma atividade com 2 categorias, 1 isento e 1 reduzido mostra os totais corretos.
- [ ] O fluxo simulado gera o link, recebe o webhook, marca Pago e lança 1 crédito no extrato.
- [ ] Nenhuma chamada real à InfinitePay nos testes.
- [ ] Atividade "Para adultos": o link e as mensagens vão para o próprio participante adulto.

## Prompt de abertura

```text
Vamos executar a Fase 6 da spec docs/specs/atividades (Cobrança). Confira que a fase 2 está em origin/main. Leia
fases/README.md, spec.md, plano.md, design.md (canvas: página Pagamentos) e fases/fase-06-cobranca.md. Estude
gris/api/financeiro/cobranca_contribuicao.py e infinitepay_checkout.py antes de codar. Crie feat/atividades-f06-cobranca
e implemente com testes fortes. Termine com lint, prints e PR.
```
