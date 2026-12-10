# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Google Maps do Gris inteiro (busca de endereço, rotas, serviços próximos e mapa embutido).

Lido só por `gris.utils.google_maps`. A chave de servidor é Password e nunca sai do servidor; a
do navegador vai no HTML do mapa e precisa estar restrita por referrer no GCP.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

RAIO_MAXIMO_KM = 50  # limite da Places API (New)


class ConfiguracoesdeLocalizacao(Document):
	def validate(self):
		self.maps_chave_navegador = (self.maps_chave_navegador or "").strip()
		raio = cint(self.raio_busca_km)
		if raio < 1 or raio > RAIO_MAXIMO_KM:
			frappe.throw(_("O raio de busca precisa ficar entre 1 e {0} km.").format(RAIO_MAXIMO_KM))
		if cint(self.limite_diario_chamadas) < 0:
			frappe.throw(_("O limite diário não pode ser negativo."))


@frappe.whitelist(methods=["POST"])
def geocodificar_sede() -> dict:
	"""Botão do Desk: localiza a sede de novo a partir da Definição da UEL."""
	frappe.only_for("System Manager")
	from gris.api.atividades.mapas import geocodificar_sede as geocodificar

	return geocodificar(forcar=True)
