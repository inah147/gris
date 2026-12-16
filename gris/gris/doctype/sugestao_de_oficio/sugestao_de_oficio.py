# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Registro de um pedido ao assistente de redação dos ofícios (`gris.api.oficios.assistente`).

Sem tela no portal: a tela dos ofícios lê a sugestão pela API, que confere o dono.
"""

import frappe
from frappe.model.document import Document


class SugestaodeOficio(Document):
	pass


def on_doctype_update():
	frappe.db.add_index("Sugestao de Oficio", ["usuario", "situacao", "creation"])
