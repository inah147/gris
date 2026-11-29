"""Quem gerencia o mural de recados.

O papel `Gestor de Recados` é concedido pelo portal de acessos (/acessos), como os
demais papéis do Gris. A checagem é do papel e não só da permissão do DocType: depois
dela, cada gravação ainda passa pela permissão do DocType, sem `ignore_permissions`.
"""

from __future__ import annotations

import frappe
from frappe import _

from gris.api.recados.constantes import ROLE_GESTOR, ROLE_SYSTEM_MANAGER


def pode_gerir(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if not user or user == "Guest":
		return False
	return bool({ROLE_GESTOR, ROLE_SYSTEM_MANAGER} & set(frappe.get_roles(user)))


def garantir_gestor() -> None:
	if not pode_gerir():
		frappe.throw(_("Apenas a gestão de recados pode alterar o mural."), frappe.PermissionError)
