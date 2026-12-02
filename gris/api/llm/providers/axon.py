"""Provedor Axon (API compatível com a OpenAI em /private/v1).

- ``model`` é o nome do assistant;
- o custo vem em ``x_axon.usage`` (resposta sem stream e último chunk do stream);
- 429 e 503 trazem ``Retry-After``; 502 nunca é repetido (a execução pode ter rodado ferramentas).
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator

import requests

from ..config import PROVEDOR_AXON, ConfigLLM
from ..errors import LLMConfigurationError, LLMRequestError
from ..orcamento import verificar_orcamento
from ..uso import interpretar_usage_axon, registrar_uso

ESPERA_MAXIMA_RETRY = 30
STATUS_COM_RETRY = (429, 503)


class AxonHTTPError(LLMRequestError):
	def __init__(
		self,
		message: str,
		*,
		status: int | None = None,
		code: str | None = None,
		retry_after: int | None = None,
		reasons: list[str] | None = None,
	):
		super().__init__(message, status=status, code=code)
		self.retry_after = retry_after
		self.reasons = reasons or []


def falha_de_disponibilidade(exc: Exception) -> bool:
	"""Conexão, 424 ou 5xx: o Axon não conseguiu atender (candidato à reserva no OpenRouter)."""
	if not isinstance(exc, LLMRequestError):
		return False
	status = getattr(exc, "status", None)
	return status is None or status == 424 or status >= 500


def headers(chave: str, extras: dict | None = None) -> dict:
	return {"Authorization": f"Bearer {chave}", "Content-Type": "application/json", **(extras or {})}


def url(cfg: ConfigLLM, caminho: str) -> str:
	return f"{cfg.axon_base_url}{caminho}"


def _retry_after(response: requests.Response) -> int | None:
	valor = response.headers.get("Retry-After")
	try:
		return max(int(valor), 1) if valor is not None else None
	except (TypeError, ValueError):
		return None


def erro_da_resposta(response: requests.Response) -> AxonHTTPError:
	"""Interpreta o envelope OpenAI ``{"error": {message, type, param, code}}``."""
	message, code, reasons = "", None, []
	try:
		data = response.json()
	except ValueError:
		data = None

	if isinstance(data, dict):
		erro = data.get("error")
		if isinstance(erro, dict):
			message = str(erro.get("message") or "").strip()
			code = (str(erro.get("code") or "").strip()) or None
		x_axon = data.get("x_axon")
		if isinstance(x_axon, dict) and isinstance(x_axon.get("reasons"), list):
			reasons = [str(r) for r in x_axon["reasons"]]

	if not message:
		message = (response.text or "").strip()[:300] or "Erro sem detalhes retornados."

	detalhe = f"{code}: {message}" if code else message
	return AxonHTTPError(
		f"Axon retornou HTTP {response.status_code}: {detalhe}",
		status=response.status_code,
		code=code,
		retry_after=_retry_after(response),
		reasons=reasons,
	)


def _post(
	cfg: ConfigLLM,
	caminho: str,
	*,
	chave: str,
	payload: dict,
	extras: dict | None = None,
	stream=False,
	timeout: int | None = None,
):
	espera = timeout or cfg.axon_timeout
	try:
		return requests.post(
			url(cfg, caminho),
			headers=headers(chave, extras),
			json=payload,
			# Conectar é rápido; o que demora é a resposta.
			timeout=(min(10, espera), espera),
			stream=stream,
		)
	except requests.Timeout as exc:
		raise LLMRequestError(
			f"O Axon não respondeu em {espera} s. Aumente o timeout em Configuracoes LLM ou use um "
			"assistant mais rápido para esta funcionalidade."
		) from exc
	except requests.RequestException as exc:
		raise LLMRequestError("Falha de conexão ao consultar o Axon.") from exc


def completar(
	cfg: ConfigLLM,
	*,
	assistant: str,
	messages: list[dict],
	chave: str | None = None,
	store: bool = False,
	conversation_id: str | None = None,
	dormir=None,
) -> dict:
	"""Chamada sem stream. Repete uma vez em 429/503 se o Retry-After couber na espera máxima."""
	cfg.exigir_axon()
	payload: dict = {"model": assistant, "messages": messages, "stream": False}
	if conversation_id:
		payload["conversation_id"] = conversation_id
	extras = {} if store else {"x-axon-store": "false"}

	for tentativa in range(2):
		response = _post(
			cfg,
			"/private/v1/chat/completions",
			chave=chave or cfg.axon_api_key,
			payload=payload,
			extras=extras,
			# Sem stream, o Axon só responde depois de gerar tudo.
			timeout=cfg.axon_timeout_tarefas,
		)
		if response.status_code < 400:
			break
		erro = erro_da_resposta(response)
		pode_repetir = (
			tentativa == 0
			and response.status_code in STATUS_COM_RETRY
			and (erro.retry_after or 0) <= ESPERA_MAXIMA_RETRY
		)
		if not pode_repetir:
			raise erro
		(dormir or time.sleep)(erro.retry_after or 1)

	try:
		data = response.json()
	except ValueError as exc:
		raise LLMRequestError("Resposta inválida recebida do Axon.") from exc

	x_axon = data.get("x_axon") if isinstance(data, dict) else None
	x_axon = x_axon if isinstance(x_axon, dict) else {}
	escolha = ((data.get("choices") or [{}])[0] or {}) if isinstance(data, dict) else {}
	conteudo = ((escolha.get("message") or {}).get("content") or "").strip()
	return {
		"conteudo": conteudo,
		"finish_reason": escolha.get("finish_reason"),
		"x_axon": x_axon,
		"request_id": x_axon.get("request_id") or response.headers.get("X-Request-Id"),
		"conversation_id": x_axon.get("conversation_id") or response.headers.get("X-Conversation-Id"),
	}


def gerar(
	cfg: ConfigLLM,
	*,
	system_prompt: str,
	user_prompt: str,
	funcionalidade: str | None,
	usuario: str | None,
) -> str:
	"""Tarefa única (resumos, TAP, ata): chave do sistema, sem guardar conversa no Axon."""
	cfg.exigir_axon()
	assistant = cfg.assistant_de(funcionalidade)
	verificar_orcamento(usuario, cfg)

	try:
		resultado = completar(
			cfg,
			assistant=assistant,
			messages=[
				{"role": "system", "content": system_prompt},
				{"role": "user", "content": user_prompt},
			],
		)
	except LLMRequestError as exc:
		registrar_uso(
			provedor=PROVEDOR_AXON,
			funcionalidade=funcionalidade,
			usuario=usuario,
			assistant=assistant,
			status="Erro",
			erro=str(exc),
		)
		raise

	registrar_uso(
		provedor=PROVEDOR_AXON,
		funcionalidade=funcionalidade,
		usuario=usuario,
		assistant=assistant,
		uso=interpretar_usage_axon(resultado["x_axon"]),
		request_id=resultado["request_id"],
	)

	if not resultado["conteudo"]:
		raise LLMRequestError("Axon não retornou conteúdo textual na resposta.")
	return resultado["conteudo"]


# ---------------------------------------------------------------- stream (chat)


def abrir_stream(
	cfg: ConfigLLM,
	*,
	assistant: str,
	chave: str,
	mensagem: str,
	conversation_id: str | None = None,
) -> requests.Response:
	"""Abre o stream SSE. Erros HTTP chegam antes do primeiro byte e viram AxonHTTPError."""
	cfg.exigir_axon()
	if not assistant:
		raise LLMConfigurationError("Nenhum assistant do Axon configurado para o chat.")

	payload: dict = {
		"model": assistant,
		"messages": [{"role": "user", "content": mensagem}],
		"stream": True,
	}
	if conversation_id:
		payload["conversation_id"] = conversation_id

	response = _post(
		cfg,
		"/private/v1/chat/completions",
		chave=chave,
		payload=payload,
		extras={"Accept": "text/event-stream", "x-axon-progress": "reasoning"},
		stream=True,
	)
	if response.status_code >= 400:
		try:
			raise erro_da_resposta(response)
		finally:
			response.close()
	return response


def _linhas(response) -> Iterator[str]:
	"""Linhas do corpo à medida que chegam, chunked ou não.

	``iter_lines`` não serve: com o bloco padrão (512 bytes) segura eventos curtos,
	como o de progresso, e com ``chunk_size=None`` lê até o fim quando a resposta
	não é chunked. ``raw.read1`` devolve o que já chegou, sem esperar encher.
	Decodifica como UTF-8: sem ``charset``, o requests trataria ``text/event-stream``
	como ISO-8859-1 e corromperia os acentos.
	"""
	raw = getattr(response, "raw", None)
	if raw is None or not hasattr(raw, "read1"):
		for linha in response.iter_lines():
			yield linha.decode("utf-8", errors="replace") if isinstance(linha, bytes) else linha
		return

	pendente = b""
	while True:
		bloco = raw.read1(8192, decode_content=True)
		if not bloco:
			break
		pendente += bloco
		*completas, pendente = pendente.split(b"\n")
		for linha in completas:
			yield linha.rstrip(b"\r").decode("utf-8", errors="replace")
	if pendente:
		yield pendente.rstrip(b"\r").decode("utf-8", errors="replace")


def iterar_chunks(response: requests.Response) -> Iterator[dict]:
	"""Lê o SSE do Axon e devolve cada chunk JSON até o ``data: [DONE]``."""
	for linha in _linhas(response):
		if not linha or not linha.startswith("data:"):
			continue
		dado = linha[5:].strip()
		if dado == "[DONE]":
			return
		try:
			chunk = json.loads(dado)
		except ValueError:
			continue
		if isinstance(chunk, dict):
			yield chunk


def _get(cfg: ConfigLLM, caminho: str, *, chave: str, params: dict | None = None) -> requests.Response:
	try:
		return requests.get(
			url(cfg, caminho), headers=headers(chave), params=params, timeout=cfg.axon_timeout
		)
	except requests.RequestException as exc:
		raise LLMRequestError("Falha de conexão ao consultar o Axon.") from exc


def obter_conversa(cfg: ConfigLLM, *, chave: str, conversation_id: str) -> dict:
	cfg.exigir_axon()
	response = _get(
		cfg, f"/private/v1/conversations/{requests.utils.quote(conversation_id, safe='')}", chave=chave
	)
	if response.status_code >= 400:
		raise erro_da_resposta(response)
	return response.json()


def excluir_conversa(cfg: ConfigLLM, *, chave: str, conversation_id: str) -> None:
	cfg.exigir_axon()
	caminho = f"/private/v1/conversations/{requests.utils.quote(conversation_id, safe='')}"
	try:
		response = requests.delete(url(cfg, caminho), headers=headers(chave), timeout=cfg.axon_timeout)
	except requests.RequestException as exc:
		raise LLMRequestError("Falha de conexão ao consultar o Axon.") from exc
	# 404: já não existe (expirou ou foi apagada) — o objetivo foi atingido.
	if response.status_code >= 400 and response.status_code != 404:
		raise erro_da_resposta(response)
