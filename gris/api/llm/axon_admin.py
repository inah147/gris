"""Chamadas administrativas ao Axon (/admin/v1 e /private/v1), feitas com a chave do sistema."""

from __future__ import annotations

import frappe
import requests
from frappe.utils import cint, now_datetime

from .config import ConfigLLM, obter_config
from .errors import LLMRequestError
from .providers.axon import erro_da_resposta, headers, url


def _req(
	cfg: ConfigLLM, metodo: str, caminho: str, *, payload=None, params=None, aceitar=()
) -> requests.Response:
	cfg.exigir_axon()
	try:
		response = requests.request(
			metodo,
			url(cfg, caminho),
			headers=headers(cfg.axon_api_key),
			json=payload,
			params=params,
			timeout=cfg.axon_timeout,
		)
	except requests.RequestException as exc:
		raise LLMRequestError("Falha de conexão ao consultar o Axon.") from exc
	if response.status_code >= 400 and response.status_code not in aceitar:
		raise erro_da_resposta(response)
	return response


def _seg(valor: str) -> str:
	return requests.utils.quote(valor, safe="")


def me(cfg: ConfigLLM) -> dict:
	return _req(cfg, "GET", "/admin/v1/me").json()


def servico_da_chave(sessao: dict) -> str | None:
	"""``gris`` para a chave ``svc:gris``; None se a chave não for de sistema.

	A chave de sistema com o escopo ``keys`` só emite chaves delegadas ``user:<servico>/<id>``.
	"""
	subject = str(sessao.get("subject") or "")
	if not subject.startswith("svc:"):
		return None
	return subject.removeprefix("svc:") or None


def avaliar_chave(sessao: dict, grupo: str | None) -> tuple[list[str], list[str]]:
	"""Confere se a chave do sistema serve ao Gris. Devolve ``(faltando, avisos)``.

	- ``inference``: tarefas em segundo plano e lista de assistants.
	- ``keys`` (ou ``admin``): emitir a chave delegada de cada pessoa e ler o uso.
	- ``users`` (ou ``admin``): criar a conta da pessoa no Axon.
	"""
	escopos = set(sessao.get("scopes") or [])
	# `admin` cobre keys e users, mas não inference: a inferência pede o escopo próprio.
	faltando = [] if "inference" in escopos else ["inference"]
	faltando += [e for e in ("keys", "users") if e not in escopos and "admin" not in escopos]

	avisos = []
	if not servico_da_chave(sessao):
		avisos.append(
			"A chave precisa ser de sistema (svc:…): só ela emite as chaves delegadas user:<sistema>/<pessoa>."
		)
	if grupo and grupo not in (sessao.get("groups") or []):
		avisos.append(
			f"A chave não está no grupo {grupo}. A chave delegada só recebe grupos que a chave do sistema "
			f"tem, então assistants liberados para group:{grupo} vão recusar as pessoas."
		)
	return faltando, avisos


def health(cfg: ConfigLLM) -> dict:
	# 503 também traz o corpo com os itens: é um estado, não um erro de chamada.
	response = _req(cfg, "GET", "/private/v1/health", aceitar=(503,))
	return response.json()


def listar_modelos(cfg: ConfigLLM) -> list[dict]:
	data = _req(cfg, "GET", "/private/v1/models").json()
	return [item for item in (data.get("data") or []) if isinstance(item, dict) and item.get("id")]


def obter_usuario(cfg: ConfigLLM, username: str) -> dict | None:
	response = _req(cfg, "GET", f"/admin/v1/users/{_seg(username)}", aceitar=(404,))
	return None if response.status_code == 404 else response.json()


def criar_usuario(cfg: ConfigLLM, *, username: str, email: str, nome: str, grupos: list[str]) -> dict | None:
	"""Cria a conta. Devolve None em 409 (nome já usado no Axon)."""
	response = _req(
		cfg,
		"POST",
		"/admin/v1/users",
		payload={"username": username, "email": email, "name": nome, "groups": grupos},
		aceitar=(409,),
	)
	return None if response.status_code == 409 else (response.json() or {}).get("account")


def ativar_usuario(cfg: ConfigLLM, username: str) -> None:
	_req(cfg, "POST", f"/admin/v1/users/{_seg(username)}/enable", aceitar=(409,))


def desativar_usuario(cfg: ConfigLLM, username: str) -> None:
	_req(cfg, "POST", f"/admin/v1/users/{_seg(username)}/disable", aceitar=(404, 409))


def adicionar_ao_grupo(cfg: ConfigLLM, username: str, grupo: str) -> None:
	_req(cfg, "PUT", f"/admin/v1/users/{_seg(username)}/groups/{_seg(grupo)}")


def garantir_grupo(cfg: ConfigLLM, grupo: str) -> None:
	data = _req(cfg, "GET", "/admin/v1/groups").json()
	nomes = {item.get("name") for item in (data.get("data") or []) if isinstance(item, dict)}
	if grupo not in nomes:
		_req(cfg, "POST", "/admin/v1/groups", payload={"name": grupo}, aceitar=(409,))


def criar_chave(cfg: ConfigLLM, *, subject: str, grupos: list[str], rotulo: str) -> dict:
	"""Emite a chave pessoal. Pela chave delegada, só ``user:<servico>/<id>`` com ``inference``."""
	return _req(
		cfg,
		"POST",
		"/admin/v1/keys",
		payload={"subject": subject, "groups": grupos, "label": rotulo, "scopes": ["inference"]},
	).json()


def revogar_chave(cfg: ConfigLLM, key_id: str) -> None:
	_req(cfg, "DELETE", f"/admin/v1/keys/{_seg(key_id)}", aceitar=(404,))


def uso(cfg: ConfigLLM, *, de, ate, by: str = "subject", subject: str | None = None) -> dict:
	params = {"from": str(de), "to": str(ate), "by": by}
	if subject:
		params["subject"] = subject
	return _req(cfg, "GET", "/admin/v1/usage", params=params).json()


def sincronizar_assistants(cfg: ConfigLLM | None = None) -> dict:
	"""Espelha GET /private/v1/models no DocType Assistant Axon. Os que sumiram ficam indisponíveis."""
	cfg = cfg or obter_config()
	modelos = listar_modelos(cfg)
	agora = now_datetime()
	vistos = set()

	for item in modelos:
		nome = str(item["id"])[:140]
		extra = item.get("x_axon") if isinstance(item.get("x_axon"), dict) else {}
		delegacao = extra.get("mcp_delegation") if isinstance(extra.get("mcp_delegation"), dict) else {}
		valores = {
			"descricao": extra.get("description"),
			"modelo_geracao": extra.get("generation"),
			"ativo": 1,
			"sincronizado_em": agora,
			# Sem delegação, os três ficam vazios: o chat volta a guardar a conversa no Axon.
			"mcp_delegado_alias": str(delegacao.get("alias") or "")[:140] or None,
			"mcp_delegado_endpoint": str(delegacao.get("endpoint") or "")[:500] or None,
			"mcp_delegado_versao": cint(delegacao.get("version")),
		}
		vistos.add(nome)
		if frappe.db.exists("Assistant Axon", nome):
			frappe.db.set_value("Assistant Axon", nome, valores)
		else:
			# Espelho de sistema mantido pela sincronização; só System Manager vê o DocType.
			frappe.get_doc({"doctype": "Assistant Axon", "assistant": nome, **valores}).insert(
				ignore_permissions=True
			)

	sumidos = frappe.get_all("Assistant Axon", filters={"ativo": 1}, pluck="name")
	for nome in sumidos:
		if nome not in vistos:
			frappe.db.set_value("Assistant Axon", nome, "ativo", 0)

	return {"total": len(vistos), "indisponiveis": len([n for n in sumidos if n not in vistos])}
