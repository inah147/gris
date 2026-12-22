# Copyright (c) 2025, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Notificações WhatsApp para o fluxo de recepção de novos associados.

Responsabilidades:
- Notificar responsável quando uma visita é agendada (chamado via after_insert do controller).
- Enviar lembrete com botões de confirmação 2 dias antes da visita (scheduler diário).
"""

from __future__ import annotations

import frappe
from frappe.utils import add_days, get_url, getdate, today

from gris.api.recepcao_mensagens import (
	DESTINATARIO_RECEPCAO,
	DESTINATARIO_RESPONSAVEL,
	MENSAGEM_DESATIVADA,
	_contexto_de_log,
	_mensagem_habilitada,
)
from gris.utils.job_logger import definir_resumo, metrica, obter_logger
from gris.utils.notificacoes import notificar
from gris.utils.notificacoes_usuarios import usuario_do_responsavel_do_jovem
from gris.utils.whatsapp import enviar_para_grupo


def _buscar_telefone_responsavel(novo_associado_name: str) -> str | None:
	"""Retorna o telefone do responsável prioritário vinculado ao Novo Associado.

	Prioridade: guardião legal > primeiro responsável.
	Usa celular como campo primário e telefone_secundario como fallback.
	"""
	links = frappe.get_all(
		"Responsavel Vinculo",
		filters={"beneficiario_novo_associado": novo_associado_name},
		fields=["responsavel", "é_guardiao_legal", "primeiro_responsavel"],
	)

	if not links:
		return None

	ordered = sorted(
		links,
		key=lambda lnk: (
			1 if lnk.get("é_guardiao_legal") else 0,
			1 if lnk.get("primeiro_responsavel") else 0,
		),
		reverse=True,
	)

	resp_ids = [lnk.get("responsavel") for lnk in ordered if lnk.get("responsavel")]
	if not resp_ids:
		return None

	responsaveis = frappe.get_all(
		"Responsavel",
		filters={"name": ["in", resp_ids]},
		fields=["name", "celular", "telefone_secundario"],
	)
	resp_map = {r.name: r for r in responsaveis}

	for lnk in ordered:
		resp = resp_map.get(lnk.get("responsavel"))
		if not resp:
			continue
		telefone = resp.get("celular") or resp.get("telefone_secundario")
		if telefone:
			return telefone

	return None


def _buscar_endereco_grupo() -> str:
	"""Monta o endereço do grupo a partir do DocType Single 'Definicao da UEL'."""
	uel = frappe.get_single("Definicao da UEL")
	partes = []
	if uel.rua:
		partes.append(uel.rua)
	if uel.numero:
		partes.append(f"nº{uel.numero}")
	if uel.bairro:
		partes.append(uel.bairro)
	return ", ".join(partes) if partes else "a confirmar"


def _calcular_idade_em_anos(data_nascimento: str | None) -> int | None:
	"""Calcula a idade completa em anos a partir da data de nascimento."""
	if not data_nascimento:
		return None

	try:
		nascimento = getdate(data_nascimento)
		hoje = getdate(today())
		idade = hoje.year - nascimento.year - ((hoje.month, hoje.day) < (nascimento.month, nascimento.day))
		return max(idade, 0)
	except Exception:
		return None


def _montar_mensagem_nova_manifestacao(
	*,
	nome_jovem: str,
	nome_responsavel: str,
	idade_anos: int | None,
) -> str:
	idade_texto = f"{idade_anos} anos" if idade_anos is not None else "não informada"
	link_visao_geral = get_url("/recepcao/visao_geral")
	return (
		"@todos\n\n"
		"🎉 Nova manifestação de interesse recebida! 🎉\n\n"
		f"*Jovem*: {nome_jovem}\n"
		f"*Responsável*: {nome_responsavel}\n"
		f"*Idade do jovem*: {idade_texto}.\n\n"
		f"Acompanhe na Visão Geral: {link_visao_geral}"
	)


def notificar_nova_manifestacao_no_grupo_recepcao(
	*,
	nome_jovem: str,
	nome_responsavel: str,
	data_nascimento_jovem: str | None,
	contexto: str,
	novo_associado: str | None = None,
) -> None:
	"""Envia aviso para o grupo WhatsApp da recepção sobre novo associado adicionado.

	O grupo destinatário é definido em Configurações de Recepção > Grupo de recepção (WhatsApp).
	Falha silenciosa com log para não interromper os fluxos de cadastro.
	"""
	logger = frappe.logger("recepcao_notificacoes", allow_site=True)

	if not _mensagem_habilitada("msg_nova_manifestacao"):
		return

	grupo_jid = (
		frappe.db.get_single_value("Configuracoes de Recepcao", "grupo_recepcao_whatsapp") or ""
	).strip()
	if not grupo_jid:
		logger.warning(
			f"Notificação de nova manifestação não enviada: grupo de recepção não configurado ({contexto})."
		)
		return

	mensagem = _montar_mensagem_nova_manifestacao(
		nome_jovem=(nome_jovem or "").strip() or "Não informado",
		nome_responsavel=(nome_responsavel or "").strip() or "Não informado",
		idade_anos=_calcular_idade_em_anos(data_nascimento_jovem),
	)

	try:
		enviar_para_grupo(
			grupo_jid,
			mensagem,
			mencionar_todos=True,
			contexto=_contexto_de_log(
				assunto="Nova manifestação de interesse",
				tipo=DESTINATARIO_RECEPCAO,
				novo_associado=novo_associado,
			),
		)
	except Exception:
		frappe.log_error(
			frappe.get_traceback(),
			f"Notificação nova manifestação (grupo recepção): {contexto}",
		)


def notificar_visita_agendada(novo_associado_name: str, data_visita: str, remarcada: bool = False) -> None:
	"""Envia notificação de visita agendada para o responsável via WhatsApp.

	Chamado pelo after_insert do DocType Agenda de Visitas e, com ``remarcada=True``, por
	``gris.api.recepcao_visitas.agendar_ou_remarcar_visita`` quando a data muda — remarcar
	altera a linha existente e não passa pelo after_insert.
	Falha silenciosa com log de aviso caso não haja telefone ou WhatsApp desabilitado.
	"""
	logger = frappe.logger("recepcao_notificacoes", allow_site=True)

	if not _mensagem_habilitada("msg_visita_agendada"):
		return

	telefone = _buscar_telefone_responsavel(novo_associado_name)
	if not telefone:
		logger.warning(
			f"Notificação de visita não enviada: nenhum telefone encontrado para {novo_associado_name}."
		)
		return

	nome = frappe.db.get_value("Novo Associado", novo_associado_name, "nome_completo") or novo_associado_name
	endereco = _buscar_endereco_grupo()

	try:
		data_formatada = getdate(data_visita).strftime("%d/%m")
	except Exception:
		data_formatada = data_visita

	verbo = "foi remarcada para o dia" if remarcada else "foi agendada para o dia"
	mensagem = (
		f"Olá! A visita de {nome} ao Grupo Escoteiro {verbo} "
		f"{data_formatada} no endereço {endereco}. Te esperamos lá! 😊"
	)

	try:
		notificar(
			usuario_do_responsavel_do_jovem(novo_associado_name, telefone),
			"recepcao.visita_agendada",
			titulo="Visita remarcada" if remarcada else "Visita agendada",
			resumo=f"A visita ao grupo {verbo.replace('foi ', 'ficou ')} {data_formatada}.",
			referencia=("Novo Associado", novo_associado_name),
			whatsapp={
				"numero": telefone,
				"mensagem": mensagem,
				"contexto": _contexto_de_log(
					assunto="Visita remarcada" if remarcada else "Visita agendada",
					tipo=DESTINATARIO_RESPONSAVEL,
					novo_associado=novo_associado_name,
				),
			},
		)
	except Exception:
		frappe.log_error(frappe.get_traceback(), f"Notificação de agendamento: {novo_associado_name}")


def montar_mensagem_lembrete_visita(nome: str, data_formatada: str) -> str:
	return (
		"*Lembrete de visita*\n\n"
		f"A visita de {nome} ao Grupo Escoteiro está marcada para {data_formatada}.\n\n"
		"Você confirma a presença? Responda esta mensagem com *sim* ou *não*."
	)


def enviar_lembretes_visita() -> None:
	"""Scheduler diário: notifica responsáveis com visitas marcadas para daqui a 2 dias.

	Vai em texto simples, pedindo a confirmação como resposta: com botões (``sendButtons``),
	um terço dos lembretes nunca teve confirmação de entrega na Evolution. Roda às 9h.
	Em caso de erro por visita, registra e continua as demais.
	"""
	logger = obter_logger("recepcao_notificacoes")

	if not _mensagem_habilitada("msg_lembrete_visita"):
		definir_resumo(MENSAGEM_DESATIVADA)
		return

	data_alvo = add_days(today(), 2)
	visitas = frappe.get_all(
		"Agenda de Visitas",
		filters={"data_da_visita": data_alvo, "visita_confirmada": 0},
		fields=["name", "jovem", "data_da_visita"],
	)

	if not visitas:
		logger.info(f"Nenhuma visita nao confirmada marcada para {data_alvo}.")
		definir_resumo(f"Nenhuma visita a confirmar em {data_alvo}.")
		return

	logger.info(f"Enviando {len(visitas)} lembrete(s) de visita para {data_alvo}.")
	metrica("visitas_avaliadas", len(visitas), incrementar=False)

	enviados = 0
	for visita in visitas:
		try:
			telefone = _buscar_telefone_responsavel(visita.jovem)
			if not telefone:
				logger.warning(f"Lembrete não enviado: nenhum telefone encontrado para {visita.jovem}.")
				metrica("sem_telefone")
				continue

			nome = frappe.db.get_value("Novo Associado", visita.jovem, "nome_completo") or visita.jovem

			try:
				data_formatada = getdate(visita.data_da_visita).strftime("%d/%m")
			except Exception:
				data_formatada = str(visita.data_da_visita)

			notificar(
				usuario_do_responsavel_do_jovem(str(visita.jovem), telefone),
				"recepcao.lembrete_visita",
				titulo="Lembrete da visita",
				resumo=f"A visita ao grupo está marcada para {data_formatada}. Confirme pelo WhatsApp.",
				referencia=("Novo Associado", str(visita.jovem)),
				whatsapp={
					"numero": telefone,
					"mensagem": montar_mensagem_lembrete_visita(nome, data_formatada),
					"contexto": _contexto_de_log(
						assunto="Lembrete de visita",
						tipo=DESTINATARIO_RESPONSAVEL,
						novo_associado=str(visita.jovem),
					),
				},
			)
			enviados += 1
			logger.info(f"Lembrete de visita enviado para {nome} ({visita.name}).")

		except Exception:
			logger.exception(f"Falha ao enviar o lembrete da visita {visita.name} ({visita.jovem}).")
			metrica("falhas_no_envio")
			frappe.log_error(
				frappe.get_traceback(),
				f"Lembrete de visita: {visita.jovem} ({visita.name})",
			)

	metrica("enviados", enviados, incrementar=False)
	definir_resumo(f"{enviados} de {len(visitas)} lembrete(s) de visita enviado(s) para {data_alvo}.")
