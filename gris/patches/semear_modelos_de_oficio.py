"""Cria os quatro modelos de ofício das atividades (acampamento, excursão, espaço público e
autoridades). Só cria o que falta: texto editado no Desk nunca é sobrescrito."""

import frappe

from gris.api.atividades.oficios_padrao import MODELOS


def execute():
	frappe.reload_doc("gris", "doctype", "modelo_de_oficio")
	frappe.reload_doc("gris", "doctype", "oficio")
	for modelo in MODELOS:
		if frappe.db.exists("Modelo de Oficio", modelo["titulo"]):
			continue
		frappe.get_doc({"doctype": "Modelo de Oficio", "ativo": 1, **modelo}).insert(ignore_permissions=True)
