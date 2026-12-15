"""Quem faz ofícios.

- Papel **Oficios** (e System Manager): qualquer ofício, com ou sem atividade.
- Quem gere uma atividade (papéis do calendário ou coordenação dela,
  `atividades.permissoes.pode_gerir_atividade`): os ofícios vinculados a ela.

Coordenador não tem papel nos DocTypes: as gravações usam ``ignore_permissions=True``
**depois** destas checagens (mesmo arranjo do resto do módulo de atividades).
"""

from __future__ import annotations

import frappe
from frappe import _

from gris.api.atividades import permissoes as atividades

PAPEL = "Oficios"
PAPEIS_DE_TUDO = frozenset({PAPEL, "System Manager"})


def eh_dos_oficios(user: str | None = None) -> bool:
	return bool(PAPEIS_DE_TUDO & atividades.papeis_do_usuario(user))


def pode_usar_oficios(user: str | None = None) -> bool:
	"""Vê a lista: papel Ofícios, quem edita o calendário ou coordena alguma atividade."""
	return (
		eh_dos_oficios(user)
		or atividades.eh_gestor_do_calendario(user)
		or bool(atividades.atividades_que_coordena(user))
	)


def pode_criar_sem_atividade(user: str | None = None) -> bool:
	return eh_dos_oficios(user)


def pode_mexer(atividade: str | None, user: str | None = None) -> bool:
	"""Ver e editar um ofício (ou criar um) com esta atividade (ou sem nenhuma)."""
	if eh_dos_oficios(user):
		return True
	return bool(atividade) and atividades.pode_gerir_atividade(atividade, user)


def exigir_login() -> None:
	if (frappe.session.user or "Guest") == "Guest":
		frappe.throw(_("Entre no Gris para continuar."), frappe.PermissionError)


def exigir_oficios() -> None:
	exigir_login()
	if not pode_usar_oficios():
		frappe.throw(
			_("Ofícios são do papel Ofícios, da coordenação das atividades e de quem edita o calendário."),
			frappe.PermissionError,
		)


def exigir_mexer(atividade: str | None) -> None:
	exigir_login()
	if pode_mexer(atividade):
		return
	if not atividade:
		frappe.throw(
			_("Ofício sem atividade é do papel Ofícios. Vincule uma atividade que você coordena."),
			frappe.PermissionError,
		)
	frappe.throw(_("Você não gere esta atividade."), frappe.PermissionError)


def filtro_da_lista(user: str | None = None) -> dict:
	"""Filtros de `frappe.get_all` com os ofícios que a pessoa pode abrir."""
	if eh_dos_oficios(user):
		return {}
	if atividades.eh_gestor_do_calendario(user):
		return {"atividade": ["is", "set"]}
	return {"atividade": ["in", atividades.atividades_que_coordena(user) or [""]]}
