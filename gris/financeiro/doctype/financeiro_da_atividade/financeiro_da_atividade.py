# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Cobrança de uma atividade do calendário: categorias, janela de pagamento e totais.

Um documento por atividade (``autoname: field:atividade``), criado quando a cobrança é ligada.
As regras (status, valores, links) ficam em ``gris.api.atividades.cobranca``; aqui só o que
o documento precisa garantir sozinho. Os totais e o status são gravados por ``db.set_value``
pelos handlers de pagamento: nunca regrave este documento a partir de uma cópia antiga.
"""

from frappe.model.document import Document


class FinanceirodaAtividade(Document):
	def validate(self):
		from gris.api.atividades.cobranca import validar_documento

		validar_documento(self)
