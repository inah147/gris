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
from frappe.utils import cint, cstr, flt, get_datetime

_CAMPOS_MONITORADOS = (
	"atividade",
	"inicio",
	"termino",
	"local",
	"endereco",
	"ponto_de_encontro",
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
		self._validar_o_que_usa()
		self._normalizar_endereco()
		self._validar_coordenadores()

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

	def _validar_o_que_usa(self):
		"""Abertura geral e Sem atividade nunca têm lista nem cobrança; cobrança exige lista."""
		if cint(self.abertura_geral) or cint(self.sem_atividade):
			self.tem_participantes = 0
			self.tem_cobranca = 0
			return
		if cint(self.tem_cobranca) and not cint(self.tem_participantes):
			frappe.throw(_("A cobrança pelo Gris precisa da lista de participantes ligada."))
		if not cint(self.tem_cobranca) and not self.is_new() and self._alguem_pagou():
			gravado = frappe.db.get_value("Calendario", self.name, "tem_cobranca")
			if cint(gravado):
				frappe.throw(_("Alguém já pagou esta atividade: a cobrança não pode ser desligada."))

	def _alguem_pagou(self) -> bool:
		return bool(
			frappe.db.exists(
				"Participante da Atividade", {"atividade": self.name, "status_pagamento": "Pago"}
			)
		)

	def _apagar_participantes(self):
		# A lista de participantes é da atividade: sai junto, a não ser que alguém tenha pago.
		if self._alguem_pagou():
			frappe.throw(_("Alguém já pagou esta atividade: ela não pode ser excluída."))
		frappe.db.delete("Participante da Atividade", {"atividade": self.name})

	def _normalizar_endereco(self):
		if cint(self.sem_atividade):
			# Sem atividade não acontece em lugar nenhum.
			for campo in ("endereco", "cidade", "uf", "ponto_de_encontro", "place_id"):
				self.set(campo, "")
			self.latitude = self.longitude = None
			self.local_atividade = None
		self.endereco = cstr(self.endereco).strip()
		self.cidade = cstr(self.cidade).strip()
		self.uf = cstr(self.uf).strip().upper()[:2]
		self.place_id = cstr(self.place_id).strip()

		from gris.api.atividades.mapas import tem_coordenadas

		if not tem_coordenadas(self.latitude, self.longitude):
			self.latitude = self.longitude = None
			self.place_id = ""
		if self._coordenadas_mudaram():
			# A rota antiga não vale mais: o job recalcula depois do commit.
			self.distancia_sede_km = None
			self.duracao_sede_min = None
			self.rota_calculada_em = None

	def _coordenadas_mudaram(self) -> bool:
		antes = self.get_doc_before_save()
		if not antes:
			return False
		return (round(flt(antes.latitude), 7), round(flt(antes.longitude), 7)) != (
			round(flt(self.latitude), 7),
			round(flt(self.longitude), 7),
		)

	def _validar_coordenadores(self):
		vistos = set()
		linhas = []
		for linha in self.get("coordenadores") or []:
			if not linha.associado or linha.associado in vistos:
				continue
			vistos.add(linha.associado)
			linhas.append(linha)
		self.set("coordenadores", linhas)

	def _agendar_rota_da_sede(self):
		from gris.api.atividades.mapas import enfileirar_rota_da_sede, tem_coordenadas

		if not tem_coordenadas(self.latitude, self.longitude):
			return
		antes = self.get_doc_before_save()
		if antes and not self._coordenadas_mudaram() and self.rota_calculada_em:
			return
		enfileirar_rota_da_sede(self.name)

	def _sincronizar_cobranca(self):
		# Ligar a cobrança cria o Financeiro da Atividade; desligar volta-o ao rascunho.
		from gris.api.atividades.cobranca import sincronizar_com_atividade

		sincronizar_com_atividade(self)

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
		self._agendar_rota_da_sede()
		self._sincronizar_cobranca()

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
		from gris.api.atividades.cobranca import apagar_da_atividade

		# A cobrança sai antes dos participantes (as pendentes deixam de valer).
		apagar_da_atividade(self.name)
		self._apagar_participantes()
		# O plano de segurança é da atividade (autoname = atividade): sai junto, com as filhas.
		if frappe.db.exists("Plano de Seguranca", self.name):
			frappe.delete_doc("Plano de Seguranca", self.name, ignore_permissions=True, force=True)
		try:
			from gris.api.calendario_notificacoes import notificar_alteracao_calendario

			notificar_alteracao_calendario(tipo_alteracao="excluido", **self._dados_para_aviso())
		except Exception:
			frappe.log_error(frappe.get_traceback(), f"Notificacao on_trash Calendario {self.name}")
