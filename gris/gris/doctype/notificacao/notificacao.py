# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class Notificacao(Document):
	"""Uma notificação da central de notificações de um usuário do portal.

	Nasce só por ``gris.utils.notificacoes.notificar``, que valida os textos, escolhe os canais
	conforme a criticidade do tipo e liga a mensagem de WhatsApp (``log_whatsapp``). O portal lê
	e marca como lida pelas APIs de ``gris.api.notificacoes.central``, sempre filtrando pelo
	usuário da sessão: o DocType não tem permissão de portal.
	"""

	pass


def on_doctype_update():
	# O sino conta as não lidas de quem está logado em toda página do portal, e a lista pagina
	# pela data de criação: os dois índices atendem a essas duas consultas.
	frappe.db.add_index("Notificacao", ["usuario", "lida_em"])
	frappe.db.add_index("Notificacao", ["usuario", "creation"])
