"""Abertura geral e Sem atividade nunca têm lista de participantes nem cobrança.

O campo `tem_participantes` nasce com padrão 1 em todas as linhas antigas; aqui ele volta a 0
nos dois tipos que nunca têm lista (regra "O que a atividade usa", docs/specs/atividades).
"""

import frappe


def execute():
	frappe.db.sql(
		"""UPDATE `tabCalendario` SET `tem_participantes` = 0, `tem_cobranca` = 0
		WHERE `abertura_geral` = 1 OR `sem_atividade` = 1"""
	)
