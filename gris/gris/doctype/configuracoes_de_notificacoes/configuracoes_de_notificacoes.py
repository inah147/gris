# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

from urllib.parse import urlsplit

import frappe
from frappe import _
from frappe.model.document import Document


class ConfiguracoesdeNotificacoes(Document):
	"""Liga a central de notificações e o push, e define por quanto tempo guardar o histórico."""

	def validate(self):
		if self.habilitar_push:
			self._validar_remetente()
			self._gerar_chaves_vapid()

	def _validar_remetente(self):
		# A Apple recusa o push sem um contato real do remetente (mailto: ou https:).
		subject = (self.vapid_subject or "").strip()
		host = urlsplit(subject).hostname or subject.partition("@")[2]
		if not subject.startswith(("mailto:", "https://")) or not host or "localhost" in host:
			frappe.throw(
				_(
					"Informe o contato do remetente como mailto:email@dominio (o serviço da Apple recusa localhost)."
				)
			)
		self.vapid_subject = subject

	def _gerar_chaves_vapid(self):
		# Só na primeira vez: trocar as chaves invalida a inscrição de todos os aparelhos.
		if self.vapid_public_key:
			return
		from gris.utils.push import gerar_chaves_vapid

		self.vapid_public_key, self.vapid_private_key = gerar_chaves_vapid()
