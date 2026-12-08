# Copyright (c) 2025, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Uma atividade do calendário da UEL.

Cada documento é UMA atividade, com a lista das seções que participam na tabela
``secoes`` (ou ``todo_o_grupo`` ligado). Até 12/2026 era um documento por seção, ligado
aos outros só por nome e datas; o patch ``calendario_uma_atividade_por_documento``
juntou os antigos.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, get_datetime

_CAMPOS_MONITORADOS = (
	"atividade",
	"inicio",
	"termino",
	"local",
	"nivel",
	"sem_atividade",
	"abertura_geral",
	"todo_o_grupo",
)


def secoes_do_doc(doc) -> list[str]:
	return [linha.secao for linha in (doc.get("secoes") or []) if linha.secao]


def secoes_com_visita(doc) -> list[str]:
	if cint(doc.get("todo_o_grupo")):
		return ["Todo o grupo"] if cint(doc.get("todo_grupo_recebe_visita")) else []
	return [
		linha.secao
		for linha in (doc.get("secoes") or [])
		if linha.secao and cint(linha.permite_visita_novos_associados)
	]


class Calendario(Document):
	def before_insert(self):
		# `id` é o autoname. Quem cria pelo portal ou pelo Desk não precisa inventar um.
		if not self.id:
			self.id = frappe.generate_hash(length=10)

	def validate(self):
		if cint(self.sem_atividade) and cint(self.abertura_geral):
			frappe.throw(_("'Sem Atividade' e 'Abertura Geral' não podem ser marcados ao mesmo tempo."))

		if cint(self.abertura_geral):
			# Abertura geral é do grupo todo e já libera o dia para qualquer ramo: um flag de
			# visita por seção ficaria escondido e voltaria a valer ao desmarcar a abertura.
			self.atividade = "Abertura Geral"
			self.todo_o_grupo = 1

		if cint(self.todo_o_grupo):
			self.set("secoes", [])
		# A visita do grupo todo só vale para atividade comum do grupo todo: a abertura geral
		# já libera o dia, e "sem atividade" não recebe ninguém.
		if not cint(self.todo_o_grupo) or cint(self.abertura_geral):
			self.todo_grupo_recebe_visita = 0

		self._validar_secoes()
		self._validar_periodo()

		if cint(self.sem_atividade) and secoes_com_visita(self):
			frappe.throw(
				_(
					"'Sem Atividade' e 'Permite Visita de Novos Associados' não podem ser marcados ao mesmo tempo."
				)
			)

	def _validar_secoes(self):
		vistas = set()
		for linha in self.get("secoes") or []:
			linha.secao = (linha.secao or "").strip()
			if not linha.secao:
				continue
			if linha.secao in vistas:
				frappe.throw(_("A seção {0} aparece duas vezes.").format(frappe.bold(linha.secao)))
			vistas.add(linha.secao)
		self.set("secoes", [linha for linha in self.get("secoes") or [] if linha.secao])

		if not cint(self.todo_o_grupo) and not self.secoes:
			frappe.throw(_("Escolha pelo menos uma seção ou marque 'Todo o grupo'."))

	def _validar_periodo(self):
		if self.inicio and self.termino and get_datetime(self.termino) < get_datetime(self.inicio):
			frappe.throw(_("O término não pode ser antes do início."))

	def _dados_para_aviso(self) -> dict:
		return {
			"evento_name": self.name,
			"atividade": self.atividade or "",
			"inicio": str(self.inicio) if self.inicio else "",
			"secoes": secoes_do_doc(self),
			"todo_o_grupo": bool(cint(self.todo_o_grupo)),
			"local": self.local or "",
		}

	def after_insert(self):
		self.flags.notificacao_enviada = True
		try:
			from gris.api.calendario_notificacoes import notificar_alteracao_calendario

			notificar_alteracao_calendario(tipo_alteracao="criado", **self._dados_para_aviso())
		except Exception:
			frappe.log_error(frappe.get_traceback(), f"Notificacao after_insert Calendario {self.name}")

	def on_update(self):
		# O insert também chama on_update: o aviso de "criado" já saiu no after_insert.
		# Limpa a marca para um save seguinte no mesmo objeto voltar a avisar.
		if self.flags.get("notificacao_enviada"):
			self.flags.notificacao_enviada = False
			return

		doc_antes = self.get_doc_before_save()
		if not doc_antes:
			return

		changed_fields = {}
		for campo in _CAMPOS_MONITORADOS:
			antes = doc_antes.get(campo)
			depois = self.get(campo)
			if str(antes or "") != str(depois or ""):
				changed_fields[campo] = (antes, depois)

		secoes_antes, secoes_depois = set(secoes_do_doc(doc_antes)), set(secoes_do_doc(self))
		if secoes_antes != secoes_depois:
			changed_fields["secoes"] = (sorted(secoes_antes), sorted(secoes_depois))
		visita_antes, visita_depois = set(secoes_com_visita(doc_antes)), set(secoes_com_visita(self))
		if visita_antes != visita_depois:
			changed_fields["visitas"] = (sorted(visita_antes), sorted(visita_depois))

		if not changed_fields:
			return

		try:
			from gris.api.calendario_notificacoes import notificar_alteracao_calendario

			notificar_alteracao_calendario(
				tipo_alteracao="atualizado", changed_fields=changed_fields, **self._dados_para_aviso()
			)
		except Exception:
			frappe.log_error(frappe.get_traceback(), f"Notificacao on_update Calendario {self.name}")

	def on_trash(self):
		try:
			from gris.api.calendario_notificacoes import notificar_alteracao_calendario

			notificar_alteracao_calendario(tipo_alteracao="excluido", **self._dados_para_aviso())
		except Exception:
			frappe.log_error(frappe.get_traceback(), f"Notificacao on_trash Calendario {self.name}")
