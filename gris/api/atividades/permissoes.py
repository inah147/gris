"""Quem vê e quem gere cada atividade do calendário.

Gerem a atividade os papéis que editam o calendário e os **coordenadores** nomeados nela
(o Associado ligado ao usuário). O financeiro vê as atividades com cobrança. As funções
``exigir_*`` levantam ``frappe.PermissionError`` e são a primeira linha de todo endpoint.

O coordenador não tem papel de DocType: quem grava por ele usa ``ignore_permissions=True``
**depois** de ``exigir_gerir`` (a checagem é esta, não a do DocType).
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint, today

from gris.api.acessos.permissoes import associado_do_usuario

PAPEIS_QUE_GEREM = frozenset({"Gestor Calendario", "Editor Calendario", "System Manager"})
PAPEIS_QUE_VEEM = PAPEIS_QUE_GEREM | {"Visualizador Calendario"}
PAPEIS_FINANCEIRO_GESTOR = frozenset({"Gestor Financeiro", "System Manager"})
PAPEIS_FINANCEIRO = PAPEIS_FINANCEIRO_GESTOR | {"Visualizador Financeiro"}


def _usuario(user: str | None) -> str:
	return (user or frappe.session.user or "").strip()


def papeis_do_usuario(user: str | None = None) -> set[str]:
	user = _usuario(user)
	if not user or user == "Guest":
		return set()
	return set(frappe.get_roles(user))


def _nome_da_atividade(atividade) -> str:
	return atividade if isinstance(atividade, str) else (atividade.get("name") or "")


def associado_coordenador(user: str | None = None) -> str | None:
	"""Name do Associado ativo do usuário, ou None."""
	associado = associado_do_usuario(_usuario(user))
	if not associado or associado.get("status_no_grupo") != "Ativo":
		return None
	return associado.name


def eh_coordenador(atividade, user: str | None = None) -> bool:
	nome = _nome_da_atividade(atividade)
	associado = associado_coordenador(user)
	if not nome or not associado:
		return False
	return bool(
		frappe.db.exists(
			"Calendario Coordenador",
			{"parenttype": "Calendario", "parent": nome, "associado": associado},
		)
	)


def atividades_que_coordena(user: str | None = None) -> list[str]:
	associado = associado_coordenador(user)
	if not associado:
		return []
	return frappe.get_all(
		"Calendario Coordenador",
		filters={"parenttype": "Calendario", "associado": associado},
		pluck="parent",
		distinct=True,
	)


def eh_gestor_do_calendario(user: str | None = None) -> bool:
	return bool(papeis_do_usuario(user) & PAPEIS_QUE_GEREM)


def eh_gestor_financeiro(user: str | None = None) -> bool:
	return bool(papeis_do_usuario(user) & PAPEIS_FINANCEIRO_GESTOR)


def eh_do_financeiro(user: str | None = None) -> bool:
	return bool(papeis_do_usuario(user) & PAPEIS_FINANCEIRO)


def _tem_cobranca(atividade) -> bool:
	if not isinstance(atividade, str) and atividade.get("tem_cobranca") is not None:
		return bool(cint(atividade.get("tem_cobranca")))
	return bool(cint(frappe.db.get_value("Calendario", _nome_da_atividade(atividade), "tem_cobranca")))


def pode_gerir_atividade(atividade, user: str | None = None) -> bool:
	return eh_gestor_do_calendario(user) or eh_coordenador(atividade, user)


def pode_ver_atividade(atividade, user: str | None = None) -> bool:
	if papeis_do_usuario(user) & PAPEIS_QUE_VEEM:
		return True
	if eh_coordenador(atividade, user):
		return True
	return eh_do_financeiro(user) and _tem_cobranca(atividade)


def pode_ver_pagamentos(atividade, user: str | None = None) -> bool:
	if not _tem_cobranca(atividade):
		return False
	return eh_do_financeiro(user) or pode_gerir_atividade(atividade, user)


def pode_ver_participantes(atividade, user: str | None = None) -> bool:
	"""Participantes (com telefones) ficam com quem gere e com o financeiro, se houver cobrança."""
	return pode_gerir_atividade(atividade, user) or pode_ver_pagamentos(atividade, user)


def pode_usar_mapas(user: str | None = None) -> bool:
	"""Busca de endereço: quem edita o calendário ou coordena alguma atividade."""
	return eh_gestor_do_calendario(user) or bool(atividades_que_coordena(user))


def coordena_atividade_futura(user: str | None = None) -> bool:
	"""Coordenador de alguma atividade que ainda não terminou (término ≥ hoje)."""
	associado = associado_coordenador(user)
	if not associado:
		return False
	return bool(
		frappe.get_all(
			"Calendario",
			filters=[
				["Calendario Coordenador", "associado", "=", associado],
				["termino", ">=", f"{today()} 00:00:00"],
			],
			limit=1,
			pluck="name",
		)
	)


def pode_ver_locais(user: str | None = None) -> bool:
	"""Locais e visitas técnicas: papéis do calendário e quem coordena atividade por vir."""
	return bool(papeis_do_usuario(user) & PAPEIS_QUE_VEEM) or coordena_atividade_futura(user)


def pode_editar_locais(user: str | None = None) -> bool:
	"""Criar e editar locais e visitas: quem edita o calendário ou coordena atividade por vir."""
	return eh_gestor_do_calendario(user) or coordena_atividade_futura(user)


def _negar(texto: str):
	frappe.throw(texto, frappe.PermissionError)


def _exigir_login():
	if _usuario(None) == "Guest":
		_negar(_("Entre no Gris para continuar."))


def exigir_login():
	_exigir_login()


def exigir_ver(atividade):
	_exigir_login()
	if not frappe.db.exists("Calendario", _nome_da_atividade(atividade)):
		frappe.throw(_("Atividade não encontrada."), frappe.DoesNotExistError)
	if not pode_ver_atividade(atividade):
		_negar(_("Você não tem acesso a esta atividade."))


def exigir_gerir(atividade):
	exigir_ver(atividade)
	if not pode_gerir_atividade(atividade):
		_negar(_("Só a coordenação da atividade e quem edita o calendário podem fazer isso."))


def exigir_participantes(atividade):
	exigir_ver(atividade)
	if not pode_ver_participantes(atividade):
		_negar(_("Você não tem acesso aos participantes desta atividade."))


def exigir_pagamentos(atividade):
	exigir_ver(atividade)
	if not pode_ver_pagamentos(atividade):
		_negar(_("Você não tem acesso aos pagamentos desta atividade."))


def exigir_gestor_financeiro():
	_exigir_login()
	if not eh_gestor_financeiro():
		_negar(_("Só o financeiro pode fazer isso."))


def exigir_mapas():
	_exigir_login()
	if not pode_usar_mapas():
		_negar(_("Você não pode buscar endereços."))


def exigir_ver_locais():
	_exigir_login()
	if not pode_ver_locais():
		_negar(_("Você não tem acesso aos locais de atividade."))


def exigir_editar_locais():
	_exigir_login()
	if not pode_editar_locais():
		_negar(
			_("Só quem edita o calendário ou coordena uma atividade por vir pode alterar locais e visitas.")
		)
