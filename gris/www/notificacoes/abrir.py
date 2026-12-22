# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""``/notificacoes/abrir/<name>``: marca a notificação como lida e leva ao destino dela.

É o link de cada item da central e do push. Só o dono abre: de outra pessoa (ou inexistente)
dá 404, sem revelar se existe. O destino é revalidado como caminho interno na hora de
redirecionar; sem destino, volta para a central com o item em destaque.
"""

from urllib.parse import quote

import frappe
from frappe import _

from gris.api.notificacoes.central import marcar_como_lida
from gris.utils import notificacoes as central

no_cache = 1
sitemap = 0


def _redirecionar(destino: str) -> None:
	frappe.local.flags.redirect_location = destino
	# 302: o destino depende da notificação e da sessão; 301 o navegador guardaria.
	raise frappe.Redirect(302)


def _destino(link: str | None, name: str) -> str:
	try:
		destino = central.link_interno(link)
	except ValueError:
		destino = None
	return destino or f"/notificacoes?n={quote(name)}"


def get_context(context):
	name = (frappe.form_dict.get("name") or "").strip()
	usuario = frappe.session.user
	if usuario == "Guest":
		_redirecionar(f"/login?redirect-to={quote(f'/notificacoes/abrir/{name}', safe='')}")

	if not name or not central.central_habilitada():
		frappe.throw(_("Página indisponível"), frappe.PageDoesNotExistError)

	link = frappe.db.get_value(central.DOCTYPE, {"name": name, "usuario": usuario}, "link")
	if not marcar_como_lida(name, usuario):
		frappe.throw(_("Página indisponível"), frappe.PageDoesNotExistError)

	# GET não grava por padrão no Frappe: marcar como lida é o efeito esperado deste link.
	frappe.local.flags.commit = True
	_redirecionar(_destino(link, name))
