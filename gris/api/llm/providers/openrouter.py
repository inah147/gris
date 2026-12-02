"""Provedor OpenRouter: o cliente original do Gris, com o fallback de 429 centralizado."""

from __future__ import annotations

import frappe
import requests

from ..config import PROVEDOR_OPENROUTER, ConfigLLM
from ..errors import LLMConfigurationError, LLMRequestError
from ..uso import interpretar_usage_openrouter, registrar_uso

OPENROUTER_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_TIMEOUT = 45


def extrair_detalhe_erro(response: requests.Response) -> str:
	try:
		data = response.json()
	except ValueError:
		return (response.text or "").strip() or "Erro sem detalhes retornados."

	error = data.get("error") if isinstance(data, dict) else None
	if isinstance(error, dict):
		message = str(error.get("message") or "").strip()
		code = str(error.get("code") or "").strip()
		if code and message:
			return f"{code}: {message}"
		if message:
			return message

	message = (data.get("message") or "").strip() if isinstance(data, dict) else ""
	if message:
		return message

	return "Erro sem detalhes retornados."


def extrair_conteudo(response_json: dict) -> str:
	message = ((response_json.get("choices") or [{}])[0] or {}).get("message", {})
	content = message.get("content", "")

	if isinstance(content, str):
		return content.strip()

	if isinstance(content, list):
		parts: list[str] = []
		for item in content:
			if isinstance(item, dict):
				text = item.get("text")
				if isinstance(text, str) and text.strip():
					parts.append(text.strip())
			elif isinstance(item, str) and item.strip():
				parts.append(item.strip())

		return "\n".join(parts).strip()

	return ""


def _chamar(
	*, api_key: str, modelo: str, system_prompt: str, user_prompt: str, temperature: float
) -> tuple[str, dict]:
	headers = {
		"Authorization": f"Bearer {api_key}",
		"Content-Type": "application/json",
		"HTTP-Referer": frappe.utils.get_url(),
		"X-Title": "GRIS",
	}
	payload = {
		"model": modelo,
		"temperature": temperature,
		"messages": [
			{"role": "system", "content": system_prompt},
			{"role": "user", "content": user_prompt},
		],
	}

	try:
		response = requests.post(OPENROUTER_ENDPOINT, headers=headers, json=payload, timeout=DEFAULT_TIMEOUT)
	except requests.RequestException as exc:
		raise LLMRequestError("Falha de conexão ao consultar OpenRouter.") from exc

	if response.status_code >= 400:
		detail = extrair_detalhe_erro(response)
		raise LLMRequestError(
			f"OpenRouter retornou HTTP {response.status_code} para modelo '{modelo}': {detail}",
			status=response.status_code,
		)

	try:
		data = response.json()
	except ValueError as exc:
		raise LLMRequestError("Resposta inválida recebida do OpenRouter.") from exc

	content = extrair_conteudo(data)
	if not content:
		raise LLMRequestError("OpenRouter não retornou conteúdo textual na resposta.")

	return content, data


def gerar(
	cfg: ConfigLLM,
	*,
	system_prompt: str,
	user_prompt: str,
	model: str | None = None,
	temperature: float = 0.2,
	funcionalidade: str | None = None,
	usuario: str | None = None,
) -> str:
	api_key = cfg.openrouter_api_key
	if not api_key:
		raise LLMConfigurationError("API key do OpenRouter não configurada em Configuracoes LLM.")

	modelo = (model or cfg.openrouter_modelo).strip()
	modelos = [modelo]
	# Modelo explícito é respeitado; sem ele, um 429 tenta o modelo de reserva uma vez.
	if not model and cfg.openrouter_modelo_fallback and cfg.openrouter_modelo_fallback != modelo:
		modelos.append(cfg.openrouter_modelo_fallback)

	for indice, atual in enumerate(modelos):
		try:
			content, data = _chamar(
				api_key=api_key,
				modelo=atual,
				system_prompt=system_prompt,
				user_prompt=user_prompt,
				temperature=temperature,
			)
		except LLMRequestError as exc:
			registrar_uso(
				provedor=PROVEDOR_OPENROUTER,
				funcionalidade=funcionalidade,
				usuario=usuario,
				assistant=atual,
				status="Erro",
				erro=str(exc),
			)
			if exc.status == 429 and indice + 1 < len(modelos):
				continue
			raise

		registrar_uso(
			provedor=PROVEDOR_OPENROUTER,
			funcionalidade=funcionalidade,
			usuario=usuario,
			assistant=atual,
			uso=interpretar_usage_openrouter(data),
			request_id=data.get("id") if isinstance(data, dict) else None,
		)
		return content

	raise LLMRequestError("OpenRouter não respondeu.")  # inalcançável: o laço retorna ou levanta
