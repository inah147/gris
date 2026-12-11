# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Visita técnica a um Local de Atividade: checklist por etapas, fotos e comentários.

Fica em rascunho, com gravação automática, até "Concluir visita". Concluída, não muda mais:
"Atualizar visita técnica" cria outra, já preenchida com as respostas desta, e o histórico
fica. A data da última visita concluída vai para o local (`ultima_visita`).
"""

import frappe
from frappe import _
from frappe.model.document import Document

CONCLUIDA = "Concluída"


def atualizar_ultima_visita(local: str) -> None:
	"""Recalcula `Local de Atividade.ultima_visita` pela visita concluída mais recente."""
	if not local or not frappe.db.exists("Local de Atividade", local):
		return
	datas = frappe.get_all(
		"Visita Tecnica",
		filters={"local": local, "status": CONCLUIDA},
		fields=["max(data) as ultima"],
	)
	ultima = datas[0].ultima if datas else None
	frappe.db.set_value("Local de Atividade", local, "ultima_visita", ultima, update_modified=False)


class VisitaTecnica(Document):
	def validate(self):
		self._recusar_edicao_da_concluida()
		if not self.status:
			self.status = "Rascunho"

	def _recusar_edicao_da_concluida(self):
		if self.is_new():
			return
		antes = self.get_doc_before_save()
		if antes and antes.status == CONCLUIDA:
			frappe.throw(
				_(
					"Visita técnica concluída não pode ser editada. Use “Atualizar visita técnica” para fazer outra."
				)
			)

	def on_update(self):
		if self.status == CONCLUIDA:
			atualizar_ultima_visita(self.local)

	def after_delete(self):
		# Excluir (só System Manager e Gestor Calendario, no Desk) devolve a data anterior.
		if self.status == CONCLUIDA:
			atualizar_ultima_visita(self.local)
