# Design — Central de notificações e push

> Canvas aprovado em 22/12/2026: https://claude.ai/artifact/JCgCSrNsicEsujB3vcW1Ly
> (pranchetas 1–7; dados sintéticos).

## Pranchetas

1. **Computador — sino aberto**: painel de 408 px ancorado abaixo do sino, cabeçalho
   "Notificações · N não lidas" + "Marcar todas como lidas", banner de ativação do push (PR 2),
   10 itens, rodapé "Ver todas as notificações".
2. **Celular — sino aberto**: folha que sobe do pé da tela (topo a 44 px), alça, botão fechar
   de 44 px, mesmo conteúdo; rodapé com botão escuro de 48 px.
3. **Computador — `/notificacoes`**: título, atalho "Notificações no celular", abas
   Todas/Não lidas, filtro "Assunto", grupos HOJE/ONTEM/…, itens com selos por canal, "Ver
   mensagem do WhatsApp" (balão cinza), botão de ação à direita, "Carregar mais".
4. **Celular — `/notificacoes`**: itens em cartão com o botão de ação em largura total (44 px).
5. **Permissão** (PR 2): A convite com o mascote; B passo a passo do iPhone; C bloqueado.
6. **Preferências** (PR 2): cartão "Notificações no celular".
7. **No aparelho** (PR 2): como chega no Android e no iPhone; regra da tela bloqueada.

## Anatomia do item

| Parte | Não lida | Lida |
|---|---|---|
| Fundo | `#f7fafd` (escuro: tom do `--primary` a 8%) | `--card` |
| Título | 700 | 500 (painel) / 600 (página) |
| Ponto | `--primary`, 8 px | transparente |
| Botão de ação (página) | primário | contornado |
| Leitor de tela | "Não lida" | — |

Ícone da categoria num círculo de 36 px (painel) / 40 px (página), fundo claro e traço na cor
escura da mesma família:

| Categoria | Ícone Lucide | Fundo / traço |
|---|---|---|
| Financeiro | `wallet` | âmbar `#fef3c7` / `#92400e` |
| Registro | `id-card` | azul `#e0eefa` / `#1f6aa5` |
| Acessos | `key-round` | violeta `#ede9fe` / `#5b21b6` |
| Atividades | `tent` | verde `#dcfce7` / `#15803d` |
| Calendário | `calendar` | verde-azulado `#ccfbf1` / `#0f766e` |
| Sugestões | `lightbulb` | rosa `#fce7f3` / `#9d174d` |
| Festas | `party-popper` | laranja `#ffedd5` / `#9a3412` |
| Projetos | `folder-kanban` | ardósia `#eceff2` / `#334155` |
| Recepção | `hand-heart` | azul `#e0eefa` / `#1f6aa5` |
| Associados | `users` | ardósia `#eceff2` / `#334155` |
| Sistema | `bell` | ardósia `#eceff2` / `#334155` |

No tema escuro, fundo com a cor a 18% sobre o cartão e traço clareado (tokens em
`notificacoes.css`).

## Microcopy

- Painel: "Notificações", "N não lidas", "Marcar todas como lidas", "Ver todas as notificações".
- Vazio: "Nenhuma notificação por aqui" / "Quando o Gris mandar algo para você, aparece aqui."
- Vazio da aba Não lidas: "Você está em dia" / "Nenhuma notificação esperando por você."
- Erro: "Não foi possível carregar as notificações." + "Tentar de novo".
- Quando: "agora", "há N min", "há N h", "ontem, 19:40", "seg., 15/12", "15/12/2025".
- Canais: "WhatsApp", "Celular", "WhatsApp e celular"; selos "WhatsApp · na fila / enviada /
  entregue / lida / não enviada", "Celular · enviada / recebida".
- Banner (PR 2): "Ative as notificações neste aparelho e receba menos mensagens no WhatsApp."
  + "Ativar".
- Convite (PR 2): "Quer receber lembretes no celular?" / "Com as notificações ativas, você
  recebe menos mensagens no WhatsApp." / "Sem propaganda: só avisos do seu grupo." / "Avisos
  do dia a dia vêm só por aqui; o que é importante continua indo também pelo WhatsApp." /
  "Você desliga quando quiser em Preferências." / "Ativar notificações" · "Agora não".
  Ocupado: "Ativando…". Erro: "Não foi possível ativar agora. Confira a conexão e tente de novo."
  Sucesso (toast): "Pronto! As notificações estão ligadas neste aparelho."
- iPhone no Safari (PR 2): "Notificações no iPhone" + passos "Toque em Compartilhar na barra do
  Safari." / "Escolha Adicionar à Tela de Início." / "Abra o Gris pelo novo ícone e toque em
  Ativar notificações." + "Precisa do iOS 16.4 ou mais novo…" · "Entendi".
- Bloqueado (PR 2): "Notificações bloqueadas" + instruções só da plataforma do aparelho
  (Android, iPhone ou Computador) + "Enquanto isso, nada se perde…" · "Já liberei, verificar de
  novo" → "Ainda está bloqueado. Depois de liberar nas configurações, volte aqui."
- Preferências (PR 2): "Notificações no celular" / "Os avisos do Gris aparecem na tela do
  aparelho, mesmo com o app fechado." · "Este aparelho" + rótulo ("Android · Chrome", "iPhone ·
  app na Tela de Início") · interruptor · "Enviar um teste" · "Outros aparelhos com
  notificações" ("Ativado em 10/12 · último aviso ontem, 19:40" + "Remover") · os três níveis
  (Avisos informativos / Lembretes / Avisos essenciais) · "Para entregar as notificações, o
  Gris guarda um código do aparelho, sem telefone nem localização. Como o Gris trata seus
  dados" (abre: o que fica guardado, por quanto tempo, quem transporta, o que aparece na tela
  bloqueada, consentimento).
  Estados: sem suporte "Este navegador não recebe notificações. Os avisos continuam na central e
  o que é importante chega pelo WhatsApp." (interruptor desabilitado); iPhone no Safari "No
  iPhone, primeiro ponha o Gris na Tela de Início. Toque no interruptor para ver como.";
  bloqueado "As notificações estão bloqueadas neste aparelho. Toque no interruptor para ver
  como liberar."
  Toasts: "Teste enviado. O aviso deve aparecer em instantes." / "Calma! Espere um minuto para
  enviar outro teste." / "Aparelho removido. Ele não recebe mais as notificações do Gris." /
  "Notificações desligadas neste aparelho."
- Aviso no aparelho (PR 2): título e resumo da notificação; ícone do Gris; selo monocromático
  (`badge-96.png`) no Android; botões com o rótulo da ação (ou "Abrir") e "Marcar como lida"
  onde o sistema aceita ações.

## Evidências

Capturas do E2E em `docs/evidencias/central-de-notificacoes/` (dados sintéticos): 01–13 central
(PR 1); 14 banner; 15 convite (computador centralizado e folha no celular, claro e escuro);
16 iPhone; 17 bloqueado; 18 Preferências (computador e celular, claro e escuro); 19 aviso de
privacidade; 20 notificação de teste com "Celular · recebida"; 21 navegador sem suporte.
