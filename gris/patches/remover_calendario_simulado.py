"""Remove o calendário simulado: a edição agora é direto no calendário oficial.

Os eventos simulados que nunca foram conciliados são descartados (decisão de 08/12/2026);
a contagem vai para o log da migração.
"""

import frappe


def execute():
	if frappe.db.table_exists("Calendario Simulado"):
		total = frappe.db.count("Calendario Simulado")
		pendentes = frappe.db.count("Calendario Simulado", {"conciliado": 0})
		print(f"Calendario Simulado: {total} eventos removidos, {pendentes} nunca conciliados.")

	if frappe.db.exists("DocType", "Calendario Simulado"):
		frappe.delete_doc("DocType", "Calendario Simulado", force=1, ignore_missing=True)

	frappe.db.sql_ddl("DROP TABLE IF EXISTS `tabCalendario Simulado`")
