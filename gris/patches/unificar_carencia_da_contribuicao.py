from __future__ import annotations

import frappe

# A carência da contribuição deixou de depender do tipo de registro: todo associado
# paga o registro no mês do ingresso, compra o uniforme no seguinte e só contribui
# a partir do terceiro. Os campos `meses_carencia_provisorio` e
# `meses_carencia_definitivo` deram lugar a um só, `meses_carencia`, que nasce
# vazio; grava o padrão para a tela mostrar o que a apuração já usa. Quem já
# gravou um valor no campo novo não é tocado.
DOCTYPE = "Configuracoes Contribuicao Mensal"
CAMPO = "meses_carencia"
PADRAO = 2


def execute():
	if frappe.db.get_singles_dict(DOCTYPE).get(CAMPO) in (None, ""):
		frappe.db.set_single_value(DOCTYPE, CAMPO, PADRAO)
