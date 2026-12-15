"""A pasta dos ofícios no Drive sai de Configurações de Atividades e vai para Configurações de Ofícios.

O campo antigo já não está no DocType, mas o valor continua em `tabSingles`: copia para
`Configuracoes de Oficios.pasta_drive` (se lá estiver vazio) e apaga a linha antiga.
"""

import frappe
from frappe.utils import cstr

ANTIGO = ("Configuracoes de Atividades", "pasta_oficios_drive")
NOVO = ("Configuracoes de Oficios", "pasta_drive")


def execute():
	frappe.reload_doc("gris", "doctype", "configuracoes_de_oficios")
	pasta = cstr(frappe.db.get_singles_dict(ANTIGO[0]).get(ANTIGO[1])).strip()
	if pasta and not cstr(frappe.db.get_singles_dict(NOVO[0]).get(NOVO[1])).strip():
		frappe.db.set_single_value(*NOVO, pasta)
	frappe.db.delete("Singles", {"doctype": ANTIGO[0], "field": ANTIGO[1]})
