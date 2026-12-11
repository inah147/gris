# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Modelo de ofício da atividade: markdown restrito com `{variáveis}` de um dicionário fechado.

O corpo nunca vira Jinja: a troca é feita por `gris.api.atividades.oficios.renderizar`.
"""

import frappe
from frappe.model.document import Document


class ModelodeOficio(Document):
	def validate(self):
		from gris.api.atividades.oficios import validar_corpo

		self.titulo = (self.titulo or "").strip()
		self.icone = (self.icone or "").strip() or "file-text"
		validar_corpo(self.corpo)
