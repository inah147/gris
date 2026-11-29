# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Um recado do mural (/recados).

As regras de quem vê ficam em `gris.api.recados.publico`; o envio pelo WhatsApp, em
`gris.api.recados.envio`. Aqui só o que vale para qualquer gravação, pelo portal ou
pelo Desk: texto limpo, datas coerentes e a marca de quem publicou.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime, now_datetime
from frappe.utils.html_utils import sanitize_html

from gris.api.recados.constantes import (
	PAPEIS_FORA_DO_PUBLICO,
	PUBLICO_PAPEL,
	STATUS_PUBLICADO,
	TIPOS_COM_RECORTE,
)


class Recado(Document):
	def validate(self):
		self.titulo = " ".join((self.titulo or "").split())
		if not self.titulo:
			frappe.throw(_("Dê um título ao recado."))
		# O mural renderiza o texto como HTML: o que vier do editor (ou do Desk) é limpo
		# aqui, uma vez, e não a cada leitura.
		if self.conteudo:
			self.conteudo = sanitize_html(self.conteudo)
		self._validar_datas()
		self._validar_publicos()

	def before_save(self):
		antes = self.get_doc_before_save()
		acabou_de_publicar = self.status == STATUS_PUBLICADO and (
			not antes or antes.status != STATUS_PUBLICADO
		)
		if acabou_de_publicar:
			self.publicado_por = frappe.session.user
			self.publicado_em = now_datetime()
			# "Aparece a partir de" vazio quer dizer "já": vira a hora da publicação, e o
			# mural e o envio agendado passam a olhar uma data só.
			if not self.publicar_em:
				self.publicar_em = self.publicado_em

	def on_update(self):
		from gris.api.recados.envio import agendar_envio_se_devido

		agendar_envio_se_devido(self)

	def _validar_datas(self):
		if self.publicar_em and self.expira_em:
			if get_datetime(self.expira_em) <= get_datetime(self.publicar_em):
				frappe.throw(
					_("A data em que o recado sai do mural precisa vir depois da data em que aparece.")
				)

	def _validar_publicos(self):
		for linha in self.publicos or []:
			linha.secao = " ".join((linha.secao or "").split()) or None
			if linha.tipo == PUBLICO_PAPEL:
				if not linha.papel:
					frappe.throw(_("Escolha o papel do público na linha {0}.").format(linha.idx))
				if linha.papel in PAPEIS_FORA_DO_PUBLICO:
					frappe.throw(_("O papel {0} não pode ser público de recado.").format(linha.papel))
				# Papel não tem seção: o recorte não se aplicaria e só confundiria.
				linha.ramo = None
				linha.secao = None
			elif linha.tipo in TIPOS_COM_RECORTE:
				linha.papel = None

		if self.status == STATUS_PUBLICADO and not self.para_todos and not self.publicos:
			frappe.throw(_("Diga quem vê o recado: marque Para todos ou inclua ao menos um público."))
