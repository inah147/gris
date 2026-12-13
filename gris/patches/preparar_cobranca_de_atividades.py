"""Cobrança das atividades (fase 6): categorias do extrato e o Financeiro das que já cobram.

Cria as categorias de transação "Atividades — recebimento" e "Atividades — repasse" se não
existirem e as grava em Configurações de Atividades quando o campo está vazio. Atividade que
já tinha "Cobrança pelo Gris" ligada ganha o seu ``Financeiro da Atividade`` em Rascunho.
"""

import frappe

CATEGORIAS = {
	"categoria_credito_atividade": (
		"Atividades — recebimento",
		"Pagamentos de atividades do calendário recebidos pela InfinitePay.",
	),
	"categoria_repasse_atividade": (
		"Atividades — repasse",
		"Repasse do dinheiro de uma atividade da InfinitePay para a seção ou a conta de destino.",
	),
}


def execute():
	from gris.api.atividades.cobranca import garantir_financeiro

	atuais = frappe.db.get_singles_dict("Configuracoes de Atividades")
	faltando = {}
	for campo, (nome, descricao) in CATEGORIAS.items():
		if not frappe.db.exists("Categoria de Transacao", nome):
			frappe.get_doc(
				{"doctype": "Categoria de Transacao", "nome": nome, "desscrição": descricao}
			).insert(ignore_permissions=True)
		if not atuais.get(campo):
			faltando[campo] = nome
	if faltando:
		frappe.db.set_single_value("Configuracoes de Atividades", faltando)

	for atividade in frappe.get_all("Calendario", filters={"tem_cobranca": 1}, pluck="name"):
		garantir_financeiro(atividade)
