# Spec — Central de notificações e push no PWA

> Status: em implementação · PR 1 (central): `feat/central-de-notificacoes` · PR 2 (push): `feat/push-pwa`
> · Plano técnico: [plano.md](plano.md) · Mapeamento dos envios: [mapeamento.md](mapeamento.md)
> · Design: [design.md](design.md)

## 1. Problema

O Gris fala com as pessoas quase só pelo WhatsApp, e nada no portal mostra o que cada uma
recebeu. Quem apaga a conversa, troca de celular ou não viu a mensagem não tem onde conferir o
link da contribuição, o aviso de vencimento ou o pedido de acesso que foi aprovado.

O WhatsApp também é um canal frágil: o número do Gris foi desvinculado duas vezes por volume
(24/10 e 01/12/2026). Todo aviso que não precisa ir pelo WhatsApp é risco a menos.

## 2. Objetivo

1. **Central de notificações**: um sino na topbar com as últimas 10 notificações da pessoa e
   uma página com todas. Cada notificação diz o que aconteceu, por onde chegou (WhatsApp,
   celular ou os dois) e, quando houver, leva à página onde a pessoa resolve o assunto.
2. **Notificações push no PWA**: a pessoa autoriza, recebe avisos no aparelho mesmo com o Gris
   fechado e desliga quando quiser. Como pode ser desligado, o push nunca é o único canal de
   algo essencial; é o canal preferido do que é só informativo.

## 3. Escopo

### Dentro

- Toda mensagem **pessoal** que o Gris manda hoje pelo WhatsApp (23 avisos, ver
  [mapeamento.md](mapeamento.md)) passa a gerar uma notificação na central de quem tem login.
- Push no navegador e no PWA instalado: Android, computador (Chrome, Edge, Firefox, Safari) e
  iPhone/iPad com o Gris na Tela de Início (iOS 16.4+).
- Histórico: as mensagens pessoais já registradas no `Log de Mensagem` (desde 09/09/2026)
  entram na central quando o dono é identificável sem ambiguidade.
- Preferências: ligar e desligar o push por aparelho, enviar um teste, ver e remover aparelhos.

### Fora (desta versão)

- Mensagens para **grupos** de WhatsApp (recepção, chefes, diretoria, financeiro, tecnologia,
  desenvolvimento): não são pessoais e nunca entram na central.
- **E-mails** (convites de avaliação, manifestação de interesse, backup, monitor do WhatsApp).
  O despacho (`notificar`) aceita estender para e-mail depois.
- Escolha de canal por assunto ("quero só financeiro no push"). Nesta versão a escolha é
  por aparelho: ligado ou desligado.
- Notificações no Desk (`/app`): o Desk continua com o sino nativo do Frappe, que é outra
  coisa (`Notification Log`).
- Push de campanha, propaganda ou captação.

## 4. Níveis de criticidade

A criticidade é do **tipo** de notificação (registro em `gris/utils/notificacoes_tipos.py`), não
de quem chama. Ela decide os canais:

| Criticidade | Exemplo | WhatsApp | Push |
|---|---|---|---|
| **Essencial** | cobrança, pagamento de atividade, vencimento do registro, convite/ingresso, instruções da recepção | sempre (obrigatório) | reforço, se a pessoa tiver aparelho |
| **Lembrete** | visita, dados pendentes, aprovação aguardando, avaliação | quando o chamador manda | sempre que houver aparelho |
| **Informativa** | calendário mudou, sugestão concluída, acesso liberado, projeto aprovado | só de reserva, para quem não tem aparelho confiável | canal preferido |

## 5. Requisitos funcionais

Cada requisito tem critérios de aceite (CA) verificáveis. A coluna "Validação" do
[plano](plano.md#8-matriz-de-validação) diz qual teste prova cada CA.

### RF-01 — Sino na topbar

- **CA-01.1** Com sessão autenticada, toda página que estende `web_sidebar_base.html` mostra o
  sino entre Tarefas e Assistente, em computador e no celular.
- **CA-01.2** Com notificações não lidas, o sino mostra a contagem (até "9+"); sem não lidas,
  nenhum selo. O `aria-label` diz "Notificações, N não lidas" (ou "Notificações").
- **CA-01.3** Visitante (Guest) não vê o sino, e as APIs da central respondem 403.

### RF-02 — Painel do sino

- **CA-02.1** Clicar no sino abre o painel: no computador, ancorado abaixo do sino (408 px);
  abaixo de 768 px, uma folha que sobe do pé da tela, com fundo escurecido.
- **CA-02.2** O painel lista as **10 notificações mais recentes** da pessoa, da mais nova para
  a mais antiga.
- **CA-02.3** Cada item mostra: ícone da categoria em círculo colorido, título (negrito se não
  lida), resumo em até 2 linhas, "quando · canais" (ex.: "há 2 h · WhatsApp e celular"), o
  rótulo da ação (se houver) e um ponto azul se não lida.
- **CA-02.4** `Esc`, o botão fechar (celular) ou um clique fora fecham o painel; o foco volta ao
  sino. A ordem de `Tab` percorre cabeçalho, banner, itens e rodapé.
- **CA-02.5** Enquanto carrega, aparece um esqueleto; sem notificações, o estado vazio com o
  mascote `gris-sad`; se a consulta falhar, um aviso com "Tentar de novo".
- **CA-02.6** "Marcar todas como lidas" zera o contador e tira o negrito e os pontos sem
  recarregar a página.
- **CA-02.7** O rodapé "Ver todas as notificações" leva a `/notificacoes`.

### RF-03 — Abrir uma notificação

- **CA-03.1** Clicar num item (no painel, na página ou no push) vai para
  `/notificacoes/abrir/<id>`, que marca a notificação como lida e redireciona para o `link`
  dela, ou para `/notificacoes` quando não há link.
- **CA-03.2** Notificação de outra pessoa (ou inexistente) responde 404, sem revelar que existe.
- **CA-03.3** O redirecionamento só aceita caminho interno (começa com `/`, não com `//`, sem
  esquema). Um `link` fora disso leva a `/notificacoes`.

### RF-04 — Página `/notificacoes`

- **CA-04.1** Título "Notificações" e a linha "Tudo o que o Gris mandou para você, pelo WhatsApp
  ou no celular."; atalho "Notificações no celular" para `/preferencias#notificacoes`.
- **CA-04.2** Abas "Todas" e "Não lidas (N)"; filtro "Assunto" pelas categorias que a pessoa
  tem; "Marcar todas como lidas".
- **CA-04.3** Notificações agrupadas em Hoje, Ontem, Esta semana e Anteriores.
- **CA-04.4** Cada item mostra selos por canal com o estado: "WhatsApp · na fila / enviada /
  entregue / lida / não enviada" e "Celular · enviada / recebida".
- **CA-04.5** Quando houve WhatsApp, "Ver mensagem do WhatsApp" mostra o texto enviado, só para o
  dono.
- **CA-04.6** Com ação, um botão com o rótulo (ex.: "Pagar contribuição"); primário se não
  lida, contornado se lida.
- **CA-04.7** 20 por vez, com "Carregar mais"; aba "Não lidas" vazia mostra o mascote e "Você
  está em dia".
- **CA-04.8** A rota entra na busca global ("notificações", "avisos", "mensagens").

### RF-05 — Contador vivo

- **CA-05.1** Com a aba visível, o contador é atualizado a cada 60 s e ao voltar para a aba
  (`visibilitychange`), sem recarregar a página.
- **CA-05.2** (PR 2) Push recebido com o Gris aberto atualiza o contador na hora.

### RF-06 — Despacho único

- **CA-06.1** Toda mensagem pessoal sai por `gris.utils.notificacoes.notificar`; ela cria a
  `Notificacao` (quando há usuário) e enfileira os canais conforme a criticidade (seção 4).
- **CA-06.2** Destino de grupo (`@g.us`) é recusado com erro: grupo nunca vira notificação.
- **CA-06.3** Tipo **Essencial** sem WhatsApp é recusado com erro.
- **CA-06.4** Tipo **Informativo**: com aparelho confiável, só push; sem, só WhatsApp. Se o push
  falhar, sai o WhatsApp de reserva.
- **CA-06.5** Sem usuário (convidado externo, responsável sem login), sai só o WhatsApp, como
  hoje, e nada entra na central.
- **CA-06.6** A linha do `Log de Mensagem` aponta para a notificação (`notificacao`), e a
  notificação para o log (`log_whatsapp`).
- **CA-06.7** Título até 80 caracteres, resumo até 200, rótulo da ação até 30; `link` só
  interno.
- **CA-06.8** Aviso que chega em rajada ou se repete (edição em lote do calendário, lembrete
  diário de aprovação de projeto) junta-se à notificação **não lida** do mesmo tipo dentro de
  uma janela (1 hora, ou a do chamador; opcionalmente só da mesma referência): ela ganha o
  título/resumo de grupo ("{n} atividades mudaram"), conta os avisos juntados e sobe para o
  topo. Lida ou fora da janela, nasce outra.
- **CA-06.9** Mídia (o convite em PDF) com texto de reserva: se a mídia der erro, sai o texto
  na mesma notificação. Integração desligada, número sem WhatsApp ou instância caída não
  tentam o texto.
- **CA-06.10** Quem tem login recebe na central mesmo sem telefone (aprovador de acesso ou de
  projeto, comentário de sugestão): o aviso deixa de se perder.

### RF-07 — Histórico importado

- **CA-07.1** Linhas pessoais do `Log de Mensagem` com assunto conhecido e **um único** usuário
  dono do telefone viram notificações `importada = 1`, já lidas, com a data da mensagem e sem
  link (os links antigos levavam token). Para o destinatário "Associado", o login do próprio
  associado desempata quando o telefone não resolve.
- **CA-07.2** Linhas de grupo, sem assunto, com telefone de mais de um usuário ou de ninguém
  ficam de fora. O patch é idempotente e registra quantas entraram e quantas ficaram de fora.

### RF-08 — Pedir permissão de push (PR 2)

- **CA-08.1** O pedido do sistema (`Notification.requestPermission`) só acontece dentro do
  clique em "Ativar notificações", nunca ao carregar a página.
- **CA-08.2** Antes do pedido do sistema, o convite do Gris explica o que chega, que não há
  propaganda, que dá para desligar e que **ativar reduz as mensagens no WhatsApp**.
- **CA-08.3** iPhone/iPad no Safari, fora da Tela de Início: no lugar do convite, o passo a
  passo para adicionar à Tela de Início (Compartilhar › Adicionar à Tela de Início › abrir pelo
  ícone).
- **CA-08.4** Permissão bloqueada (`denied`): explica como liberar no Android e no iPhone, com
  "Já liberei, verificar de novo"; o Gris nunca pede de novo por conta própria.
- **CA-08.5** Navegador sem suporte: nenhum banner nem convite; em Preferências o interruptor
  fica desabilitado, com a explicação de que o importante continua chegando pelo WhatsApp.
- **CA-08.6** "Agora não" (ou o X do banner) esconde o banner por 30 dias naquele aparelho.
- **CA-08.7** O convite e o banner só existem para quem o push está liberado
  (`habilitar_push` e, se preenchido, um dos papéis de `push_somente_papeis`: rollout gradual).
- **CA-08.8** Convite no computador: caixa centralizada; no celular: folha de baixo para cima,
  alvos ≥ 44 px. Foco no botão principal ao abrir; `Esc` fecha e devolve o foco a quem abriu.

### RF-09 — Enviar push (PR 2)

- **CA-09.1** A carga leva só `id`, título, resumo, `url = /notificacoes/abrir/<id>`, `tag` e a
  contagem de não lidas. Nunca o `link` real (que pode ter token) nem dado sensível.
- **CA-09.2** Toda mensagem recebida mostra uma notificação (sem push silencioso).
- **CA-09.3** Urgência alta para Essencial e Lembrete, normal para Informativa; validade de 72 h.
- **CA-09.4** Resposta 404/410 desativa a inscrição; 5 falhas seguidas também.
- **CA-09.5** O aparelho confirma o recebimento (`push_recebido_em`); 3 pushes seguidos sem
  confirmação tiram o aparelho de "confiável" (vale para o iPhone que apagou o ícone).
- **CA-09.6** Tocar na notificação abre o Gris em `/notificacoes/abrir/<id>`, reaproveitando uma
  janela aberta.
- **CA-09.7** O ícone do app mostra a contagem de não lidas onde o sistema permite.
- **CA-09.8** Com a aba aberta, o contador do sino acompanha o push sem recarregar
  (`postMessage` do service worker).
- **CA-09.9** O servidor só envia para serviços de push conhecidos (FCM, Mozilla, Apple,
  Microsoft), por `https` na porta 443: um endpoint forjado não vira requisição para outro
  lugar (SSRF).
- **CA-09.10** O recibo e o "Marcar como lida" do aviso chegam sem sessão (o service worker não
  tem cookie nem CSRF) e só valem com o token aleatório da notificação (24 bytes).
- **CA-09.11** Informativa sem nenhum aparelho que aceite o push (todos 404/410/erro) sai pelo
  WhatsApp de reserva, se o chamador mandou um.
- **CA-09.12** Quando o navegador troca a inscrição sozinho (`pushsubscriptionchange`), o
  service worker reinscreve e o servidor só aceita a troca com o segredo `auth` da inscrição
  antiga.

### RF-10 — Aparelhos e preferências (PR 2)

- **CA-10.1** Em Preferências, o cartão "Notificações no celular" mostra este aparelho com
  interruptor, "Enviar um teste" e os outros aparelhos com "Remover".
- **CA-10.2** Desligar ou remover apaga a inscrição no servidor e no navegador.
- **CA-10.3** "Desconectar" desinscreve o aparelho antes de sair. Outra pessoa que entrar no
  mesmo navegador (mesmo sem a anterior ter saído) apaga a inscrição da anterior na primeira
  página aberta; se ativar, a inscrição passa a ser dela.
- **CA-10.4** No máximo 10 aparelhos por pessoa (o mais antigo sai); o teste, 5 por minuto.
- **CA-10.5** A cada abertura (no máximo a cada 6 h por pessoa), o aparelho confirma ao servidor
  que a inscrição continua valendo; aparelho removido em outro lugar desliga ali também.
- **CA-10.6** "Enviar um teste" chega como notificação comum, entra na central e confirma o
  recebimento.

### RF-11 — Retenção e limpeza

- **CA-11.1** Notificações com mais de 12 meses (configurável) são apagadas diariamente.
- **CA-11.2** (PR 2) Inscrição sem contato há 60 dias é apagada.
- **CA-11.3** User desativado perde as inscrições; User apagado perde notificações e inscrições.

## 6. Requisitos não funcionais

### RNF-01 — Autorização

- **CA-S1** Toda API da central filtra por `usuario = frappe.session.user`; ninguém lê, marca ou
  remove o que é de outra pessoa, nem com o `name` em mãos.
- **CA-S2** APIs com `methods` explícitos e parâmetros tipados; Guest recebe 403.
- **CA-S3** `Notificacao` e `Inscricao Push` não têm permissão de portal; no Desk, só System
  Manager lê.
- **CA-S4** Chave VAPID privada em campo Password; nunca sai do servidor.
- **CA-S5** Texto do servidor entra no DOM por `textContent`; no Jinja, com `| e`.
- **CA-S6** `rate_limit` em inscrever e no teste.

### RNF-02 — LGPD

- **CA-L1** Base legal: o WhatsApp essencial segue como hoje (relação associativa); o push é por
  **consentimento** explícito, por aparelho, revogável a qualquer momento (art. 8º §5).
- **CA-L2** Minimização: a inscrição guarda endpoint, chaves e um rótulo do aparelho ("Android ·
  Chrome"); sem IP, sem user agent bruto, sem localização.
- **CA-L3** Texto de push é lido na tela bloqueada: sem valores, CPF, dado de saúde ou nome
  completo de criança.
- **CA-L4** Transparência: o convite e o cartão de Preferências dizem o que é guardado, por
  quanto tempo e que Google, Apple ou Mozilla transportam a mensagem cifrada (RFC 8291;
  transferência internacional, art. 33).
- **CA-L5** Retenção conforme RF-11; acesso do titular (art. 18) pela própria central.
- **CA-L6** Adolescentes com login recebem só avisos do grupo, nunca propaganda (art. 14).
- **CA-L7** O service worker, agora na raiz, não guarda página logada no aparelho: só `/assets/`
  vai para o cache; navegação vai sempre à rede, com uma página offline estática.
- **CA-L8** A página leva ao navegador só a chave pública VAPID e uma marca (hash) de quem está
  logado, nunca o e-mail; o `localStorage` guarda só essa marca e datas.

### RNF-03 — Desempenho

- **CA-P1** O contador do sino custa uma consulta indexada (`usuario, lida_em`) por página.
- **CA-P2** Listagem paginada por cursor (`creation`), sem `OFFSET` crescente; nada de
  `frappe.cache`.
- **CA-P3** O push sai em job (`queue="short"`, depois do commit); nenhum envio no caminho da
  requisição.

### RNF-04 — Design system, marca e acessibilidade

- **CA-D1** Basecoat e tokens do `theme-gris.css`; Bricolage nos títulos, Figtree no texto;
  tema claro e escuro.
- **CA-D2** Sem rolagem horizontal em 390 px; alvos de toque ≥ 44 px no celular.
- **CA-D3** Contraste AA nos selos e textos; o estado "não lida" não depende só de cor (negrito
  + ponto + texto para leitor de tela).

## 7. Decisões

- **22/12/2026** — Informativos: push para quem tem aparelho confiável; quem não tem continua
  recebendo pelo WhatsApp (decisão do dono do produto). Reduz o volume de WhatsApp sem perder
  ninguém.
- **22/12/2026** — Histórico: importar só o que tem dono identificável, já como lido.
- **22/12/2026** — Design aprovado no canvas, com o ajuste "ativar reduz as mensagens no
  WhatsApp" no convite e no banner.
- **Modelo próprio, não o `Notification Log` do Frappe**: o nativo aparece no sino do Desk,
  manda e-mail conforme as configurações de cada usuário e aponta para documento, não para
  rota do portal.
- **Web Push com VAPID próprio, não o relay do Frappe Cloud** (`frappe.push_notification`): não
  depende de conta externa e cobre iPhone.
- **22/12/2026 — Sem `pywebpush`**: a cifra (RFC 8291, `aes128gcm`) e a assinatura VAPID
  (RFC 8292, JWT ES256) estão em `gris/utils/push.py` com `cryptography` e `PyJWT`, que o Frappe
  já instala. As versões recentes do `pywebpush` puxam `aiohttp` e podem brigar com o pin de
  `cryptography` do Frappe; o código próprio é curto e o teste confere byte a byte com o vetor
  do Apêndice A do RFC 8291.
- **22/12/2026 — Aparelho "confiável" com recibo**: o iPhone pode responder 201 para inscrição
  morta (ícone apagado). Por isso, além de 404/410, cada push aceito soma um em
  `pushes_sem_recibo` e o recibo zera; com 3 sem recibo ou 30 dias sem contato, informativos
  voltam ao WhatsApp.
- **22/12/2026 — Ressincronização por pessoa**: o intervalo de 6 h da ressincronização fica
  guardado com a marca de quem está logado; trocar de pessoa no mesmo navegador ressincroniza
  na hora (o E2E pegou o caso: sem isso, a inscrição da anterior valia por até 6 h).
