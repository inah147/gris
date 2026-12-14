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
		from gris.api.atividades.financeiro import conferir_repasses_intactos

		validar_documento(self)
		conferir_repasses_intactos(self)

	def update_child_table(self, fieldname, df=None):
		# Com `preservar_repasses` (save da configuração pela coordenação), a tabela de repasses
		# fica como está no banco: nem UPDATE com a cópia antiga, nem DELETE do que faltar nela.
		if fieldname == "repasses" and self.flags.preservar_repasses:
			return
		super().update_child_table(fieldname, df)
