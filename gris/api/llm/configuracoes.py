"""Ações da tela Configuracoes LLM (Desk). Só System Manager.

Os erros do Axon voltam como dado (``{"ok": False, "erro": ...}``): no Desk, uma
exceção não tratada sempre abre o modal de erro, mesmo com ``silent``.
"""

from __future__ import annotations

import frappe
from frappe.utils import add_days

from .config import PROVEDOR_AXON, obter_config
from .orcamento import contas_ativas, limite_individual, limites_do_mes, situacao


def _exigir_gestor() -> None:
	frappe.only_for("System Manager")


@frappe.whitelist(methods=["POST"])
def testar_conexao() -> dict:
	_exigir_gestor()
	from .axon_admin import avaliar_chave, health, me

	cfg = obter_config()
	try:
		estado = health(cfg)
		sessao = me(cfg)
	except Exception as exc:
		return {"ok": False, "erro": str(exc)}
	faltando, avisos = avaliar_chave(sessao, cfg.axon_grupo)
	return {
		"ok": estado.get("status") != "down" and not faltando and not avisos,
		"status": estado.get("status"),
		"itens": estado.get("items") or [],
		"subject": sessao.get("subject"),
		"grupos": sessao.get("groups") or [],
		"escopos": sessao.get("scopes") or [],
		"escopos_faltando": faltando,
		"avisos": avisos,
	}


@frappe.whitelist(methods=["POST"])
def sincronizar_assistants_agora() -> dict:
	_exigir_gestor()
	from .axon_admin import sincronizar_assistants

	try:
		return {"ok": True, **sincronizar_assistants()}
	except Exception as exc:
		return {"ok": False, "erro": str(exc)}


@frappe.whitelist(methods=["POST"])
def sincronizar_usuarios_agora() -> dict:
	_exigir_gestor()
	cfg = obter_config()
	if not (cfg.axon_base_url and cfg.axon_api_key):
		return {"ok": False, "erro": "Preencha a URL base e a API key do Axon e salve antes de sincronizar."}
	frappe.enqueue("gris.api.llm.contas.sincronizar_usuarios", queue="long", timeout=1800)
	return {"ok": True}


@frappe.whitelist()
def resumo_do_mes() -> dict:
	_exigir_gestor()
	cfg = obter_config()
	inicio, fim = limites_do_mes()
	parametros = {"provedor": PROVEDOR_AXON, "inicio": inicio, "fim": fim}

	agregado = frappe.db.sql(
		"""
		select
			count(*) as chamadas,
			coalesce(sum(custo), 0) as gasto,
			sum(case when custo_conhecido = 0 and status = 'Sucesso' then 1 else 0 end) as sem_custo,
			sum(case when custo_parcial = 1 then 1 else 0 end) as parciais,
			sum(case when status = 'Erro' then 1 else 0 end) as erros
		from `tabUso de LLM`
		where provedor = %(provedor)s and creation >= %(inicio)s and creation < %(fim)s
		""",
		parametros,
		as_dict=True,
	)[0]

	por_usuario = frappe.db.sql(
		"""
		select usuario, coalesce(sum(custo), 0) as gasto, count(*) as chamadas
		from `tabUso de LLM`
		where provedor = %(provedor)s and creation >= %(inicio)s and creation < %(fim)s
		group by usuario
		order by gasto desc
		limit 10
		""",
		parametros,
		as_dict=True,
	)

	axon = None
	if cfg.axon_base_url and cfg.axon_api_key:
		from .axon_admin import me, uso

		try:
			relatorio = uso(cfg, de=inicio, ate=add_days(fim, -1), by="subject")
			# A chave com `keys` lê só o uso das chaves delegadas (o chat); com `admin`, tudo.
			todas_as_origens = "admin" in (me(cfg).get("scopes") or [])
			axon = {
				"total": relatorio.get("total_cost"),
				"incompleto": bool(relatorio.get("incomplete")),
				"todas_as_origens": todas_as_origens,
			}
		except Exception as exc:
			axon = {"erro": str(exc)}

	return {
		"provedor": cfg.provedor,
		"mes": inicio.strftime("%m/%Y"),
		"total": situacao(None, cfg) if cfg.axon_modo_limite != "Limite por usuário" else None,
		"modo": cfg.axon_modo_limite,
		"orcamento": cfg.axon_orcamento_mensal,
		"limite_individual": limite_individual(cfg),
		"contas_ativas": contas_ativas(),
		"agregado": agregado,
		"por_usuario": por_usuario,
		"axon": axon,
	}
