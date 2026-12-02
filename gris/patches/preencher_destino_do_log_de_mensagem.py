"""Preenche `Log de Mensagem.destino` nas linhas de antes da fila de envio.

A fila (``gris.utils.whatsapp_fila``) separa contato frio de conhecido pelo ``destino``, o
número no formato da Evolution: quem já leu mensagem do GRIS nos últimos 120 dias é conhecido.
Sem o backfill, toda família que leu as cobranças de novembro contaria como contato frio, e
os tetos de frios segurariam a fila à toa.
"""

from __future__ import annotations

import frappe


def execute():
	if not frappe.db.has_column("Log de Mensagem", "destino"):
		return

	from gris.utils.whatsapp import _destino

	linhas = frappe.get_all(
		"Log de Mensagem",
		filters={"destino": ["in", ["", None]], "destinatario_numero": ["is", "set"]},
		fields=["name", "destinatario_numero"],
		limit_page_length=0,
	)
	por_destino: dict[str, list[str]] = {}
	for linha in linhas:
		por_destino.setdefault(_destino(linha.destinatario_numero), []).append(linha.name)

	for destino, nomes in por_destino.items():
		if not destino:
			continue
		frappe.db.sql(
			"UPDATE `tabLog de Mensagem` SET `destino` = %s WHERE `name` IN %s",
			(destino, tuple(nomes)),
		)
