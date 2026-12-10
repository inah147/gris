# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Mensagens, carteira e pasta dos ofícios das atividades do calendário.

O Google Maps fica em Configuracoes de Localizacao, não aqui.
"""

import frappe
from frappe.model.document import Document

DOCTYPE = "Configuracoes de Atividades"


class ConfiguracoesdeAtividades(Document):
	def validate(self):
		from gris.api.google_workspace.festa_drive import extract_drive_folder_id

		pasta = (self.pasta_oficios_drive or "").strip()
		# Aceita o link colado do navegador; guarda só o ID.
		self.pasta_oficios_drive = extract_drive_folder_id(pasta) or pasta


@frappe.whitelist()
def grupos_para_select() -> dict:
	"""Grupos do WhatsApp para o Select do grupo do financeiro, com o erro devolvido como dado."""
	from gris.utils.whatsapp import listar_grupos_whatsapp_para_select
	from gris.utils.whatsapp_errors import WhatsAppConfigurationError, WhatsAppRequestError

	try:
		return {"grupos": listar_grupos_whatsapp_para_select(doctype=DOCTYPE), "erro": None}
	except (WhatsAppConfigurationError, WhatsAppRequestError) as erro:
		return {"grupos": None, "erro": str(erro)}
