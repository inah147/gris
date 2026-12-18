"""Contribuição de quem sai do grupo.

Quem fica Inativo no grupo (``status_no_grupo``) deixa de contribuir, e o que
estava em aberto não é cobrado. A geração mensal e a emissão automática já
deixavam o inativo de fora, mas o resto ficava para trás: a cobrança seguia
"Ativa" no cadastro, o link pendente seguia recebendo lembretes pelo WhatsApp e
os meses em aberto seguiam como dívida na apuração.

Na inativação (``Associado.on_update``):

- a cobrança do cadastro passa a "Inativo" (feito no ``before_save`` do Associado);
- as cobranças de contribuição pendentes são canceladas — se o link for pago
  mesmo assim, o webhook aceita e lança a baixa, como em toda cancelada;
- os meses Em Aberto/Atrasado viram "Pago" com valor 0: somem do esperado e do
  saldo sem apagar o histórico. Os meses já pagos não mudam.

Voltar a ficar ativo não desfaz nada: a apuração aponta "Cadastrar" e a gestão
religa a cobrança.
"""

from __future__ import annotations

import frappe

from gris.api.financeiro.cobranca_contribuicao import (
	FINALIDADE_CONTRIBUICAO,
	STATUS_COBRANCA_PENDENTE,
	cancelar_cobranca,
)
from gris.utils.job_logger import obter_logger

STATUS_ABERTOS = ("Em Aberto", "Atrasado")


def encerrar_contribuicao(associado: str) -> dict:
	"""Cancela as cobranças pendentes e dispensa os meses em aberto de quem saiu."""
	pendentes = frappe.get_all(
		"Cobranca Infinitepay",
		filters={
			"associado": associado,
			"finalidade": FINALIDADE_CONTRIBUICAO,
			"status": STATUS_COBRANCA_PENDENTE,
		},
		pluck="name",
	)
	for nome in pendentes:
		cancelar_cobranca(nome)

	meses = frappe.get_all(
		"Pagamento Contribuicao Mensal",
		filters={"associado": associado, "status": ["in", STATUS_ABERTOS]},
		pluck="name",
	)
	for nome in meses:
		pagamento = frappe.get_doc("Pagamento Contribuicao Mensal", nome)
		pagamento.status = "Pago"
		pagamento.valor = 0
		pagamento.atrasou = 0
		pagamento.acrescimo_atraso = 0
		pagamento.save(ignore_permissions=True)

	if pendentes or meses:
		obter_logger("contribuicao_desligamento").info(
			f"{associado}: {len(pendentes)} cobrança(s) cancelada(s), {len(meses)} mês(es) dispensado(s)."
		)
	return {"cobrancas_canceladas": pendentes, "meses_dispensados": meses}
