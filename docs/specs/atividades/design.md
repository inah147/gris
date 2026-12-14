# Design — Atividades do calendário

> Fase 0 · proposta de UI/UX para iterar antes de implementar. Dados das telas são fictícios.

- **Canvas** (Artifact tipo Design, 49 pranchetas em 10 páginas): https://claude.ai/artifact/SftH7PdhbiQikKnp1fWJqU
- **Protótipo clicável** (as mesmas telas, navegação no rodapé): https://claude.ai/artifact/WYPdPeWvW9Kk393psz1112
- O gerador das telas fica fora do repo, em `propostas/atividades-calendario/` no bench.

## Brief

| | |
|---|---|
| Superfície | Portal (Basecoat), modo **Operate**: quem usa está fazendo uma tarefa, não lendo. |
| Quem usa | Coordenação da atividade (desktop na preparação, celular no campo), responsável (celular, vindo do WhatsApp), financeiro (desktop), quem faz visita técnica (celular, no local, às vezes sem sinal). |
| Tom visual | O do Gris de hoje (DESIGN.md): azul #1f6aa5 único, Bricolage em títulos e números, Figtree no texto, cartões brancos, cor de ramo só como bolinha. Nada novo inventado. |
| Princípio | Cada tela responde "o que falta e qual o próximo passo". O sistema preenche, a pessoa confere. |

## Decisões de fluxo

1. **A atividade é uma página, não um modal.** `/calendario/atividades/<id>` com abas Dados gerais · Participantes ·
   Segurança · Pagamentos. O modal do `/calendario` ganha "Abrir página da atividade".
2. **Cartão "Preparação"** na aba Dados gerais: endereço, participantes, segurança, ofícios, pagamentos, cada um com
   estado e link. É o que substitui um wizard: a pessoa preenche em qualquer ordem e vê o que falta.
3. **Automático, mas editável e rastreável.** Endereço vem do Google ou de um local salvo; serviços próximos vêm da
   busca e cada um ganha "conferido"; riscos vêm do Anexo 3; no ofício cada campo diz "da atividade" ou "alterado · era
   X" com "voltar ao automático", e a prévia destaca o que mudou.
4. **Configuração vira consequência.** Na cobrança, o cartão Resumo traduz o que foi configurado ("34 mensagens no
   WhatsApp: 30 para responsáveis, 4 para adultos; irmãos numa mensagem só"). Agendar mostra o que vai acontecer antes
   de acontecer.
5. **Uma ação por linha** no painel do responsável: Pagar, Abrir comprovante, ou o motivo de não poder ("Abre em
   01/03", "Prazo encerrado"). No celular, a ação ocupa a largura toda.
6. **Link do WhatsApp sem login** mostra só a família daquele link. O link da InfinitePay nunca vai na mensagem.
7. **Financeiro usa a mesma página da atividade**, com Fechamento, Repasses e Finalizar a mais. A lista do financeiro
   separa Recebendo · A finalizar · Finalizadas, com o saldo não repassado em destaque.
8. **Repasse é vínculo, não lançamento.** O financeiro escolhe a saída da Infinitepay e a chegada no destino, que já
   vieram pela importação do extrato. O Gris lista as candidatas e só pré-seleciona quando há uma única de valor igual
   na janela. Sem chegada importada ainda, registra só a saída ("Aguardando chegada") e o job diário fecha depois.
9. **Visita técnica é um passo a passo no celular** (5 passos), com Sim/Não grandes, salvamento automático ("Salvo às
   14:32"), fotos e revisão que aponta pendências. Atualizar cria uma visita nova pré-preenchida; o histórico fica.
10. **Vazios com o mascote** (lista vazia `gris-sad`, busca `gris-search`, "gerar lista" `gris-idea`); ícone Lucide só
   em vazio utilitário.

## Movimento (choreograph / emil)

Só onde há mudança de estado; nada em navegação de uso diário.

| Momento | Movimento | Por quê |
|---|---|---|
| Botão pressionado | `scale(.97)` em 160 ms, `cubic-bezier(.23,1,.32,1)` | Resposta ao toque |
| Diálogo / folha inferior | entrada 200 ms ease-out (folha sobe do rodapé, diálogo `scale(.96)`→1 + opacidade) | Ocasional; saída igual e mais curta |
| Linha de participante muda de status | troca do selo com crossfade 150 ms | Mostra que o webhook chegou sem recarregar |
| Pagamento confirmado | único momento de celebração: mascote `gris-excited` entra com leve subida, 300 ms | Raro e emocional |
| Listas, abas, menus | sem animação e sem stagger | Usados dezenas de vezes por dia |

Tudo some com `prefers-reduced-motion: reduce` (fica só a opacidade).

## Rodada 1 — decisões para validar

| # | Tema | Proposta | Alternativa | Decisão |
|---|---|---|---|---|
| 1 | Abas | 4 abas: Participantes separada; ofício como ação "Gerar ofício" | 3 abas pedidas, participantes dentro de Pagamentos | **4 abas**, mas Participantes e Pagamentos só aparecem se a atividade usa (switches no formulário; Abertura geral nunca tem) |
| 2 | Finalizar com saldo não repassado | Permite com justificativa + "conferi pagamentos e repasses" | Bloquear até o saldo zerar | **Permite com justificativa** |
| 3 | Mensagem de abertura | Uma por família, irmãos juntos, um link | Uma por jovem | **Uma por família** |
| 4 | Saída da InfinitePay cobrindo várias atividades | Não suportado | Dividir a saída entre atividades | **Não suportado** |

Itens que as telas trouxeram e já entraram na spec: RF-48 (reenviar link), RF-49 (filtro "Que eu coordeno"), RF-50
(Emergência SAMU 192 no celular), RF-51 (cartão Preparação), RF-52 (copiar endereço).

## Mapa de telas → fases

| Página do canvas | Pranchetas | Fase |
|---|---|---|
| Atividades | a-lista, a-detalhe, a-form, a-estados, a-detalhe-visualizador, a-lista-vazia, a-lista-m, a-detalhe-m | 1 (form/endereço), 2 |
| Participantes | p-lista, p-vazio, p-adicionar, p-isencao, p-remover, p-lista-m | 2 (isenção: 6) |
| Segurança | s-plano, s-plano-2, s-pdf, s-visualizador, s-plano-m | 4 |
| Ofícios | o-lista, o-form, o-form-m | 5 |
| Pagamentos | g-config, g-confirmar, g-recebendo | 6 |
| Responsável | r-lista, r-adulto, r-token, r-gerando, r-confirmando, r-pago, r-estados | 7 |
| Financeiro | f-lista, f-detalhe, f-repasse, f-repasse-pendente, f-finalizar | 8 |
| Locais e visitas | l-lista, l-detalhe, l-visitas, l-novo, l-visita-1…5 | 3 |
| Mensagens | m-abertura, m-incluido, m-encerramento | 7 (encerramento: 7/8) |

Ao implementar uma fase, abra as pranchetas dela no canvas (`#artboard-<id>`) e trate-as como referência de layout,
hierarquia e texto. Os componentes reais são as macros Basecoat do design system; onde a prancheta e a macro
divergirem, vale a macro.

## Histórico

- **10/12/2026 — rodada 1.** Canvas e protótipo publicados; 3 decisões abertas.
- **10/12/2026 — ajuste do repasse.** Pedido do usuário: o repasse deve selecionar a transação de saída e a de
  chegada, com sugestão automática. Nada é lançado no extrato. Nova prancheta f-repasse-pendente; RF-40/40a/42 e
  fase 8 reescritos.
- **10/12/2026 — direção aprovada.** Decisões 1–4 fechadas. Chaves do Maps vão para `Configuracoes de Localizacao`
  (não para `Configuracoes de Atividades`). Próximo: Fase 1.
- **10/12/2026 — revisão da fase 1 (PR #211).** O formulário do `/calendario` volta a ser simples; endereço, saída e
  retorno, coordenação, descrição e switches são editados só na página da atividade (o canvas a-form já mostrava o
  formulário sobre a página). O modal do calendário mostra endereço, distância e Maps/Waze. Raio de busca vai para
  `Configuracoes de Atividades`.
- **14/12/2026 — fase 8 (financeiro).** f-lista em `/financeiro/atividades` (abas Recebendo, A finalizar e
  Finalizadas); f-detalhe, f-repasse, f-repasse-pendente e f-finalizar entram na aba Pagamentos da atividade para
  o financeiro. O repasse liga duas transações do extrato (nada é lançado) e guarda o estado anterior delas para
  desfazer. A saída só entra marcada quando é a única de valor igual ao saldo; senão aparece como "Mais provável".
- **14/12/2026 — revisão da fase 8 (PR #220).** Pedido do usuário: o repasse pode passar do saldo a repassar (aporte).
  O diálogo avisa quanto o repassado fica acima do arrecadado e pede "Confirmo o repasse acima do saldo"; o fechamento
  ("Repassado a mais"), a lista ("R$ X a mais") e o cartão "A repassar" mostram o excedente em violeta, distinto do
  âmbar de "falta repassar". O valor do repasse continua sendo o da saída.
