# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Apoio dos testes de LLM/Axon: respostas HTTP falsas e configuração do provedor."""

from __future__ import annotations

import json

import frappe

PAPEL = "Usuário Assistente IA"
ASSISTANTS = ("zz-chat", "zz-resumos")


class RespostaFalsa:
	def __init__(self, status=200, corpo=None, headers=None, linhas=None):
		self.status_code = status
		self._corpo = corpo
		self.headers = headers or {}
		self._linhas = linhas or []
		self.fechada = False

	@property
	def text(self):
		return json.dumps(self._corpo) if self._corpo is not None else ""

	def json(self):
		if self._corpo is None:
			raise ValueError("sem corpo")
		return self._corpo

	def iter_lines(self, chunk_size=512, decode_unicode=False):
		yield from self._linhas

	def close(self):
		self.fechada = True


def resposta_axon(conteudo="Olá", usage=None, request_id="req-1"):
	x_axon = {"request_id": request_id}
	if usage is not None:
		x_axon["usage"] = usage
	return RespostaFalsa(
		corpo={
			"id": "chatcmpl-1",
			"object": "chat.completion",
			"choices": [
				{"index": 0, "message": {"role": "assistant", "content": conteudo}, "finish_reason": "stop"}
			],
			"x_axon": x_axon,
		}
	)


def erro_axon(status, code="x", message="falhou", retry_after=None):
	headers = {"Retry-After": str(retry_after)} if retry_after is not None else {}
	return RespostaFalsa(
		status=status,
		corpo={"error": {"message": message, "type": "api_error", "param": None, "code": code}},
		headers=headers,
	)


def linhas_sse(*chunks):
	linhas = []
	for chunk in chunks:
		linhas.append("data: " + json.dumps(chunk))
		linhas.append("")
	linhas.append("data: [DONE]")
	return linhas


def configurar(**valores):
	"""Liga o Axon com assistants de teste. Valores extras sobrescrevem os padrões."""
	for nome in ASSISTANTS:
		if not frappe.db.exists("Assistant Axon", nome):
			frappe.get_doc({"doctype": "Assistant Axon", "assistant": nome, "ativo": 1}).insert(
				ignore_permissions=True
			)
	if not frappe.db.exists("Role", PAPEL):
		frappe.get_doc({"doctype": "Role", "role_name": PAPEL, "desk_access": 0}).insert(
			ignore_permissions=True
		)

	doc = frappe.get_single("Configuracoes LLM")
	doc.update(
		{
			"provedor": "Axon",
			"api_key": "sk-or-teste",
			"modelo": "openai/gpt-4o-mini",
			"openrouter_modelo_fallback": "openai/gpt-4o-mini-reserva",
			"axon_base_url": "http://axon.teste",
			"axon_api_key": "axn_0123456789abcdef_segredo",
			"axon_timeout": 10,
			"axon_timeout_tarefas": 20,
			"axon_papel_usuarios": PAPEL,
			"axon_grupo": "gris",
			"axon_modo_limite": "Limite total",
			"axon_orcamento_mensal": 0,
			"axon_ratear_orcamento": 0,
			"axon_limite_por_usuario": 0,
			"axon_bloquear_sem_orcamento": 1,
			"axon_fallback_openrouter": 0,
			"axon_mensagem_sem_orcamento": "Acabou o orçamento.",
			"axon_assistant_chat_interno": "zz-chat",
			"axon_assistant_chat_escotismo": "zz-resumos",
			"axon_assistant_resumo_festa": "zz-resumos",
			"axon_assistant_revisao_tap": "zz-resumos",
			"axon_assistant_avaliacao_projeto": "zz-resumos",
			"axon_assistant_entrevista": "zz-resumos",
			"axon_assistant_ata": "zz-resumos",
			**valores,
		}
	)
	doc.save(ignore_permissions=True)
	return doc


def criar_usuario(email: str, com_papel: bool = True) -> str:
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "ZZ Axon",
				"send_welcome_email": 0,
				"user_type": "Website User",
			}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	if com_papel:
		user.add_roles(PAPEL)
	return email


def uso(custo: float, usuario: str | None = None, provedor: str = "Axon") -> str:
	doc = frappe.get_doc(
		{
			"doctype": "Uso de LLM",
			"usuario": usuario,
			"provedor": provedor,
			"funcionalidade": "Chat",
			"status": "Sucesso",
			"custo": custo,
			"custo_conhecido": 1,
		}
	).insert(ignore_permissions=True)
	return doc.name


def limpar_uso() -> None:
	frappe.db.delete("Uso de LLM")
