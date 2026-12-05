# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Ícones dos ODS (gris/public/images/ods): do registro `ODS NN` ao arquivo `ods-NN.svg`."""

from __future__ import annotations

import re

import frappe

TOTAL_ODS = 17
_NUMERO = re.compile(r"(\d+)")


def imagem_ods(nome: str | None) -> str | None:
	"""URL do ícone oficial do ODS (`"ODS 04"` → `/assets/gris/images/ods/ods-04.svg`).

	Sem número de 1 a 17 no nome, não há ícone.
	"""
	achado = _NUMERO.search(nome or "")
	if not achado:
		return None
	numero = int(achado.group(1))
	if not 1 <= numero <= TOTAL_ODS:
		return None
	return f"/assets/gris/images/ods/ods-{numero:02d}.svg"


def ods_com_imagem(nomes: list[str]) -> list[frappe._dict]:
	"""ODS escolhidos, na ordem dada, com título e ícone (uma consulta só)."""
	nomes = [n for n in dict.fromkeys(nomes) if n]
	if not nomes:
		return []
	titulos = dict(
		frappe.get_all(
			"ODS Projeto", filters={"name": ("in", nomes)}, fields=["name", "titulo"], as_list=True
		)
	)
	return [frappe._dict(name=n, titulo=titulos.get(n) or n, imagem=imagem_ods(n)) for n in nomes]
