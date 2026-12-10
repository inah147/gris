# Fase 7 — Pagamento pelo responsável e mensagens

> RFs: 31–38, 48 · Plano §2 (Token, Janela e mensagens) · Textos: [../mensagens.md](../mensagens.md)

## Entregas

1. **Token**: `Token de Pagamento de Atividade` e `pagamento_publico.py` (`obter_token`, `destinatario_do_token`,
   `url_publica`), seguindo `contribuicao_token.py`.
2. **Páginas**, com um componente/include compartilhado de "cartão de atividade por jovem":
   - `/responsavel/atividades`: card no hub e no sidebar;
   - `/meu_painel/atividades`;
   - `/atividade/pagar/<token>`: guest, rate limit, `website_route_rules`, prefixo no `base.html`.

   Estados: não liberado, aguardando (Pagar), gerando link, falha, prazo encerrado, pago (Abrir comprovante, com
   `is_safe_receipt_url`) e isento. O retorno com `?pago=` faz polling a cada 5 s por até 2 min.
3. **Mensagens**, em `mensagens.py`:
   - `processar_janelas()` (scheduler `hourly`);
   - `mensagens_de_abertura` (pura, agrupa por destinatário);
   - envio na abertura, aviso de participante incluído (chamado de `adicionar_participante`) e encerramento ao grupo
     do financeiro;
   - interruptores (atividade + globais);
   - modelos de texto do Single;
   - "Estender prazo" (volta para Recebendo; o encerramento pode avisar de novo, com `encerramento_avisado_em` zerado).
4. **`Log de Mensagem`**: novas opções de `destinatario_tipo`.

## Testes

Agrupamento por família; menor → responsável; adulto → ele mesmo; isento fora; idempotência do job; mensagens
desligadas; pendentes canceladas no encerramento; token de outra família não vê nada; rate limit; o comprovante só
aparece com URL segura.

## Critérios de aceite

- [ ] No dev.gris, com `enqueue` bloqueado e a Evolution falsa, a abertura gera N logs para N famílias e o encerramento
      gera 1 log para o grupo.
- [ ] O fluxo pelo celular (390 px) no token: Pagar → (checkout simulado) → volta → "Confirmando…" → Pago → Abrir
      comprovante.

## Prompt de abertura

```text
Vamos executar a Fase 7 da spec docs/specs/atividades (Pagamento e mensagens). Confira que a fase 6 está em
origin/main. Leia fases/README.md, spec.md, plano.md, mensagens.md, design.md (canvas: páginas Responsável e
Mensagens) e fases/fase-07-pagamento-e-mensagens.md. Atenção às memórias sobre a Evolution de produção no dev e o
e-mail de saída ativo. Crie feat/atividades-f07-pagamento e implemente. Termine com testes, lint, prints mobile e PR.
```
