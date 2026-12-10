# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Uma pessoa na lista de participantes de uma atividade do calendário.

A mesma pessoa entra uma vez por atividade: ``chave`` (única) junta a atividade, o tipo e
a pessoa. Remover é lógico (``removido = 1``) para a geração a partir das seções não
desfazer a remoção. As regras de quem entra ficam em ``gris.api.atividades.participantes``.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, cstr


def chave_do_participante(atividade: str, tipo_pessoa: str, pessoa: str) -> str:
	return f"{cstr(atividade).strip()}|{cstr(tipo_pessoa).strip()}:{cstr(pessoa).strip()}"


class ParticipantedaAtividade(Document):
	def validate(self):
		self.chave = chave_do_participante(self.atividade, self.tipo_pessoa, self.pessoa)
		duplicado = frappe.db.get_value(
			"Participante da Atividade", {"chave": self.chave, "name": ["!=", self.name or ""]}, "name"
		)
		if duplicado:
			frappe.throw(_("{0} já está na lista desta atividade.").format(self.nome or self.pessoa))
		if not cint(self.adulto):
			self.acompanha = 0
		if cint(self.removido) and not cstr(self.motivo_remocao).strip():
			frappe.throw(_("Diga o motivo da remoção."))
