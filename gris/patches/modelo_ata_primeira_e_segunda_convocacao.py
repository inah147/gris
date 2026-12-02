"""Modelo de ata: a abertura passa a citar a primeira e a segunda convocação.

A primeira convocação é o horário do edital; a segunda, o horário em que a sessão de fato
começou. Só troca o trecho antigo do modelo padrão: modelo personalizado sem ele fica como está.
"""

import frappe

from gris.api.assembleias import constantes as c

DOCTYPE = c.DOCTYPE_CONFIGURACOES


def execute():
	modelo = frappe.db.get_single_value(DOCTYPE, "modelo_ata") or ""
	if c.ABERTURA_ATA_ANTIGA not in modelo:
		return
	frappe.db.set_single_value(
		DOCTYPE, "modelo_ata", modelo.replace(c.ABERTURA_ATA_ANTIGA, c.ABERTURA_ATA), update_modified=False
	)
