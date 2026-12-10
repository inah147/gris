# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Mensagens, carteira, raio do plano de segurança e pasta dos ofícios das atividades.

As chaves do Google Maps ficam em Configuracoes de Localizacao, não aqui.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

DOCTYPE = "Configuracoes de Atividades"
RAIO_PADRAO_KM = 15
RAIO_MAXIMO_KM = 50  # limite da Places API (New)


def raio_de_busca_km() -> int:
	"""Raio da busca de serviços próximos. Single nunca salvo não tem o padrão gravado."""
	return cint(frappe.db.get_singles_dict(DOCTYPE).get("raio_busca_km")) or RAIO_PADRAO_KM


class ConfiguracoesdeAtividades(Document):
	def validate(self):
		from gris.api.google_workspace.festa_drive import extract_drive_folder_id

		raio = cint(self.raio_busca_km)
		if raio < 1 or raio > RAIO_MAXIMO_KM:
			frappe.throw(_("O raio de busca precisa ficar entre 1 e {0} km.").format(RAIO_MAXIMO_KM))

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
