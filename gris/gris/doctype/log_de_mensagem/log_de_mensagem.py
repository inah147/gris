# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class LogdeMensagem(Document):
	"""Uma linha por mensagem que o GRIS tentou entregar — e a fila de envio do WhatsApp.

	Só existia porque não havia registro nenhum de envio: ``Configuracoes WhatsApp`` guarda
	apenas o último envio e o último erro, globais. Desde 02/12/2026 é também a fila: toda
	mensagem nasce "Na fila" (``gris.utils.whatsapp.enviar_*``) e o drenador
	(``gris.utils.whatsapp_fila``) a transforma em "Enviada", "Falhou" ou "Cancelada". Lido
	pela ficha de registro da recepção.
	"""

	pass


def on_doctype_update():
	# O drenador procura, a cada minuto, a próxima linha "Na fila" que já pode sair.
	frappe.db.add_index("Log de Mensagem", ["status", "nao_antes_de"])
