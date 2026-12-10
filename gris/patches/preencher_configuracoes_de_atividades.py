"""Grava os padrões de Configurações de Atividades e de Localização.

Single que nunca foi salvo não tem o `default` gravado: o Desk mostra 0 no raio e nos
interruptores. Só preenche o que está vazio.
"""

import frappe

PADROES = {
	"Configuracoes de Atividades": {
		"raio_busca_km": 15,
		"msg_abertura_pagamento": 1,
		"msg_participante_incluido": 1,
		"msg_encerramento_financeiro": 1,
		"carteira_recebimento": "Infinitepay",
	},
	"Configuracoes de Localizacao": {"habilitar_google_maps": 0, "limite_diario_chamadas": 0},
}


def execute():
	for doctype, padroes in PADROES.items():
		atuais = frappe.db.get_singles_dict(doctype)
		faltando = {campo: valor for campo, valor in padroes.items() if atuais.get(campo) in (None, "")}
		if faltando.get("carteira_recebimento") and not frappe.db.exists(
			"Carteira", faltando["carteira_recebimento"]
		):
			faltando.pop("carteira_recebimento")
		if faltando:
			frappe.db.set_single_value(doctype, faltando)
	# O raio foi de Configurações de Localização para cá; o valor antigo não serve mais.
	frappe.db.delete("Singles", {"doctype": "Configuracoes de Localizacao", "field": "raio_busca_km"})
