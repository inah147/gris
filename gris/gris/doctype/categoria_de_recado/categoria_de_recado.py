# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document

ICONE_PADRAO = "megaphone"


class CategoriadeRecado(Document):
	def validate(self):
		# O nome do ícone entra no `href` do sprite Lucide no mural: só letras, números e hífen.
		self.icone = (self.icone or "").strip().lower() or ICONE_PADRAO
		if not re.fullmatch(r"[a-z0-9-]+", self.icone):
			frappe.throw(_("Use o nome de um ícone Lucide, como megaphone ou calendar-days."))
