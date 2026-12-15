# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Configurações dos ofícios: número, textos da apresentação, signatários padrão e pasta do Drive."""

import frappe
from frappe import _
from frappe.model.document import Document


class ConfiguracoesdeOficios(Document):
	def validate(self):
		from gris.api.google_workspace.festa_drive import extract_drive_folder_id
		from gris.api.oficios.numeracao import validar_formato

		self.formato_numero = (self.formato_numero or "").strip()
		validar_formato(self.formato_numero)
		for linha in self.signatarios_padrao or []:
			if not (linha.nome or "").strip():
				frappe.throw(
					_("Linha {0} dos signatários padrão: escolha o associado ou escreva o nome.").format(
						linha.idx
					)
				)

		pasta = (self.pasta_drive or "").strip()
		# Aceita o link colado do navegador; guarda só o ID.
		self.pasta_drive = extract_drive_folder_id(pasta) or pasta
