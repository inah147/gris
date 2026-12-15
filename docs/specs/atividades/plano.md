# Plano técnico — Atividades do calendário

> Spec: [spec.md](spec.md) · Design: [design.md](design.md) · Fases: [fases/](fases/)

## 1. Ponto de partida

| Peça | Hoje | Depois |
|---|---|---|
| `Calendario` | `id`, `atividade`, `inicio`/`termino`, `local` (Data 140), `nivel`, `sem_atividade`, `abertura_geral`, `todo_o_grupo`, `secoes` | Ganha descrição, coordenadores, endereço estruturado, local de atividade, ponto de encontro e o cache da rota a partir da sede |
| `api/calendario/atividades.py` | `serializar`, `_aplicar`, `salvar_atividade(previa)`, `pode_ver/pode_editar` | `serializar`/`_aplicar` com os campos novos; `pode_editar` aceita o coordenador nos endpoints da página |
| `/calendario` | Detalhe em modal | O modal ganha "Abrir página da atividade", endereço, distância e os botões Maps e Waze. O form do calendário não muda: os campos novos são editados na página (RF-04b) |
| `Definicao da UEL` | rua, número, bairro, cep | Ganha cidade, UF, latitude e longitude (geocodificados uma vez) |
| Maps | Não existe | `gris/utils/google_maps.py` + proxies whitelisted |
| `Cobranca Infinitepay.finalidade` | Avulsa, Contribuição Mensal | + Atividade, com o Link `participante_atividade` |
| `doc_events["Cobranca Infinitepay"]["on_update"]` | Festa e contribuição | + `gris.api.atividades.cobranca.on_cobranca_atualizada` |
| `Log de Mensagem.destinatario_tipo` | Sem opção do financeiro | + "Grupo do financeiro", "Participante de atividade" |
| `DOCTYPES_COM_SELECT_DE_GRUPO` | Recepcao, Desenvolvimento, Acessos, Associados, Assembleias | + `Configuracoes de Atividades` |
| `SIDEBAR_STRUCTURE["Calendário"]` | Sem filhos | Filhos: Calendário, Atividades, Ofícios e Locais |
| Hub financeiro e hub do responsável | — | Cards "Pagamentos de atividades" e "Atividades" |

## 2. Decisões técnicas

| Tema | Decisão |
|---|---|
| Pacote | Backend novo em `gris/api/atividades/`: `permissoes.py`, `pagina.py` (contexto e serialização), `participantes.py`, `seguranca.py`, `oficios.py`, `cobranca.py`, `pagamento_publico.py`, `mensagens.py`, `financeiro.py`, `locais.py` e `visitas.py`. As funções puras ficam separadas das que tocam banco, para teste |
| Permissão | `permissoes.py`: `papeis_do_usuario()`, `eh_coordenador(atividade, user)` (Associado do usuário via `acessos/permissoes.associado_do_usuario` ∈ `coordenadores`), `pode_ver_atividade`, `pode_gerir_atividade`, `eh_gestor_financeiro`, `pode_ver_pagamentos`, e `exigir_*` que levantam `frappe.PermissionError`. As gravações do coordenador sem papel de DocType usam `ignore_permissions=True` **depois** de `exigir_gerir` (justificativa no código) |
| Rotas | `website_route_rules`: `/calendario/atividades/<id>` → `calendario/atividade`; `/calendario/locais/<nome>` → `calendario/local`; `/calendario/locais/<nome>/visita` → `calendario/visita`; `/atividade/pagar/<token>` → `atividade_pagar`. Os prefixos `atividade` e `calendario` entram em `gris_route_prefixes` (`templates/base.html`) |
| Página da atividade | Um template só (`www/calendario/atividade.html`), com abas Basecoat selecionadas à mão na carga (memória). O contexto traz `pode_gerir`, `eh_financeiro` e `abas_visiveis`. As abas pesadas (participantes, segurança) carregam por `fetch` ao serem abertas, e a primeira é renderizada no servidor |
| Maps — servidor | `google_maps.py` com `requests` (timeout 8 s): `autocompletar(texto, sessao, origem)` → Places API (New) `places:autocomplete`; `detalhar(place_id, sessao)` → `places/{id}` com field mask `id,formattedAddress,location,addressComponents,displayName`; `geocodificar(endereco)`; `rota(origem, destino)` → Routes `computeRoutes` (`distanceMeters,duration`); `rotas_para_varios(origem, destinos)` → `computeRouteMatrix`; `proximos(lat, lng, tipo, raio)` → `searchNearby` (`hospital`, `fire_station`, `police`) e `searchText` ("UBS", "UPA 24h") com `locationRestriction`, field mask `places.id,places.displayName,places.formattedAddress,places.nationalPhoneNumber,places.location`. Cada função devolve `{"ok": False, "erro": "..."}` em vez de levantar |
| Maps — navegador | Só o Maps Embed (`/maps/embed/v1/place` e `/directions`, gratuito), com chave de navegador restrita por referrer, em campo separado do Single. Nenhuma chave de servidor vai ao HTML |
| Proxy | `api/atividades/mapas.py`: `sugerir_enderecos(texto, sessao)` e `detalhar_endereco(place_id, sessao)`, com `@frappe.whitelist(methods=["GET"])`, `@rate_limit(limit=60, seconds=60)`, type hints (semgrep) e `exigir` de papel do calendário ou de coordenador |
| Rota a partir da sede | Calculada no `on_update` do Calendario quando lat/lng mudam (`frappe.enqueue(..., enqueue_after_commit=True)`), gravada por `db.set_value` (não dispara o hook de novo) |
| Participantes | DocType não filho (volume e status por linha). Índice único (`atividade`, `tipo_pessoa`, `pessoa`) por `unique` em um campo `chave` = `f"{tipo}:{pessoa}"` + `atividade`, validado no controller. A geração é uma função pura `participantes_esperados(secoes, associados, vinculos, config)` → lista, e `aplicar(existentes, esperados)` → inserções. Uma consulta por fonte |
| Normalização de seção | `utils/chefes.normalizar_texto` nos dois lados (`Associado.secao` e `Calendario Secao.secao`) |
| Menor e destinatário | `eh_menor(associado, data_inicio)` e `resolver_destinatario` de `api/associados_vencimento_notificacoes.py`. A função `destinatario_do_participante(p)` devolve `("Responsavel", name)` ou `("Associado", name)` |
| Token | `Token de Pagamento de Atividade` (`destinatario_tipo`, `destinatario`, `token` com unique e `secrets.token_urlsafe(24)`, `criado_em`). Um token por destinatário, reaproveitado entre atividades, como em `contribuicao_token.py` |
| Cobrança | `cobranca.emitir_para_participante(participante)`: valida o status, reaproveita a pendente com o mesmo valor e marca como `Substituída` a de valor diferente. `insert` de `Cobranca Infinitepay` com `finalidade="Atividade"`, `participante_atividade`, `associado` (se houver), item `descricao="{atividade} - {nome}"`, `quantidade=1`, `preco=valor_final`, `redirect_url` da página de origem e cliente pelo destinatário. O `order_nsu` é `AT-{participante}-{YYYYmmddHHMMSS}` |
| Confirmação | `on_cobranca_atualizada(doc, method)`: ignora se `finalidade != "Atividade"`. Com `status_mudou_para(doc, "Pago")` → `db.set_value` no participante (`status_pagamento`, `pago_em`), recalcula os totais por consulta agregada (`SUM`) e grava no `Financeiro da Atividade` com `db.set_value` (memória: nunca `doc.save` do pai com cópia velha). Enfileira `lancar_credito(cobranca)` |
| Extrato | `lancar_credito` imita `cobranca_contribuicao.lancar_baixa`: `criar_transacao_de_sistema` com id `COBIP-{cobranca}`, Crédito, a carteira de `Configuracoes de Atividades.carteira_recebimento`, a categoria configurada e `nome_atividade`. O repasse **não cria transação**: vincula a saída (Débito na carteira de recebimento) e a chegada (Crédito no destino) já importadas, marcando as duas com `repasse_entre_contas=1`, `nome_atividade` e `transacao_revisada=1`. Os valores anteriores desses campos ficam guardados na linha do repasse para o "Desfazer". Sugestão do par em `financeiro.sugerir_saidas` / `sugerir_chegadas` (regras em RF-40a), no molde de `conciliacao.py` (`_similaridade`, `TOLERANCIA_VALOR`) |
| Janela e mensagens | Job `hourly` `api/atividades/mensagens.processar_janelas()`: seleciona Agendado com `inicio_pagamento <= agora` e Recebendo com `limite_vendas <= agora`, e trata cada um com `frappe.db.savepoint`. Os carimbos `abertura_avisada_em` e `encerramento_avisado_em` garantem idempotência. O agrupamento por destinatário é uma função pura `mensagens_de_abertura(participantes)` → `[{destinatario, telefone, jovens:[...], link}]`. O envio usa `enviar_texto(..., contexto={assunto, destinatario_tipo, destinatario_nome, associado}, chave_agrupamento=f"atividade-abertura:{atividade}:{destinatario}")` |
| Grupo do financeiro | `Configuracoes de Atividades.grupo_financeiro_whatsapp` (Select com `listar_grupos_whatsapp_para_select`), lido com `get_singles_dict` (memória: Check de Single lê 0) |
| Interruptores | `msg_abertura_pagamento`, `msg_participante_incluido` e `msg_encerramento_financeiro` (Check, padrão 1) + modelos de texto com `{variáveis}` substituídas por `re.sub(r"\{(\w+)\}")` num dicionário fechado (padrão das assembleias) |
| PDF | WeasyPrint, com `_url_fetcher` restrito (padrão `api/calendario/exportar.py`): `templates/pages/plano_seguranca_pdf.html` e `oficio_pdf.html`. O cabeçalho usa logo e dados da UEL (`_dados_da_uel`) |
| Google Docs | `api/google_workspace/oficio_drive.py`: copia o timbrado (`Configuracoes de Comunicacao.link_papel_timbrado`) e aplica `docs_conteudo.markdown_para_requests` na pasta `Configuracoes de Oficios.pasta_drive` (até 12/2026, `Configuracoes de Atividades.pasta_oficios_drive`). Mesmo padrão de `assembleia_drive.py` |
| Ofício — modelo | `Modelo de Oficio.corpo` em markdown restrito com `{variáveis}` (o mesmo substituidor), nada de Jinja do usuário. As variáveis permitidas são um dicionário fechado em `oficios.VARIAVEIS` |
| Ofício — número | `Oficio.numero` atribuído no primeiro export: `SELECT MAX` do ano com `FOR UPDATE` dentro da transação |
| Fotos da visita | `file-upload` do design system, com `is_private=1`, anexadas à `Visita Tecnica`. Conteúdo servido só a quem vê locais |
| Autosave da visita | `salvar_visita(name, campos, modified)` com a whitelist de campos e conflito como dado (padrão das assembleias). Debounce de 800 ms e indicador "Salvando…" / "Salvo às hh:mm" |
| Sem `frappe.cache` | Todo resultado de API externa vai para campo |
| Erros no portal | `fetch` em `/api/method` (memória: `frappe.call` do portal não chama `error`). Os endpoints devolvem `{"ok": false, "mensagem": ...}` para erros previstos |

## 3. Modelo de dados

### 3.1 `Calendario` (campos novos)

| Campo | Tipo | Observação |
|---|---|---|
| `descricao` | Small Text | |
| `coordenadores` | Table → `Calendario Coordenador` (`associado` Link Associado, `nome` fetch) | |
| `ponto_de_encontro` | Data | "Sede, 7h30 — retorno 17h" |
| `local_atividade` | Link `Local de Atividade` | |
| `endereco` | Small Text | Endereço formatado |
| `cidade`, `uf` | Data, Data(2) | |
| `place_id` | Data | |
| `latitude`, `longitude` | Float (precisão 7) | |
| `distancia_sede_km`, `duracao_sede_min` | Float, Int | Cache |
| `rota_calculada_em` | Datetime | |
| `tem_participantes` | Check, 1 | Forçado a 0 em "Abertura geral" e "Sem atividade" |
| `tem_cobranca` | Check, 0 | Exige `tem_participantes`; forçado a 0 nos outros tipos. Cria o `Financeiro da Atividade` ao ligar |

### 3.2a `Configuracoes de Localizacao` (Single, módulo Gris)

Configuração do Google Maps para o Gris inteiro, fora das atividades: `habilitar_google_maps` (Check),
`maps_chave_servidor` (Password, lida com `get_password`), `maps_chave_navegador` (Data: vai no HTML do embed, restrita
por referrer), `limite_diario_chamadas` (Int, 0 = sem limite; contador por dia no próprio
doc, sem `frappe.cache`), `ultimo_erro` e `ultimo_erro_em` (observabilidade, como em `Configuracoes Google Workspace`).
Permissão: System Manager. `gris/utils/google_maps.py` lê só daqui. Não reaproveita o `Google Settings` do Frappe
(campo `api_key` é Data e serve a outros recursos do core) nem o `Configuracoes Google Workspace` (service account do
Workspace, outra credencial).

### 3.2 `Configuracoes de Atividades` (Single, módulo Gris)

`raio_busca_km` (Int, 15, de 1 a 50: serviços próximos do plano de segurança), `grupo_financeiro_whatsapp` (Select),
`msg_abertura_pagamento`, `msg_participante_incluido`, `msg_encerramento_financeiro` (Check, 1), `modelo_msg_abertura`,
`modelo_msg_incluido`, `modelo_msg_encerramento` (Long Text), `carteira_recebimento` (Link Carteira),
`categoria_credito_atividade` e `categoria_repasse_atividade` (Link Categoria de Transacao), `pasta_oficios_drive` (Data; em 12/2026 foi para `Configuracoes de Oficios.pasta_drive`).

### 3.3 `Participante da Atividade` (módulo Gris)

| Campo | Tipo |
|---|---|
| `atividade` | Link Calendario, obrigatório, indexado |
| `tipo_pessoa` | Select `\nAssociado\nResponsavel` |
| `pessoa` | Dynamic Link (`tipo_pessoa`) |
| `nome`, `secao`, `telefone` | Data (preenchidos no insert) |
| `adulto` | Check (idade na data de início) |
| `origem` | Select `\nSeção\nManual\nResponsável do jovem` |
| `categoria` | Data (nome da categoria em `Financeiro da Atividade`) |
| `acompanha` | Check, 1 (adultos; usado na segurança) |
| `valor_categoria`, `valor_final` | Currency |
| `ajuste` | Select `\nIntegral\nIsento\nReduzido` |
| `justificativa_ajuste`, `ajustado_por`, `ajustado_em` | Small Text, Link User, Datetime |
| `status_pagamento` | Select `\nNão liberado\nAguardando\nPago\nIsento\nCancelado` |
| `cobranca` | Link Cobranca Infinitepay |
| `pago_em` | Datetime |
| `removido`, `motivo_remocao`, `removido_por`, `removido_em` | Check, Small Text, Link User, Datetime |

### 3.4 `Plano de Seguranca` (módulo Gris, `autoname: field:atividade`)

`atividade` (Link, unique), `buscado_em`, `hospital_referencia` (Data: nome da linha), `veiculo_apoio`, `condutor_apoio`,
`telefone_condutor`, `transporte_contratado` (Check), `transporte_descricao`, `empresa_nome`, `empresa_cnpj`, `contato_nome`,
`contato_telefone`, `servicos` (Table `Servico Proximo`: `tipo` Select Hospital/UBS/UPA/Bombeiros/Delegacia/Outro, `nome`,
`endereco`, `telefone`, `distancia_km`, `duracao_min`, `place_id`, `latitude`, `longitude`, `conferido`, `manual`), `riscos`
(Table `Risco da Atividade`: `risco`, `tipo` Select, `probabilidade` Select Baixa/Média/Alta, `impacto` Select, `acao`,
`responsavel`, `aplica` Check), `checklist` (Table `Item Checklist Seguranca`: `item`, `resposta` Select `\nSim\nNão`,
`observacao`), `apoio` (Table `Contato de Apoio`: `nome`, `telefone`, `funcao`).

### 3.5 `Local de Atividade` e `Visita Tecnica` (módulo Gris)

`Local de Atividade`: `nome` (unique), `tipo` (Select `\nParticular\nPúblico`), os mesmos campos de endereço da atividade,
`informacoes` (Text), `contatos` (Table `Contato do Local`: `pessoa`, `funcao`, `telefone`, `email`, com validação de telefone ou
e-mail), `ultima_visita` (Date, atualizado pela visita concluída).

`Visita Tecnica`: `local` (Link), `data` (Date), `responsavel` (Link Associado), `status` (Select `\nRascunho\nConcluída`),
`condicoes_acesso` (Small Text), `estacionamento`/`estacionamento_obs`, `embarque_seguro`/`embarque_seguro_obs`,
`qtd_banheiros`, `qtd_chuveiros` (Int), `chuveiros_ok`/`chuveiros_obs`, `agua_potavel`/`agua_obs`, `abrigo_chuva`/`abrigo_obs`,
`sinal_vivo`, `sinal_claro`, `sinal_tim`, `sinal_obs`, `areas_risco`/`areas_risco_obs`, `sinalizacao_necessaria`/`_obs`,
`socorro_proximo`/`_obs`, `regras_locais`/`_obs`, `autorizacao_responsavel`/`_obs`, `cuidados_ambientais`/`_obs`,
`alternativa_chuva`/`_obs`, `comentarios`, `fotos` (Table `Foto da Visita`: `arquivo` Attach Image, `legenda`, `item`
Select). Os sim/não são Select `\nSim\nNão` para distinguir "não respondido" de "não".

### 3.6 `Modelo de Oficio` e `Oficio` (módulo Gris)

`Modelo de Oficio`: `titulo` (unique), `descricao`, `corpo` (Long Text, markdown com variáveis), `destinatario_padrao`,
`ativo`. Seeds: [oficios.md](oficios.md).

`Oficio`: `numero` (Data, `NNN/AAAA`), `ano` (Int), `modelo`, `atividade`, `destinatario_nome`, `destinatario_cargo`,
`destinatario_orgao`, `valores` (JSON), `alterados` (JSON: chaves editadas), `texto_adicional`, `pdf` (Attach, privado),
`google_doc_url`, `gerado_por`.

### 3.7 `Financeiro da Atividade` (módulo Financeiro, `autoname: field:atividade`)

| Campo | Tipo |
|---|---|
| `atividade` | Link Calendario, unique |
| `cobrar` | Check |
| `status` | Select `\nRascunho\nAgendado\nRecebendo\nEncerrado\nFinalizado` |
| `inicio_pagamento`, `limite_vendas` | Datetime |
| `enviar_mensagens` | Check, 1 |
| `responsaveis_participam` | Check |
| `categorias` | Table `Categoria de Participacao` (`nome`, `valor`) |
| `secoes_elegiveis` | Table `Secao Elegivel da Atividade` (`secao`) |
| `total_previsto`, `total_arrecadado`, `total_repassado` | Currency (recalculados) |
| `repasses` | Table `Repasse da Atividade` (`destino_tipo` Select Carteira/Instituicao Financeira, `destino` Dynamic Link, `transacao_saida` e `transacao_chegada` Link Transacao Extrato Geral, `valor` Currency = valor da saída (só leitura), `diferenca` Currency, `data` = data da saída, `status` Select Vinculado/Aguardando chegada, `vinculado_por` Data "Sistema" ou usuário, `estado_anterior` JSON com `repasse_entre_contas`/`nome_atividade`/`transacao_revisada` de cada ponta, `observacao`, `registrado_por`) |
| `abertura_avisada_em`, `encerramento_avisado_em` | Datetime |
| `finalizado_em`, `finalizado_por`, `justificativa_finalizacao` | Datetime, Link User, Small Text |

Permissões: System Manager e Gestor Financeiro (todas), Visualizador Financeiro (leitura), Gestor/Editor Calendario
(leitura e escrita). O coordenador grava pelos endpoints.

### 3.8 `Cobranca Infinitepay` (campos novos)

`finalidade` + "Atividade", `participante_atividade` (Link Participante da Atividade, `depends_on` finalidade).

### 3.9 `Token de Pagamento de Atividade` (módulo Financeiro)

`destinatario_tipo` (Select `\nResponsavel\nAssociado`), `destinatario` (Dynamic Link), `token` (Data, unique), `criado_em`.

## 4. Etapas

As etapas são as fases em [fases/](fases/). Cada uma é uma sessão do Claude, um PR, e termina com testes, lint e
evidências.

| Fase | Arquivo | Resumo |
|---|---|---|
| 0 | [design.md](design.md) | Canvas, protótipo e esta spec |
| 1 | [fase-01-fundacao-e-mapas.md](fases/fase-01-fundacao-e-mapas.md) | Campos, Single, `google_maps.py`, endereço e coordenadores no form |
| 2 | [fase-02-pagina-e-participantes.md](fases/fase-02-pagina-e-participantes.md) | Lista, página da atividade, Dados gerais, participantes e permissões |
| 3 | [fase-03-locais-e-visitas.md](fases/fase-03-locais-e-visitas.md) | Locais, visitas técnicas e vínculo com a atividade |
| 4 | [fase-04-plano-de-seguranca.md](fases/fase-04-plano-de-seguranca.md) | Aba Segurança e PDF |
| 5 | [fase-05-oficios.md](fases/fase-05-oficios.md) | Modelos, ofícios, PDF e Google Docs |
| 6 | [fase-06-cobranca.md](fases/fase-06-cobranca.md) | Configuração da cobrança, InfinitePay e extrato |
| 7 | [fase-07-pagamento-e-mensagens.md](fases/fase-07-pagamento-e-mensagens.md) | Páginas de pagamento, token e mensagens |
| 8 | [fase-08-financeiro.md](fases/fase-08-financeiro.md) | Lista do financeiro, repasse e finalização |
| 9 | [fase-09-fechamento.md](fases/fase-09-fechamento.md) | E2E, auditoria, evidências e tutorial |

## 5. Implantação

- **Pré-requisitos no GCP** (antes da fase 1 em produção): ativar Places API (New), Routes API e Maps Embed API no
  projeto do Gris; criar uma chave de servidor (restrita às APIs) e uma de navegador (restrita por referrer ao domínio
  do Gris e à Maps Embed API); definir uma cota diária.
- **Configuração**: preencher `Configuracoes de Localizacao` (chaves do Maps, limite diário) e
  `Configuracoes de Atividades` (raio de busca, grupo do financeiro, carteira de recebimento e
  categorias) e verificar a carteira "Infinitepay".
- **Patches**: geocodificar a sede (usa a chave; sem ela, pula e avisa), semear os modelos de ofício, criar as
  categorias de transação "Atividades — recebimento" e "Atividades — repasse" se não existirem.
- **Sem migração de dados**: as atividades antigas continuam válidas com os campos novos vazios.

## 6. Matriz de validação

| Cenário | Esperado |
|---|---|
| Visualizador abre a página | Vê Dados gerais e Segurança, sem telefones dos participantes |
| Coordenador sem papel do calendário | Gere a atividade dele; recebe 403 em outra |
| Atividade com 3 seções | Aparece uma vez na lista |
| Geração de participantes duas vezes | Nenhuma duplicata; remoções e inclusões manuais preservadas |
| Isento | `valor_final` 0, status Isento e nenhuma cobrança |
| Pagar fora da janela | Endpoint recusa com mensagem; botão desabilitado |
| Pagar duas vezes | Reaproveita a cobrança pendente |
| Webhook repetido | Um crédito no extrato, um status Pago |
| Abertura com responsável de 2 jovens | Uma mensagem com os dois nomes |
| Menor sem responsável com telefone | Usa o fallback de `resolver_destinatario`; sem número, registra no log como falha |
| Mensagens desligadas | Nenhum `Log de Mensagem` criado |
| Encerramento | Pendentes Canceladas; uma mensagem ao grupo; o job rodando de novo não envia outra |
| Repasse maior que o saldo | Recusado (saída > saldo + R$ 1,00) |
| Mesma transação em dois repasses | Recusado |
| Chegada com R$ 2,00 a menos (tarifa) | Diferença exibida; exige confirmação |
| Uma candidata de chegada com valor igual | Pré-selecionada; o job diário vincula sozinho o "Aguardando chegada" |
| Duas candidatas de valor igual | Nenhuma pré-selecionada; o job não vincula |
| Desfazer repasse | As duas transações voltam aos valores anteriores |
| Finalizar com repasse "Aguardando chegada" | Recusado |
| Finalizar com saldo | Exige justificativa + conferência |
| Abertura geral | Sem abas Participantes e Pagamentos; switches ocultos e gravados como 0 |
| Desligar cobrança com alguém pago | Recusado |
| Desligar lista com cobrança ligada | Recusado |
| Ofício com campo alterado | Prévia e PDF usam o valor alterado; a contagem dos participantes não muda |
| Contato do local sem telefone e sem e-mail | Recusado |
| Atualizar visita | Visita nova pré-preenchida; a anterior intacta |
| Maps fora do ar | Mensagem amigável; o formulário salva com o endereço digitado |
| Token inválido | Página amigável, sem 500 |

## 7. Riscos

| Risco | Mitigação |
|---|---|
| Custo do Maps | Chamadas só sob demanda, persistidas; session token no autocomplete; cota diária no GCP |
| Telefones do Places desatualizados | Marca "conferido" e edição manual; o PDF imprime "conferido em dd/mm" |
| Webhook não chega | `sincronizar_pagamento` no Desk + conciliação diária, como na contribuição |
| Dupla contagem no extrato | Ids determinísticos `COBIP-*`/`TRF-AT-*` e a conciliação existente |
| Seção em texto livre não bate | `normalizar_texto` nos dois lados; a tela mostra "0 membros encontrados para X" |
| Jobs regravando o pai com cópia velha | `db.set_value` por campo e totais recalculados por consulta |
| WhatsApp de produção no dev | E2E bloqueia `enqueue` e usa a Evolution falsa (memória) |
| Coordenador sem User | O vínculo exige Associado com `id_escoteiros`; a tela avisa ao escolher alguém sem login |
