"""Mensagens da cobrança de atividades: um interruptor por mensagem na atividade.

O ``Financeiro da Atividade`` tinha um só "Enviar mensagens pelo WhatsApp" (``enviar_mensagens``)
para abertura, inclusão e encerramento. Agora são ``msg_abertura``, ``msg_inclusao`` e
``msg_encerramento``, que nascem ligados pelo padrão da coluna. A atividade que estava com as
mensagens desligadas continua com as três desligadas. A coluna antiga fica no banco (o Frappe
não apaga colunas) e deixa de ser lida.
"""

import frappe


def execute():
	if not frappe.db.has_column("Financeiro da Atividade", "enviar_mensagens"):
		return
	frappe.db.sql(
		"""
		UPDATE `tabFinanceiro da Atividade`
		SET msg_abertura = 0, msg_inclusao = 0, msg_encerramento = 0
		WHERE enviar_mensagens = 0
		"""
	)
