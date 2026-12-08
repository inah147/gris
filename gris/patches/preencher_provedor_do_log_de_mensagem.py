"""Marca como Evolution as linhas do Log de Mensagem de antes da API oficial da Meta.

A fila cadenciada (``gris.utils.whatsapp_fila``) só olha as linhas que não são da Meta, e a
conciliação de entrega pela Evolution também. Sem o backfill, as linhas antigas com o campo
vazio continuariam valendo; o patch só deixa o histórico explícito para os filtros da lista.
"""

from __future__ import annotations

import frappe


def execute():
	if not frappe.db.has_column("Log de Mensagem", "provedor"):
		return
	frappe.db.sql(
		"UPDATE `tabLog de Mensagem` SET `provedor` = 'Evolution' WHERE IFNULL(`provedor`, '') = ''"
	)
