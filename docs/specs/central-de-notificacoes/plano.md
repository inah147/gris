# Plano técnico — Central de notificações e push no PWA

> Spec: [spec.md](spec.md) · Mapeamento: [mapeamento.md](mapeamento.md) · Design: [design.md](design.md)

## 1. Visão geral

```
chamador (cobrança, recepção, acessos…)
   │  notificar(usuario, tipo, titulo=, resumo=, link=, whatsapp={…})
   ▼
gris/utils/notificacoes.py ──► Notificacao (central)            ◄── /api/method/gris.api.notificacoes.central.*
   │                         │                                     sino (web_sidebar_base) e /notificacoes
   │                         └► push (PR 2): gris/utils/push.py ──► serviço de push do navegador ──► /sw.js
   └► WhatsApp: gris.utils.whatsapp.enviar_texto/enviar_midia ──► Log de Mensagem (fila) ──► Evolution
```

- A criticidade vem do registro de tipos (`gris/utils/notificacoes_tipos.py`) e decide os canais.
- `Notificacao.log_whatsapp` ↔ `Log de Mensagem.notificacao` ligam a central ao estado real do
  WhatsApp (na fila, enviada, entregue, lida).
- O push é o PR 2; no PR 1 `notificar` já decide "push ou WhatsApp", mas sem aparelho
  confiável nenhum informativo deixa de sair pelo WhatsApp.
- No PR 2, o rollout é gradual: `habilitar_push` liga, e `push_somente_papeis` restringe a
  alguns papéis (vazio = todos). Sugestão: System Manager → voluntários → todos.

## 2. Modelo

| DocType | Para quê | Campos principais |
|---|---|---|
| `Notificacao` | uma notificação para um usuário | `usuario`, `tipo`, `categoria`, `criticidade`, `titulo`, `resumo`, `link`, `rotulo_acao`, `lida_em`, `referencia_doctype/name`, `log_whatsapp`, `push_status`, `push_enviado_em`, `push_recebido_em`, `token_recebimento`, `importada` |
| `Inscricao Push` (PR 2) | um aparelho que aceitou push | `usuario`, `endpoint`, `endpoint_hash` (único), `p256dh`, `auth` (Password), `dispositivo`, `plataforma`, `ativa`, `ultimo_contato_em`, `ultimo_sucesso_em`, `falhas_consecutivas`, `pushes_sem_recibo` |
| `Configuracoes de Notificacoes` | liga/desliga e chaves | `habilitar_central`, `habilitar_push`, `push_somente_papeis`, `vapid_*`, `retencao_meses`, `dias_inscricao_ociosa` |
| `Log de Mensagem` (alterado) | — | + `notificacao` |

Índice `(usuario, lida_em)` e `(usuario, creation)` em `Notificacao` (`on_doctype_update`).

## 3. Backend

### 3.1 Despacho — `gris/utils/notificacoes.py`

`notificar(usuario, tipo, *, titulo, resumo, link=None, rotulo_acao=None, referencia=None,
whatsapp=None)`:

1. Valida: tipo registrado; textos nos limites; `link` interno; destino do WhatsApp não é grupo;
   Essencial exige `whatsapp`.
2. Com `usuario` e central ligada: cria a `Notificacao` (na transação do chamador).
3. Decide os canais: Essencial → WhatsApp + push; Lembrete → push + WhatsApp (se veio);
   Informativa → push se `tem_aparelho_confiavel`, senão WhatsApp.
4. WhatsApp: chama `enviar_texto`/`enviar_midia` com `contexto["notificacao"] = name` e grava
   `log_whatsapp`.
5. Push (PR 2): se a pessoa tem aparelho ativo e o push está liberado para ela,
   `frappe.enqueue("gris.utils.push.entregar", queue="short", enqueue_after_commit=True)`.
   Num Informativo que foi só pelo push, o WhatsApp vai junto como `whatsapp_reserva`: o job o
   envia se nenhum aparelho aceitar. Sem aparelho ativo, a reserva sai na hora.

Devolve `Envio(notificacao, log_whatsapp, falha_da_midia)`.

### 3.2 Usuários — `gris/utils/notificacoes_usuarios.py`

- `usuario_do_associado(associado)`: User por `id_escoteiros`; senão pelo `email`; só User ativo.
- `usuario_do_responsavel(responsavel)`: User pelo `email`.
- `usuario_por_telefone(telefone)`: compara os últimos 11 dígitos com `User.mobile_no`,
  `Associado.telefone` (→ seu usuário) e `Responsavel.celular/telefone_secundario` (→ seu
  usuário). Devolve o User só se houver **um** dono.

### 3.3 APIs — `gris/api/notificacoes/central.py`

| Método | HTTP | O que faz |
|---|---|---|
| `listar(limite=10, antes_de=None, so_nao_lidas=0, categoria=None)` | GET | itens da pessoa, cursor por `creation` |
| `contar_nao_lidas()` | GET | inteiro |
| `marcar_lida(name)` | POST | só se for da pessoa |
| `marcar_todas_lidas()` | POST | idem |
| `mensagem_whatsapp(name)` | GET | `conteudo` do log ligado, só do dono |

Rota `/notificacoes/abrir/<name>` → `www/notificacoes/abrir.py`.
Hook `update_website_context` → `contexto_do_sino` (contagem inicial).

### 3.4 Push (PR 2) — `gris/utils/push.py`, `gris/api/notificacoes/push.py`, `gris/utils/service_worker.py`

- **Cifra e VAPID sem dependência nova** (`gris/utils/push.py`): `cifrar` implementa o
  `aes128gcm` do RFC 8291 (ECDH P-256 + HKDF + AES-128-GCM, registro único de 4096 bytes);
  `cabecalho_vapid` assina o JWT ES256 do RFC 8292 (`aud` = origem do endpoint, `exp` = 12 h,
  `sub` = `vapid_subject`). As chaves são geradas ao ligar o push, uma vez só; a privada fica em
  Password.
- **Envio** (`entregar`, no job): carga mínima (`id`, `titulo`, `resumo`,
  `url=/notificacoes/abrir/<id>`, `tag`, `acao`, `nao_lidas`, `recibo`, `aparelho`); TTL 72 h;
  `Urgency` alta para Essencial/Lembrete. Resultado por aparelho: 2xx → `ultimo_sucesso_em` e
  `pushes_sem_recibo += 1`; 404/410 → apaga; outro erro → `falhas_consecutivas += 1`, 5 →
  `ativa = 0`. `push_status` da notificação: Enviada, Falhou ou Sem aparelho.
- **Só serviços conhecidos**: `endpoint_valido` aceita `https`, porta 443, host igual ou
  subdomínio de `fcm.googleapis.com`, `android.googleapis.com`, `push.services.mozilla.com`,
  `push.apple.com`, `notify.windows.com`.
- `/sw.js` por `page_renderer` (o `StaticPage` do Frappe recusa `.js`), `Cache-Control: no-cache`
  e `Service-Worker-Allowed: /`. O registro antigo (`/assets/gris/js/`) é cancelado pelo
  `pwa-init.js`.
- Service worker reescrito: cache só de `/assets/` (rede primeiro); navegação só pela rede, com
  página offline embutida; `push` (sempre `showNotification`, `setAppBadge`, `postMessage` às
  abas, recibo), `notificationclick` (ação "Marcar como lida" no Android; foca a aba aberta ou
  abre uma), `pushsubscriptionchange` (reinscreve e chama `renovar`).
- APIs (`gris/api/notificacoes/push.py`):

| Método | HTTP | Acesso | O que faz |
|---|---|---|---|
| `estado()` | GET | logado | `{liberado, chave}` |
| `inscrever(endpoint, p256dh, auth, dispositivo, plataforma)` | POST | logado, 120/h por IP | grava ou transfere a inscrição; teto de 10 aparelhos |
| `ressincronizar(endpoint, p256dh, auth)` | POST | logado | confirma o aparelho; de outra pessoa → apaga e responde `existe: false` |
| `desinscrever(endpoint)` | POST | logado | apaga a inscrição da pessoa |
| `meus_aparelhos(endpoint_hash)` | GET | logado | lista sem endpoint; marca "este" |
| `remover_aparelho(name)` | POST | logado | só os da pessoa |
| `enviar_teste()` | POST | logado, 5/min | `notificar("sistema.teste")` |
| `recibo(t, i)` | GET | sem sessão, token | `Recebida`, zera `pushes_sem_recibo` do aparelho dono |
| `lida_pelo_aviso(t)` | GET | sem sessão, token | marca lida pelo botão do aviso |
| `renovar(anterior, auth_anterior, …)` | POST | sem sessão, segredo `auth` | troca a inscrição (`pushsubscriptionchange`) |

- Frontend: `gris/public/js/notificacoes_push.js` (carregado só para quem o push está
  liberado), `templates/includes/notificacoes_{permissao,banner,preferencias}.html`. O pedido
  de permissão é a primeira instrução do clique (Safari perde o gesto depois de um `await`).

### 3.5 Agendamentos e eventos

- Diário: `gris.utils.notificacoes.limpar_antigas` e `gris.utils.push.limpar_inscricoes_ociosas`
  (desativadas e sem contato há `dias_inscricao_ociosa`).
- `User.on_update` (desativado → `push.ao_atualizar_usuario`) e `User.on_trash`: limpeza.

## 4. Frontend

- `gris/templates/includes/notificacoes_sino.html`: botão do sino + painel (`<dialog>`).
- `gris/public/js/notificacoes_sino.js`: abrir/fechar, carregar, renderizar (DOM por
  `textContent`), marcar como lidas, contador vivo.
- `gris/public/css/notificacoes.css`: painel, folha do celular, itens, cores por categoria
  (claro/escuro).
- `gris/www/notificacoes/index.{html,py,js,css}`: página completa.
- PR 2: `gris/public/js/notificacoes_push.js` (convite, estados A/B/C, inscrição) e cartão em
  `www/preferencias`.

## 5. Tarefas

1. F0 — specs + AGENTS.md.
2. F1 — DocTypes, registro de tipos, despacho, resolvedores, limpeza, testes de unidade.
3. F2 — APIs, rota `abrir`, sino e painel, página, busca global, testes.
4. F4 — migrar os 23 envios ([mapeamento.md](mapeamento.md)) + patch de histórico.
5. Validação: unidade, lint/semgrep, E2E com capturas, evidências no PR.
6. PR 2 — push (F3).

## 6. Riscos

| Risco | Mitigação |
|---|---|
| Mensagem aparecer para a pessoa errada (telefone compartilhado) | `usuario_por_telefone` só com dono único; chamadores passam o usuário quando sabem quem é |
| Dublês de teste com assinatura fixa de `enviar_texto` | `notificar` repassa os mesmos argumentos; rodar as suítes de recepção, atividades e vencimento |
| Informativo sumir para quem não tem push | fallback para WhatsApp sem aparelho confiável; recibo detecta aparelho morto |
| Service worker na raiz cachear página logada | reescrita: só `/assets/` vai para o cache |
| iPhone sem 410 para inscrição morta | ressincronização a cada abertura + recibo + 3 sem recibo = não confiável |
| Endpoint forjado usado para o servidor chamar outro host (SSRF) | lista fechada de serviços de push, `https` e porta 443 |
| Aviso de uma pessoa aparecer no navegador de outra | logout desinscreve; ressincronização na hora quando muda a pessoa logada |
| Muita gente atrás do mesmo IP (Wi-Fi da sede, operadora) esbarrar no `rate_limit` | limites por IP folgados; o que protege recibo e "lida" é o token aleatório |

## 7. Como validar

```bash
# Unidade
bench --site dev.gris run-tests --module gris.tests.test_notificacoes
bench --site dev.gris run-tests --module gris.tests.test_notificacoes_push
# Suítes afetadas pela migração dos envios
bench --site dev.gris run-tests --module gris.tests.test_recepcao_mensagens   # e demais do mapeamento
# Lint
git add -A && pre-commit run --all-files
# E2E (capturas em docs/evidencias/central-de-notificacoes/)
./env/bin/python apps/gris/gris/tests/e2e/test_notificacoes.py --prints apps/gris/docs/evidencias/central-de-notificacoes
./env/bin/python apps/gris/gris/tests/e2e/test_notificacoes_push.py --prints apps/gris/docs/evidencias/central-de-notificacoes
```

O E2E do push liga o push na configuração e restaura no fim. O Chromium do Playwright roda em
perfil anônimo, onde o Push API recusa a inscrição: o roteiro simula só o `PushManager` (com as
chaves de um aparelho falso). O service worker de `/sw.js`, o servidor e a cifra são reais: o
job de entrega roda no processo do roteiro com um serviço de push falso, a carga é decifrada
com a chave do aparelho e entregue ao service worker por CDP (`ServiceWorker.deliverPushMessage`).
Nada sai para o Google nem para o WhatsApp.

### 7.1 Roteiro em aparelho real (depois do deploy, com `push_somente_papeis = System Manager`)

O push exige HTTPS: o dev.gris (http na porta 80 do contêiner) não alcança celular.

**Android (Chrome)**
1. Abrir o Gris no Chrome, sino › banner › "Ativar" › convite › "Ativar notificações" › Permitir.
2. Preferências: "Este aparelho · Android · Chrome" ligado. "Enviar um teste": o aviso aparece
   com o ícone do Gris e o selo monocromático na barra de status.
3. Fechar o Chrome (deslizar para fora). Pedir a alguém um teste por outro aparelho, ou disparar
   um aviso real: chega com o app fechado. Tocar abre `/notificacoes/abrir/<id>` e marca lida.
4. Botão "Marcar como lida" do aviso: o contador do sino cai sem abrir o Gris.
5. Instalar o app (Adicionar à tela inicial) e repetir 2–3; o rótulo vira "Android · app instalado".
6. Economia de bateria ligada: informativo pode atrasar (urgência normal); essencial chega.
7. Bloquear pelo cadeado: Preferências mostra o estado bloqueado e o passo a passo do Android.

**iPhone (iOS 16.4+)**
1. Safari: sino › banner › "Ativar" mostra o passo a passo da Tela de Início (sem pedir nada).
2. Compartilhar › Adicionar à Tela de Início › abrir pelo ícone › "Ativar notificações" › Permitir.
3. "Enviar um teste" com o app fechado; o ícone ganha o número de não lidas.
4. Apagar o ícone do Gris. Mandar 3 avisos informativos: o aparelho deixa de ser confiável
   (`pushes_sem_recibo` ≥ 3) e o próximo informativo sai pelo WhatsApp.

**Os dois**
- Desconectar: o aparelho some de "Outros aparelhos" em outro login da mesma pessoa.
- Outra pessoa entrar no mesmo navegador: a inscrição da anterior some na primeira página.

## 8. Matriz de validação

| CA | Teste de unidade | E2E (Playwright) / manual |
|---|---|---|
| CA-01.1/2 | `test_contexto_do_sino_*` | sino visível em 1280 e 390; selo 3 e "9+" |
| CA-01.3 | `test_guest_*` | página pública sem sino |
| CA-02.1/2/3 | `test_listar_*` | painel ancorado (1280) e folha (390); 10 itens; anatomia do item |
| CA-02.4 | — | `Esc` fecha e o foco volta ao sino; ordem de `Tab` |
| CA-02.5 | — | esqueleto; vazio com mascote; erro (rota falhando) com "Tentar de novo" |
| CA-02.6 | `test_marcar_todas_*` | contador zera sem recarregar |
| CA-02.7 | — | rodapé leva a `/notificacoes` |
| CA-03.1/2/3 | `test_abrir_*` | clicar no item marca lida e navega |
| CA-04.x | `test_listar_paginacao`, `test_mensagem_whatsapp_*` | abas, filtro, grupos, selos, mensagem do WhatsApp, "Carregar mais", vazio |
| CA-04.8 | `test_busca_global_*` | — |
| CA-05.1 | — | contador muda após `notificar` sem recarregar (visibilitychange) |
| CA-06.1..7 | `TestNotificar` (`gris/tests/test_notificacoes.py`) e os testes de cada módulo migrado (cobrança, atividades, vencimento, recepção, acessos, sugestões, projetos, festas) | fluxo ponta a ponta: job → sino |
| CA-06.8 | `TestAgrupar` | — |
| CA-06.9 | `TestMidiaComReserva`, `test_convite_whatsapp` (festas) | — |
| CA-06.10 | `test_conclusao_entra_na_central_mesmo_sem_whatsapp`, `TestAvisosDosModulos` | — |
| CA-07.x | `TestBackfillDoLog` | — |
| CA-08.1/2/6/8 | — | `banner_e_convite`, `agora_nao` (permissão só no clique; texto do WhatsApp; 30 dias; foco/Esc; centralizado; folha e 44 px) |
| CA-08.3 | — | `iphone` (UA de iPhone sem Push API) |
| CA-08.4 | — | `bloqueado` (Android e computador, "verificar de novo") |
| CA-08.5 | — | `sem_suporte` |
| CA-08.7 | `test_liberacao_gradual_por_papel`, `test_desligado_nao_libera`, `test_pagina_leva_chave_e_marca_da_pessoa_sem_o_email` | — |
| CA-09.1/3 | `TestCifra`, `TestVapid`, `test_aceito_grava_enviada_e_carga_minima`, `test_informativa_sai_com_urgencia_normal` | `ativar_testar_desligar`: carga decifrada, `aes128gcm`, VAPID, urgência |
| CA-09.2/6/8 | — | `ativar_testar_desligar`: aviso mostrado pelo SW com `url` da rota de abertura; contador do sino sem recarregar; roteiro 7.1 (toque no aviso) |
| CA-09.4 | `test_410_apaga_o_aparelho`, `test_cinco_falhas_desativam` | — |
| CA-09.5/10 | `TestServiceWorkerChama`, `TestNotificarComPush` (confiável) | recibo grava `Recebida` e zera `pushes_sem_recibo`; selo "Celular · recebida" |
| CA-09.7 | — | roteiro 7.1 (iPhone) |
| CA-09.9 | `test_so_os_servicos_conhecidos`, `test_recusa_servico_desconhecido_e_chave_quebrada` | — |
| CA-09.11 | `test_whatsapp_de_reserva_quando_nenhum_aparelho_aceita`, `test_reserva_nao_sai_se_o_push_foi_aceito` | — |
| CA-09.12 | `test_renovar_exige_o_segredo_da_inscricao_antiga` | — |
| CA-10.1/2/6 | `TestApiDeAparelhos` | `ativar_testar_desligar`: outros aparelhos, "Remover", desligar e religar, teste ponta a ponta |
| CA-10.3/5 | `test_ressincronizar*`, `test_mesmo_navegador_passa_para_quem_ativou` | `sair`; `ativar_testar_desligar` (outra pessoa no mesmo navegador) |
| CA-10.4 | `test_teto_de_aparelhos` | — |
| CA-11.x | `test_limpeza_*`, `TestLimpezaDeAparelhos` | — |
| CA-S1..S6 | `test_outro_usuario_*`, `test_link_externo_*` | nome com `<img onerror>` aparece como texto |
| CA-L1..L6 | `test_tipos_*` (limites e criticidade), revisão dos textos do mapeamento | textos do convite e de Preferências; aviso de privacidade (60 dias, operadores, tela bloqueada) |
| CA-L7 | `test_serve_sw_js_sem_cache` | revisão do `service-worker.js` (só `/assets/` no cache) |
| CA-L8 | `test_pagina_leva_chave_e_marca_da_pessoa_sem_o_email`, `test_meus_aparelhos_marca_este_e_nao_mostra_os_de_outros` | — |
| CA-P1/P2 | `test_listar_paginacao` | — |
| CA-D1..D3 | — | capturas claro/escuro, sem rolagem lateral em 390, alvos ≥ 44 px |
