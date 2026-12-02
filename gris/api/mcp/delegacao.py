"""MCP do Gris usado pelo Axon com a identidade de cada pessoa (ADR-055 do Axon).

O Axon não faz fluxo OAuth: quem chama obtém o token e o Axon só o repassa ao servidor
MCP. Aqui o Gris é as duas pontas. A pessoa já está logada, então o Gris emite para ela
um OAuth Bearer Token curto, com escopo ``gris.mcp``, e o manda em
``X-Axon-MCP-Authorization``. Cada ``tools/list`` e ``tools/call`` que o Axon faz no
endpoint MCP chega autenticado como essa pessoa, e o ``registry`` aplica os papéis dela.

- O token vale só pelo tempo da resposta: é revogado quando o stream ou a tarefa
  termina, e os vencidos são apagados por ``limpar_tokens_vencidos``.
- Fora do endpoint MCP, um token só com ``gris.mcp`` é recusado
  (``gris.api.mcp.oauth.restringir_token_mcp_ao_endpoint``).
- O token só sai se o assistant anunciou a delegação para o endpoint MCP deste site.
  Endereço diferente ou versão desconhecida falham fechado.

Configuração do lado do Axon: MCP_CLAUDE.md, seção "Axon: MCP por pessoa".
"""

from __future__ import annotations

from urllib.parse import urlsplit

import frappe
from frappe.utils import add_to_date, get_url, now_datetime

from gris.api.llm.errors import LLMConfigurationError
from gris.api.mcp.oauth import CAMINHO_MCP, ESCOPO_MCP

NOME_CLIENTE = "Axon — MCP delegado"
DOCTYPE_TOKEN = "OAuth Bearer Token"
VERSAO_PROTOCOLO = 1
# Cobre o gris-tools mais lento medido (cerca de 7 min); o token é revogado ao fim da resposta.
VALIDADE_SEGUNDOS = 15 * 60
CABECALHO = "X-Axon-MCP-Authorization"


def endpoint_do_mcp() -> str:
	# get_url e não get_server_url: as tarefas rodam em worker, sem requisição.
	return get_url(CAMINHO_MCP)


def _normalizar(url: str | None) -> tuple[str, str, str]:
	partes = urlsplit((url or "").strip())
	return partes.scheme.lower(), partes.netloc.lower(), partes.path.rstrip("/")


def delegacao_do_assistant(assistant: str | None) -> dict | None:
	"""O que a última sincronização viu em ``x_axon.mcp_delegation``, ou None."""
	if not assistant:
		return None
	valores = frappe.db.get_value(
		"Assistant Axon",
		assistant,
		["mcp_delegado_alias", "mcp_delegado_endpoint", "mcp_delegado_versao"],
		as_dict=True,
	)
	if not valores or not valores.mcp_delegado_endpoint:
		return None
	return {
		"alias": valores.mcp_delegado_alias,
		"endpoint": valores.mcp_delegado_endpoint,
		"versao": valores.mcp_delegado_versao,
	}


def exigir_destino_confiavel(assistant: str, delegacao: dict) -> None:
	"""Só manda o token para o endpoint MCP deste site, no protocolo conhecido."""
	if delegacao.get("versao") != VERSAO_PROTOCOLO:
		raise LLMConfigurationError(
			f"O assistant {assistant} anuncia MCP delegado na versão {delegacao.get('versao')}; "
			f"o Gris só conhece a versão {VERSAO_PROTOCOLO}."
		)
	if _normalizar(delegacao.get("endpoint")) != _normalizar(endpoint_do_mcp()):
		raise LLMConfigurationError(
			f"O assistant {assistant} delega o MCP para {delegacao.get('endpoint')}, que não é o "
			f"endpoint deste site ({endpoint_do_mcp()}). O token da pessoa não foi enviado."
		)


def _cliente_oauth() -> str:
	nome = frappe.db.get_value("OAuth Client", {"app_name": NOME_CLIENTE}, "name", order_by="creation asc")
	if nome:
		return nome
	# Cliente técnico: só serve de dono dos tokens que o Gris emite; ninguém faz o fluxo de
	# autorização por ele, então o redirect é o próprio site.
	doc = frappe.get_doc(
		{
			"doctype": "OAuth Client",
			"app_name": NOME_CLIENTE,
			"scopes": ESCOPO_MCP,
			"redirect_uris": get_url(),
			"default_redirect_uri": get_url(),
			"grant_type": "Authorization Code",
			"response_type": "Code",
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def emitir_token(usuario: str | None) -> str:
	"""Token curto da própria pessoa. Quem chama precisa dar commit antes de acionar o Axon."""
	if not usuario or usuario == "Guest":
		raise LLMConfigurationError(
			"Este assistant consulta o Gris com as permissões de quem pediu, e o pedido chegou sem usuário."
		)
	token = frappe.generate_hash(length=48)
	# O Gris emite o token para o próprio usuário da sessão; o DocType é só de System Manager.
	frappe.get_doc(
		{
			"doctype": DOCTYPE_TOKEN,
			"access_token": token,
			"client": _cliente_oauth(),
			"user": usuario,
			"scopes": ESCOPO_MCP,
			"expires_in": VALIDADE_SEGUNDOS,
			"expiration_time": add_to_date(now_datetime(), seconds=VALIDADE_SEGUNDOS),
			"status": "Active",
		}
	).insert(ignore_permissions=True)
	return token


def revogar_token(token: str | None) -> None:
	if token and frappe.db.exists(DOCTYPE_TOKEN, token):
		frappe.db.set_value(DOCTYPE_TOKEN, token, "status", "Revoked", update_modified=False)


def cabecalhos(token: str) -> dict:
	"""O Axon só aceita o header em pedido efêmero, sem ``conversation_id``."""
	return {CABECALHO: f"Bearer {token}", "x-axon-store": "false"}


def limpar_tokens_vencidos() -> None:
	"""Diário: apaga os tokens deste cliente que já venceram."""
	cliente = frappe.db.get_value("OAuth Client", {"app_name": NOME_CLIENTE}, "name")
	if not cliente:
		return
	frappe.db.delete(
		DOCTYPE_TOKEN,
		{"client": cliente, "expiration_time": ("<", add_to_date(now_datetime(), days=-1))},
	)
