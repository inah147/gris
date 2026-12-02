# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Registro de uma chamada de LLM: quem pediu, para quê e quanto custou."""

import frappe
from frappe.model.document import Document


class UsodeLLM(Document):
	pass


def on_doctype_update():
	frappe.db.add_index("Uso de LLM", ["usuario", "creation"])
	frappe.db.add_index("Uso de LLM", ["provedor", "creation"])
