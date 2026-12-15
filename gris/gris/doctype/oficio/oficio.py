# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Ofício: correspondência institucional da UEL (`gris.api.oficios`).

Rascunho e Em revisão mudam livremente. Emitido, Enviado e Cancelado têm o texto congelado
em `documento_emitido`; só as transições de `gris.api.oficios.ciclo` (com
``flags.transicao``) mexem neles, e mesmo elas nunca trocam número nem texto.
"""

import frappe
from frappe import _
from frappe.model.document import Document

CONGELADOS = ("Emitido", "Enviado", "Cancelado")
# O que nunca muda depois da emissão, nem por transição.
IMUTAVEIS = ("numero", "ano", "sequencia", "documento_emitido")
# O que só muda por transição de `ciclo` (situação e registro de quem fez o quê).
DA_TRANSICAO = frozenset(
	{
		"status",
		"enviado_em",
		"cancelado_por",
		"cancelado_em",
		"motivo_cancelamento",
		"emitido_por",
		"emitido_em",
		"revisao_pedida_por",
		"pdf",
		"google_doc_url",
		"google_doc_hash",
		"modified",
		"modified_by",
	}
)


class Oficio(Document):
	def validate(self):
		# Rascunho guarda NULL, nunca "": o número é único.
		if not (self.numero or "").strip():
			self.numero = None
		self.status = self.status or "Rascunho"
		antes = self.get_doc_before_save()
		if not antes or antes.status not in CONGELADOS:
			return
		for campo in IMUTAVEIS:
			if antes.get(campo) and antes.get(campo) != self.get(campo):
				frappe.throw(_("O número e o texto de um ofício emitido não mudam."))
		if self.flags.get("transicao"):
			return
		mudou = [
			f.fieldname
			for f in self.meta.fields
			if f.fieldtype not in ("Section Break", "Column Break", "Table")
			and f.fieldname not in DA_TRANSICAO
			and antes.get(f.fieldname) != self.get(f.fieldname)
		]
		if mudou:
			frappe.throw(
				_("Ofício {0} não muda mais: duplique para criar outro.").format(antes.status.lower())
			)
