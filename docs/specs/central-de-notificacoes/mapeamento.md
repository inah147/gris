# Mapeamento dos envios — Central de notificações

> Spec: [spec.md](spec.md) · Plano: [plano.md](plano.md) · Design: [design.md](design.md)

Levantamento de **todas** as mensagens que o Gris mandava em 22/12/2026 e o que mudou em cada
uma no PR 1. Só as mensagens **pessoais** passam por `notificar` e entram na central; mensagem
de grupo continua em `enviar_para_grupo`.

Regras gerais aplicadas a todos os envios pessoais:

- O texto do WhatsApp **não mudou**. O que é novo é o título, o resumo e o botão da central.
- Título e resumo são lidos na tela bloqueada (push, no PR 2): só o **primeiro nome**, sem
  valores, sem CPF e sem dado de saúde.
- O `link` é só o caminho interno. Links com token (`/contribuicao/<token>`,
  `/atividade/pagar/<código>`, avaliações) ficam no servidor: a API da central não devolve o
  link, e o botão passa por `/notificacoes/abrir/<id>`, que confere o dono antes de redirecionar.
- Quem recebe na central é resolvido por `gris/utils/notificacoes_usuarios.py`: associado pelo
  `id_escoteiros` e depois pelo e-mail; responsável pelo e-mail; contato avulso pelo e-mail e
  depois pelo telefone **com dono único**. Sem dono, a mensagem sai só pelo WhatsApp, como antes.

## Envios pessoais (entram na central)

| # | Aviso | Onde | Tipo · criticidade | Título na central | Botão → link |
|---|---|---|---|---|---|
| 1 | Cobrança da contribuição (mês, vencimento, atraso, semanal) | `api/financeiro/cobranca_contribuicao.py` `_enviar_whatsapp` | `contribuicao.cobranca` · Essencial | "Contribuição disponível" / "A contribuição vence hoje" / "Contribuição em aberto" / "Lembrete da contribuição" | Pagar → `/contribuicao/<token>` |
| 1b | Pagamento da contribuição recebido | idem | `contribuicao.confirmacao` · Informativa | "Pagamento recebido" | Ver comprovante → página da contribuição |
| 2 | Atividade: abertura do pagamento, inclusão, reenvio do link | `api/atividades/mensagens.py` `_enviar_para` | `atividade.pagamento` · Essencial | "Pagamento: {atividade}" | Pagar → `/atividade/pagar/<código>` |
| 3 | Vencimento do registro (30/7/1/0 dias, recorrente e envio manual) | `api/associados_vencimento_notificacoes.py` | `registro.vencimento` · Essencial | "Registro escoteiro vence em N dias" / "vence amanhã" / "vence hoje" / "está vencido" | Ver situação → `/responsavel/beneficiarios` (responsável) ou `/meu_painel/minha_ficha` (associado) |
| 4a | Vencimento: aviso ao chefe de seção | idem | `registro.vencimento_chefe` · Lembrete | "Registros da seção vencendo" | Ver associados → `/associados/lista` |
| 4b | Vencimento: aviso ao gestor (manual) | idem | `registro.vencimento_gestor` · Lembrete | "Registro escoteiro vencido" | Ver associado → `/associados/detalhe?name=` |
| 5 | Visita agendada / remarcada | `api/recepcao_notificacoes.py` | `recepcao.visita_agendada` · Essencial | "Visita agendada" / "Visita remarcada" | — |
| 6 | Lembrete de visita | idem | `recepcao.lembrete_visita` · Lembrete | "Lembrete da visita" | — |
| 7 | Orientação após a visita | `api/recepcao_mensagens.py` | `recepcao.orientacao_pos_visita` · Essencial | "Próximos passos depois da visita" | — |
| 8 | Registro criado | idem | `recepcao.registro_criado` · Essencial | "Registro escoteiro criado" | Ver beneficiários → `/responsavel/beneficiarios` |
| 9a | Lembrete de dados para o registro | idem | `recepcao.pendencia` · Lembrete | "Faltam os dados para o registro" | — |
| 9b | Lembretes de pesquisa, ficha médica, id@escoteiros | idem | `recepcao.pendencia` · Lembrete | "Pendência no cadastro" (genérico de propósito: não expõe "ficha médica") | — |
| 10 | Seguimento do registro provisório | `api/registro_provisorio_notificacoes.py` | `recepcao.seguimento_provisorio` · Lembrete | "Registro provisório parado" | Abrir ficha → `/recepcao/ficha_registro?name=` |
| 11 | Lembrete de atualizar associados | `api/associados_notificacoes.py` | `associados.lembrete_atualizacao` · Lembrete | "Atualize os dados dos associados" | Importar → `/associados/importar` |
| 12 | Calendário alterado | `api/calendario_notificacoes.py` | `calendario.alteracao` · Informativa, **agrupada** (1 h) | título da mudança; agrupado: "Mudanças no calendário" / "{n} atividades mudaram na última hora." | Ver atividade → `/calendario/atividades/<id>` (agrupado: Ver calendário) |
| 13 | Acessos: nova etapa ao aprovador; acesso para criar à mão | `api/acessos/notificacoes.py` | `acessos.aprovacao_pendente` · Lembrete | "Pedido de acesso para aprovar" / "Acesso para criar à mão" | Revisar → `/acessos/gestao` |
| 14 | Acessos: aprovado, concedido, recusado | idem | `acessos.pedido_atualizado` · Informativa | conforme o evento | Meus acessos → `/acessos` |
| 15a | Sugestão concluída | `api/sugestoes/notificacoes.py` | `sugestoes.concluida` · Informativa | "Sua solicitação foi concluída" | Ver no quadro → card |
| 15b | Comentário em sugestão | idem | `sugestoes.comentario` · Informativa | "Comentário novo numa solicitação" | Ver comentário → card |
| 16 | Projeto: entrada e avanço na aprovação, lembrete diário | `gestao_de_projetos/doctype/projeto/projeto.py` | `projetos.aprovacao_pendente` · Lembrete, **agrupada** por projeto (60 dias) | "Aprovar: {projeto}" | Revisar projeto → página do projeto |
| 17a | Projeto aprovado | idem | `projetos.aprovado` · Informativa | "Projeto aprovado" | Ver projeto |
| 17b | Alterações pedidas no projeto | idem | `projetos.alteracoes_solicitadas` · Lembrete | "Alterações pedidas no projeto" | Ver projeto |
| 18 | Convite para avaliar projeto (e reenvio) | idem | `projetos.avaliacao` · Lembrete | "Avalie um projeto" | Avaliar → `/projetos/avaliacao_individual?token=` |
| 19 | Compra de convites confirmada | `festas/doctype/convite_festa/convite_festa.py` `enviar_whatsapp_confirmacao_convite` | `festas.compra_confirmada` · Essencial | "Compra confirmada: {festa}" | Ver a compra → `/festas/convite_confirmado?c=&t=` |
| 20 | Convite da festa (PDF, ou texto com o link se o PDF falhar) | idem, `enviar_convites_whatsapp` | `festas.convite` · Essencial | "Convite de {primeiro nome}: {festa}" | Ver convite → `/convite/<código>` |
| 21 | Falha no envio de convites → coordenador da portaria | idem, `enviar_qr_codes` | `festas.falha_envio_convites` · Lembrete | "Convites não enviados: {festa}" | Abrir a festa → `/festas/festa?name=` |
| 22 | Lembrete da festa (com os PDFs) | `festas/utils/lembrete_festa.py` | `festas.lembrete` · Lembrete | "A festa {festa} é amanhã (dd/mm), às hh:mm" | Ver convite (só com um convite) |
| 23 | Convite para avaliar a festa (equipe) | `api/festas/avaliacao.py` `_enviar_convite_individual` | `festas.avaliacao` · Lembrete | "Avalie a festa {festa}" / "Lembrete: avalie a festa {festa}" | Avaliar a festa → `/festas/avaliacao_individual?token=` |

### O que mudou além da central

- **Antes sem contexto** (11, 15, 16–18, 21, 23): agora gravam `assunto` no Log de Mensagem.
- **Pessoa com login e sem telefone** (13, 14, 15, 16, 21, 23): antes o aviso se perdia; agora
  entra na central mesmo sem WhatsApp. Aprovador de projeto sem telefone deixou de ser pulado.
- **Rajadas**: a edição em lote do calendário chegou a gerar 623 avisos num dia; agora vira uma
  notificação que conta as mudanças. O lembrete diário de aprovação de projeto atualiza a mesma
  notificação enquanto não é lida.
- **Convite em PDF** (20, 22): o texto de reserva (link do convite) sai pela mesma notificação
  (`texto_de_reserva` em `notificar`), sem gerar uma segunda.
- **Modo "pagador recebe todos"**: cada convite é uma notificação na central do pagador, com
  o próprio link.

## Fora da central (grupo ou não pessoal)

| Mensagem | Onde | Por quê |
|---|---|---|
| Nova manifestação de interesse | `api/recepcao_notificacoes.py` | Grupo da recepção |
| Dados de registro preenchidos, recepção realizada, desistência, visitas do dia, acolhida e lenço | `api/recepcao_mensagens.py` | Grupos da recepção e de chefes |
| Resumo mensal de vencimento | `api/associados_vencimento_notificacoes.py` | Grupo |
| Encerramento de atividade | `api/atividades/mensagens.py` | Grupo do financeiro |
| Concessão manual de acesso e inativos | `api/acessos/notificacoes.py` | Grupo de tecnologia |
| Nova sugestão | `api/sugestoes/notificacoes.py` | Grupo de desenvolvimento |
| Prazo do edital da assembleia | `api/assembleias/lembretes.py` | Grupo da diretoria |
| Pesquisa de satisfação aos convidados da festa | `api/festas/avaliacao.py` (`_send_whatsapp`) | Convidados externos, sem login, achados só pelo telefone da portaria |
| Teste da integração do WhatsApp | Desk | Não é comunicação |
| E-mails (avaliação, manifestação, backup, monitor do WhatsApp) | vários | Fora do escopo do PR 1; dá para estender pelo mesmo `notificar` |
| `publish_realtime` das assembleias | `api/assembleias` | Atualização de tela, não notificação |

## Histórico importado

O patch `gris/patches/notificacoes_backfill_log.py` leva para a central as linhas do Log de
Mensagem desde 09/09/2026 que tenham status "Enviada", assunto conhecido (tabela `ASSUNTOS` e
`PREFIXOS` do patch) e um único dono. Elas nascem lidas, com a data da mensagem e sem link.
O resumo é "Mensagem enviada pelo WhatsApp antes da central de notificações."; o texto original
abre em "Ver mensagem do WhatsApp". Os lembretes de cadastro (pesquisa, ficha médica…) entram
com o título genérico "Pendência no cadastro".
