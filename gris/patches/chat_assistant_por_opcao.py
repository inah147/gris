"""Leva o assistant único do chat (``axon_assistant_chat``) para a opção certa do seletor.

O chat passou a ter duas opções, cada uma com o seu assistant. O valor antigo vai para
"Dados internos" se o assistant usa o MCP do Gris por pessoa, e para "Escotismo" nos
outros casos (o ``scouting``, com o acervo). Não sobrescreve opção já preenchida.
"""

import frappe

DOCTYPE = "Configuracoes LLM"


def execute():
	# get_value em Singles ordena por "modified", coluna que essa tabela não tem.
	singles = frappe.qb.DocType("Singles")
	linha = (
		frappe.qb.from_(singles)
		.select(singles.value)
		.where((singles.doctype == DOCTYPE) & (singles.field == "axon_assistant_chat"))
		.run()
	)
	antigo = linha[0][0] if linha else None
	if not antigo:
		return
	delegado = frappe.db.exists("Assistant Axon", antigo) and frappe.db.get_value(
		"Assistant Axon", antigo, "mcp_delegado_endpoint"
	)
	campo = "axon_assistant_chat_interno" if delegado else "axon_assistant_chat_escotismo"
	if not frappe.db.get_single_value(DOCTYPE, campo):
		frappe.db.set_single_value(DOCTYPE, campo, antigo)
	frappe.db.delete("Singles", {"doctype": DOCTYPE, "field": "axon_assistant_chat"})
