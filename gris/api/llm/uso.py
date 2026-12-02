"""Registro de cada chamada de LLM no DocType "Uso de LLM".

O custo do Axon vem em ``x_axon.usage`` (string decimal em USD). Ele é convertido
com ``Decimal`` e só vira float na hora de gravar. Uma falha aqui nunca derruba a
chamada que gerou o registro.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

import frappe
from frappe.utils import cint

from .config import rotulo_funcionalidade

DOCTYPE = "Uso de LLM"


def custo_decimal(valor) -> Decimal | None:
	if valor is None or isinstance(valor, bool):
		return None
	try:
		return Decimal(str(valor))
	except (InvalidOperation, ValueError):
		return None


def interpretar_usage_axon(x_axon: dict | None) -> dict:
	"""Traduz ``x_axon.usage`` para os campos do Uso de LLM.

	- ``usage`` ausente ou ``cost`` nulo: custo desconhecido (0, custo_conhecido=0);
	- ``priced`` falso: custo parcial.
	"""
	usage = (x_axon or {}).get("usage") if isinstance(x_axon, dict) else None
	if not isinstance(usage, dict):
		return {"custo": 0.0, "custo_conhecido": 0, "custo_parcial": 0}

	custo = custo_decimal(usage.get("cost"))
	return {
		"input_tokens": cint(usage.get("input_tokens")),
		"output_tokens": cint(usage.get("output_tokens")),
		"chamadas": cint(usage.get("calls")),
		"custo": float(custo) if custo is not None else 0.0,
		"custo_conhecido": 1 if custo is not None else 0,
		"custo_parcial": 1 if custo is not None and usage.get("priced") is False else 0,
	}


def interpretar_usage_openrouter(data: dict | None) -> dict:
	usage = (data or {}).get("usage") if isinstance(data, dict) else None
	if not isinstance(usage, dict):
		return {"custo": 0.0, "custo_conhecido": 0, "custo_parcial": 0}

	custo = custo_decimal(usage.get("cost"))
	return {
		"input_tokens": cint(usage.get("prompt_tokens")),
		"output_tokens": cint(usage.get("completion_tokens")),
		"chamadas": 1,
		"custo": float(custo) if custo is not None else 0.0,
		"custo_conhecido": 1 if custo is not None else 0,
		"custo_parcial": 0,
	}


def registrar_uso(
	*,
	provedor: str,
	funcionalidade: str | None,
	usuario: str | None,
	assistant: str | None,
	status: str = "Sucesso",
	uso: dict | None = None,
	request_id: str | None = None,
	conversation_id: str | None = None,
	erro: str | None = None,
) -> str | None:
	try:
		doc = frappe.get_doc(
			{
				"doctype": DOCTYPE,
				"usuario": _usuario_valido(usuario),
				"provedor": provedor,
				"funcionalidade": rotulo_funcionalidade(funcionalidade),
				"assistant": (assistant or "")[:140] or None,
				"status": status,
				"request_id": request_id,
				"conversation_id": conversation_id,
				"erro": (erro or "")[:1000] or None,
				**(uso or {"custo": 0.0, "custo_conhecido": 0, "custo_parcial": 0}),
			}
		)
		# Registro de sistema: quem dispara a chamada (inclusive um job) não tem permissão de criar log.
		doc.insert(ignore_permissions=True)
		return doc.name
	except Exception:
		frappe.log_error(title="Falha ao registrar uso de LLM")
		return None


def _usuario_valido(usuario: str | None) -> str | None:
	if not usuario or usuario == "Guest":
		return None
	return usuario if frappe.db.exists("User", usuario) else None
