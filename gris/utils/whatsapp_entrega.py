"""Confirma se as mensagens que a Evolution aceitou chegaram ao destinatário.

"Enviada" no ``Log de Mensagem`` quer dizer só que a Evolution respondeu 201: a mensagem
entrou na fila dela. Se o WhatsApp a entregou, quem diz é o ``messages.update`` que a
Evolution guarda no banco (``DATABASE_SAVE_MESSAGE_UPDATE``) e expõe em
``/chat/findStatusMessage``. Esta rotina pergunta por cada mensagem recente e grava a
resposta no campo ``entrega``.

A entrega só avança (``ORDEM_DA_ENTREGA``): a mensagem "Entregue" continua sendo conferida
durante a janela, até virar "Lida", e nunca volta para "Sem confirmação" — nem quando a
Evolution não devolve nada sobre ela.

A consulta lê o banco da Evolution e não passa pelo WhatsApp, por isso fica fora da fila
cadenciada de envio. Grupos não entram: o WhatsApp não manda confirmação de entrega de
mensagem de grupo, e o envio já grava "Não rastreável (grupo)".
"""

from __future__ import annotations

from datetime import timedelta

import frappe
from frappe.utils import get_datetime, now_datetime

from gris.utils.job_logger import definir_resumo, metrica, obter_logger
from gris.utils.whatsapp import (
	ENTREGA_AGUARDANDO,
	LOG_DOCTYPE,
	STATUS_ENVIADA,
	_get_config,
	_post,
)
from gris.utils.whatsapp_errors import WhatsAppConfigurationError

ENTREGA_ENTREGUE = "Entregue"
ENTREGA_LIDA = "Lida"
ENTREGA_SEM_CONFIRMACAO = "Sem confirmação"
ENTREGA_ERRO = "Erro na entrega"

# Depois disso a mensagem sai da conferência: o que não chegou em três dias não vai chegar.
JANELA_DE_CONFERENCIA = timedelta(hours=72)
# Celular desligado um dia inteiro é comum; depois disso a falta de confirmação já é um aviso.
PRAZO_PARA_CONFIRMAR = timedelta(hours=24)
LIMITE_POR_RODADA = 300

_STATUS_LIDA = {"READ", "PLAYED"}

# Quanto mais à frente, mais a mensagem avançou. "Erro na entrega" fica antes de "Entregue",
# a mesma precedência de ``entrega_pelos_status``.
ORDEM_DA_ENTREGA = {
	ENTREGA_AGUARDANDO: 0,
	ENTREGA_SEM_CONFIRMACAO: 1,
	ENTREGA_ERRO: 2,
	ENTREGA_ENTREGUE: 3,
	ENTREGA_LIDA: 4,
}


def entrega_pelos_status(status: list[str]) -> str | None:
	"""Traduz os ``messages.update`` de uma mensagem no valor do campo ``entrega``.

	Fica com o mais avançado: a Evolution grava uma linha por mudança (SERVER_ACK,
	DELIVERY_ACK, READ...), sem garantia de ordem. ``None`` quer dizer que ainda não há
	nada além do aceite pelo servidor.
	"""
	vistos = {str(s or "").upper() for s in status}
	if vistos & _STATUS_LIDA:
		return ENTREGA_LIDA
	if "DELIVERY_ACK" in vistos:
		return ENTREGA_ENTREGUE
	if "ERROR" in vistos:
		return ENTREGA_ERRO
	return None


def _status_na_evolution(config: dict, id_mensagem: str) -> list[str]:
	resposta = _post(
		f"/chat/findStatusMessage/{config['nome_instancia']}",
		{"where": {"id": id_mensagem}},
		config=config,
	)
	if not isinstance(resposta, list):
		return []
	return [linha.get("status") for linha in resposta if isinstance(linha, dict)]


def conciliar_entregas() -> None:
	"""Scheduler (a cada 15 minutos): atualiza a entrega das mensagens das últimas 72 horas.

	As que ainda não têm confirmação vêm primeiro; as já entregues, que só podem virar "Lida",
	ocupam o que sobrar de ``LIMITE_POR_RODADA``.
	"""
	logger = obter_logger("whatsapp_entrega")
	agora = now_datetime()

	# O que passou da janela sem confirmação não vai mais ser conferido.
	vencidas = frappe.get_all(
		LOG_DOCTYPE,
		filters={
			"status": STATUS_ENVIADA,
			"entrega": ENTREGA_AGUARDANDO,
			"enviada_em": ["<", agora - JANELA_DE_CONFERENCIA],
		},
		pluck="name",
	)
	for name in vencidas:
		_gravar(name, ENTREGA_SEM_CONFIRMACAO, agora)

	try:
		config = _get_config()
	except WhatsAppConfigurationError:
		definir_resumo("Integração com o WhatsApp desligada: nada a conferir.")
		return

	pendentes = _em_conferencia([ENTREGA_AGUARDANDO, ENTREGA_SEM_CONFIRMACAO], agora, LIMITE_POR_RODADA)
	if len(pendentes) < LIMITE_POR_RODADA:
		pendentes += _em_conferencia([ENTREGA_ENTREGUE], agora, LIMITE_POR_RODADA - len(pendentes))
	metrica("conferidas", len(pendentes), incrementar=False)

	atualizadas = 0
	for linha in pendentes:
		try:
			entrega = entrega_pelos_status(_status_na_evolution(config, linha.id_mensagem))
		except Exception:
			# Evolution fora do ar: a próxima rodada tenta de novo.
			logger.exception("Falha ao consultar a entrega na Evolution; rodada interrompida.")
			metrica("falhas_na_consulta")
			break

		if entrega is None and agora - get_datetime(linha.enviada_em) >= PRAZO_PARA_CONFIRMAR:
			entrega = ENTREGA_SEM_CONFIRMACAO
		if entrega and _avanca(linha.entrega, entrega):
			_gravar(linha.name, entrega, agora)
			atualizadas += 1
			metrica(entrega)

	definir_resumo(f"{atualizadas} de {len(pendentes)} mensagem(ns) com a entrega atualizada.")


def _em_conferencia(entregas: list[str], agora, limite: int) -> list:
	"""Mensagens enviadas na janela, com id na Evolution e uma das ``entregas``."""
	return frappe.get_all(
		LOG_DOCTYPE,
		filters={
			"status": STATUS_ENVIADA,
			"entrega": ["in", entregas],
			"id_mensagem": ["is", "set"],
			"enviada_em": [">=", agora - JANELA_DE_CONFERENCIA],
		},
		fields=["name", "id_mensagem", "enviada_em", "entrega"],
		order_by="enviada_em asc",
		limit=limite,
	)


def _avanca(atual: str | None, nova: str) -> bool:
	"""Se ``nova`` está à frente de ``atual`` — a entrega nunca anda para trás."""
	return ORDEM_DA_ENTREGA.get(nova, -1) > ORDEM_DA_ENTREGA.get(atual or "", -1)


def _gravar(name: str, entrega: str, quando) -> None:
	frappe.db.set_value(
		LOG_DOCTYPE,
		name,
		{"entrega": entrega, "entrega_atualizada_em": quando},
		update_modified=False,
	)
