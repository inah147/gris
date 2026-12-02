"""Orçamento mensal de IA do Axon, controlado pelo Gris.

O Axon informa o custo de cada resposta, mas não tem limite em dinheiro. A soma
vem do log local (Uso de LLM), numa única query, e o mês é o calendário do sistema.
"""

from __future__ import annotations

import frappe
from frappe.query_builder.functions import Coalesce, Sum
from frappe.utils import add_months, get_first_day, getdate, nowdate

from .config import MODO_LIMITE_POR_USUARIO, PROVEDOR_AXON, ConfigLLM, obter_config
from .errors import LLMBudgetError


def limites_do_mes(referencia=None) -> tuple:
	"""Início do mês e início do mês seguinte (intervalo semiaberto, seguro para Datetime)."""
	inicio = get_first_day(getdate(referencia or nowdate()))
	return inicio, add_months(inicio, 1)


def gasto_do_mes(usuario: str | None = None, referencia=None) -> float:
	inicio, fim = limites_do_mes(referencia)
	uso = frappe.qb.DocType("Uso de LLM")
	consulta = (
		frappe.qb.from_(uso)
		.select(Coalesce(Sum(uso.custo), 0))
		.where((uso.provedor == PROVEDOR_AXON) & (uso.creation >= inicio) & (uso.creation < fim))
	)
	if usuario:
		consulta = consulta.where(uso.usuario == usuario)
	resultado = consulta.run()
	return float(resultado[0][0] or 0) if resultado else 0.0


def contas_ativas() -> int:
	return frappe.db.count("Conta Axon", {"ativa": 1})


def limite_individual(cfg: ConfigLLM) -> float:
	if cfg.axon_ratear_orcamento:
		return cfg.axon_orcamento_mensal / max(contas_ativas(), 1)
	return cfg.axon_limite_por_usuario


def situacao(usuario: str | None = None, cfg: ConfigLLM | None = None) -> dict:
	"""Estado do orçamento para quem pergunta.

	``limite`` 0 significa sem limite configurado. No modo por usuário, chamadas sem
	usuário (sistema) não têm limite individual.
	"""
	cfg = cfg or obter_config()
	por_usuario = cfg.axon_modo_limite == MODO_LIMITE_POR_USUARIO

	if por_usuario:
		limite = limite_individual(cfg) if usuario else 0.0
		gasto = gasto_do_mes(usuario) if usuario else 0.0
	else:
		limite = cfg.axon_orcamento_mensal
		gasto = gasto_do_mes()

	esgotado = bool(limite > 0 and gasto >= limite)
	return {
		"modo": cfg.axon_modo_limite,
		"limite": round(limite, 6),
		"gasto": round(gasto, 6),
		"restante": round(max(limite - gasto, 0.0), 6) if limite > 0 else None,
		"percentual": round(gasto / limite * 100, 1) if limite > 0 else None,
		"esgotado": esgotado,
		"bloqueado": esgotado and cfg.axon_bloquear_sem_orcamento,
		"mensagem": cfg.axon_mensagem_sem_orcamento if esgotado else None,
	}


def verificar_orcamento(usuario: str | None = None, cfg: ConfigLLM | None = None) -> dict:
	"""Levanta LLMBudgetError se o orçamento acabou e o bloqueio está ligado."""
	cfg = cfg or obter_config()
	estado = situacao(usuario, cfg)
	if estado["bloqueado"]:
		raise LLMBudgetError(cfg.axon_mensagem_sem_orcamento, code="orcamento_esgotado")
	return estado
