"""Transporte pela API oficial do WhatsApp (Cloud API da Meta): festas e contribuições.

O resto do GRIS continua na Evolution API (``gris.utils.whatsapp``). Pela Meta, uma conversa
que a empresa começa só pode abrir com um **modelo aprovado** no WhatsApp Manager. Por isso
aqui não há texto livre: cada mensagem é um modelo com variáveis nomeadas, e o texto de cada um
(para cadastrar na Meta) está em ``WHATSAPP_META.md``. Os nomes ficam fixos em ``MODELOS``.

Regras da Meta que este módulo aplica antes de enviar:

- variável não pode ter quebra de linha, tabulação nem mais de quatro espaços seguidos;
- variável não pode ir vazia;
- o PDF vai no cabeçalho DOCUMENT do modelo, depois de subir em ``/{phone_number_id}/media``.

A resposta 200 da Meta quer dizer só que ela aceitou a mensagem. Se o número não tem WhatsApp,
a falha (131026) chega depois, pelo webhook (``gris.api.whatsapp_meta_webhook``), junto com os
avisos de entregue e lida.
"""

from __future__ import annotations

import base64
import re
import time

import frappe
import requests
from frappe.utils import now_datetime

from gris.utils.whatsapp import (
	DEFAULT_TIMEOUT,
	ENTREGA_AGUARDANDO,
	MAX_RETRIES,
	PROVEDOR_META,
	SETTINGS_DOCTYPE,
	STATUS_ENVIADA,
	STATUS_FALHOU,
	_logger,
	_normalize_phone,
	_registrar_erro,
	_registrar_log,
)
from gris.utils.whatsapp_errors import (
	WhatsAppConfigurationError,
	WhatsAppNumberNotFoundError,
	WhatsAppRequestError,
	WhatsAppTalvezEntregueError,
)

GRAPH_URL = "https://graph.facebook.com"
VERSAO_PADRAO = "v23.0"
IDIOMA_PADRAO = "pt_BR"

# Repetir o POST só quando é certo que a mensagem não saiu: limite de taxa e gateway fora.
RETRYABLE_STATUS_CODES = {429, 502, 503, 504}
# Códigos de erro da Meta que querem dizer "espere e tente de novo". Viram status 429 para a
# fila (`whatsapp_fila._retentavel`) devolver a mensagem em vez de marcá-la como "Falhou".
CODIGOS_DE_LIMITE = {4, 80007, 130429, 131016, 131056}
# 131026: a mensagem não pôde ser entregue (o número não tem WhatsApp, ou não aceitou os termos).
CODIGOS_NUMERO_INVALIDO = {131026}
CODIGOS_DE_MODELO = {132000, 132001, 132005, 132007, 132012, 132015, 132016}

# Tamanho máximo de uma variável. O corpo inteiro do modelo, já preenchido, não pode passar de
# 1024 caracteres; a lista de falhas da portaria é a única variável que cresce sem limite.
LIMITE_DA_VARIAVEL = 600

# ─── Modelos ──────────────────────────────────────────────────────────────────
# Nome do modelo na Meta → (variáveis do corpo, se tem cabeçalho de documento).
# O texto de cada um está em WHATSAPP_META.md; nome e variáveis têm de ser os mesmos de lá.

MODELO_CONTRIBUICAO_DISPONIVEL = "gris_contribuicao_disponivel"
MODELO_CONTRIBUICAO_VENCE_HOJE = "gris_contribuicao_vence_hoje"
MODELO_CONTRIBUICAO_VENCIDA = "gris_contribuicao_vencida"
MODELO_CONTRIBUICAO_LEMBRETE = "gris_contribuicao_lembrete"
MODELO_CONTRIBUICAO_CONFIRMADA = "gris_contribuicao_confirmada"

MODELO_FESTA_COMPRA_CONFIRMADA = "gris_festa_compra_confirmada"
MODELO_FESTA_COMPRA_CONFIRMADA_PAGADOR = "gris_festa_compra_confirmada_pagador"
MODELO_FESTA_CONVITE_PDF = "gris_festa_convite_pdf"
MODELO_FESTA_CONVITE_PDF_PAGADOR = "gris_festa_convite_pdf_pagador"
MODELO_FESTA_CONVITE_LINK = "gris_festa_convite_link"
MODELO_FESTA_CONVITE_LINK_PAGADOR = "gris_festa_convite_link_pagador"
MODELO_FESTA_LEMBRETE = "gris_festa_lembrete"
MODELO_FESTA_LEMBRETE_PDF = "gris_festa_lembrete_pdf"
MODELO_FESTA_CONVITE_ADICIONAL = "gris_festa_convite_adicional"
MODELO_FESTA_LEMBRETE_LINK = "gris_festa_lembrete_link"
MODELO_FESTA_AVALIACAO_EQUIPE = "gris_festa_avaliacao_equipe"
MODELO_FESTA_AVALIACAO_EQUIPE_LEMBRETE = "gris_festa_avaliacao_equipe_lembrete"
MODELO_FESTA_AVALIACAO_CONVIDADO = "gris_festa_avaliacao_convidado"
MODELO_FESTA_FALHA_CONVITES = "gris_festa_falha_convites"

MODELOS: dict[str, tuple[tuple[str, ...], bool]] = {
	MODELO_CONTRIBUICAO_DISPONIVEL: (("nome", "detalhe_valor", "link"), False),
	MODELO_CONTRIBUICAO_VENCE_HOJE: (("nome", "detalhe_valor", "link"), False),
	MODELO_CONTRIBUICAO_VENCIDA: (("nome", "valor", "link"), False),
	MODELO_CONTRIBUICAO_LEMBRETE: (("nome", "valor", "link"), False),
	MODELO_CONTRIBUICAO_CONFIRMADA: (("nome", "competencias", "valor", "link"), False),
	MODELO_FESTA_COMPRA_CONFIRMADA: (("nome", "quantidade", "festa", "link"), False),
	MODELO_FESTA_COMPRA_CONFIRMADA_PAGADOR: (("nome", "quantidade", "festa", "email", "link"), False),
	MODELO_FESTA_CONVITE_PDF: (("nome", "festa", "detalhes", "link"), True),
	MODELO_FESTA_CONVITE_PDF_PAGADOR: (("convidado", "festa", "detalhes", "link"), True),
	MODELO_FESTA_CONVITE_LINK: (("nome", "festa", "detalhes", "link"), False),
	MODELO_FESTA_CONVITE_LINK_PAGADOR: (("convidado", "festa", "detalhes", "link"), False),
	MODELO_FESTA_LEMBRETE: (("nome", "festa", "quando", "complemento"), False),
	MODELO_FESTA_LEMBRETE_PDF: (("nome", "festa", "quando", "complemento"), True),
	MODELO_FESTA_CONVITE_ADICIONAL: (("convidado", "festa"), True),
	MODELO_FESTA_LEMBRETE_LINK: (("convidado", "festa", "quando", "link"), False),
	MODELO_FESTA_AVALIACAO_EQUIPE: (("nome", "festa", "link"), False),
	MODELO_FESTA_AVALIACAO_EQUIPE_LEMBRETE: (("nome", "festa", "link"), False),
	MODELO_FESTA_AVALIACAO_CONVIDADO: (("festa", "link"), False),
	MODELO_FESTA_FALHA_CONVITES: (("pedido", "festa", "falhas"), False),
}


def variavel(valor, padrao: str = "-") -> str:
	"""O valor como a Meta aceita numa variável: uma linha só, sem vazio, com tamanho limitado."""
	texto = str(valor if valor is not None else "").replace("\r", "")
	texto = re.sub(r"\s*\n+\s*", " · ", texto.strip())
	texto = texto.replace("\t", " ")
	texto = re.sub(r" {4,}", "   ", texto).strip(" ·")
	if len(texto) > LIMITE_DA_VARIAVEL:
		texto = texto[: LIMITE_DA_VARIAVEL - 1].rstrip() + "…"
	return texto or padrao


def preparar_parametros(modelo: str, parametros: dict) -> dict[str, str]:
	"""Confere as variáveis contra ``MODELOS`` e as deixa no formato da Meta.

	Variável a mais ou a menos é erro de programação, não de envio: sobe ``ValueError`` na hora,
	antes de a mensagem entrar na fila.
	"""
	if modelo not in MODELOS:
		raise ValueError(f"Modelo de WhatsApp desconhecido: {modelo}")
	esperadas, _documento = MODELOS[modelo]
	recebidas = set(parametros or {})
	faltando = [nome for nome in esperadas if nome not in recebidas]
	sobrando = sorted(recebidas - set(esperadas))
	if faltando or sobrando:
		raise ValueError(
			f"Variáveis do modelo {modelo} não conferem. Faltando: {faltando or '-'}; sobrando: {sobrando or '-'}."
		)
	return {nome: variavel(parametros[nome]) for nome in esperadas}


def modelo_tem_documento(modelo: str) -> bool:
	return MODELOS.get(modelo, ((), False))[1]


# ─── Configuração ─────────────────────────────────────────────────────────────


def _get_config_meta() -> dict:
	"""Lê e valida a configuração da API oficial em Configuracoes WhatsApp."""
	settings = frappe.get_single(SETTINGS_DOCTYPE)

	if not settings.get("habilitar_meta"):
		raise WhatsAppConfigurationError(
			"A API oficial do WhatsApp (Meta) está desligada. Habilite em Configuracoes WhatsApp."
		)

	phone_number_id = (settings.get("meta_phone_number_id") or "").strip()
	token = settings.get_password("meta_access_token", raise_exception=False)
	if not phone_number_id:
		raise WhatsAppConfigurationError("Phone number ID da Meta não configurado em Configuracoes WhatsApp.")
	if not token:
		raise WhatsAppConfigurationError("Token de acesso da Meta não configurado em Configuracoes WhatsApp.")

	versao = (settings.get("meta_versao_api") or "").strip().strip("/") or VERSAO_PADRAO
	if not versao.startswith("v"):
		versao = f"v{versao}"
	return {
		"phone_number_id": phone_number_id,
		"token": token,
		"versao": versao,
		"idioma": (settings.get("meta_idioma_modelos") or "").strip() or IDIOMA_PADRAO,
	}


def integracao_meta_ativa() -> bool:
	"""True se a API oficial está ligada e configurada (não lança)."""
	try:
		_get_config_meta()
		return True
	except WhatsAppConfigurationError:
		return False


# ─── HTTP ─────────────────────────────────────────────────────────────────────


def _erro_da_meta(response) -> tuple[int | None, str]:
	"""(código, texto) do erro que a Graph API devolveu."""
	try:
		corpo = response.json()
	except ValueError:
		return None, (response.text or "Sem detalhes.")[:500]
	erro = corpo.get("error") if isinstance(corpo, dict) else None
	if not isinstance(erro, dict):
		return None, str(corpo)[:500]
	codigo = erro.get("code")
	detalhe = ((erro.get("error_data") or {}).get("details") or "").strip()
	texto = " ".join(parte for parte in (erro.get("message") or "", detalhe) if parte)
	return codigo, f"{texto} (código {codigo})" if codigo is not None else texto


def _excecao_para(status_code: int, codigo: int | None, texto: str) -> Exception:
	if codigo in CODIGOS_NUMERO_INVALIDO:
		return WhatsAppNumberNotFoundError(f"O número não recebe mensagens no WhatsApp: {texto}")
	if codigo in CODIGOS_DE_LIMITE:
		return WhatsAppRequestError(f"Limite de envio da Meta atingido: {texto}", status_code=429)
	if codigo in CODIGOS_DE_MODELO:
		return WhatsAppRequestError(
			f"Modelo recusado pela Meta: {texto}. Confira se ele existe, está aprovado no idioma "
			"configurado e tem as mesmas variáveis de WHATSAPP_META.md.",
			status_code=status_code,
		)
	return WhatsAppRequestError(f"API da Meta retornou HTTP {status_code}: {texto}", status_code=status_code)


def _post_graph(
	caminho: str,
	*,
	json: dict | None = None,
	files: dict | None = None,
	data: dict | None = None,
	config: dict | None = None,
) -> dict:
	"""POST na Graph API com retry para erros transitórios (mesma política do ``_post`` da Evolution)."""
	config = config or _get_config_meta()
	url = f"{GRAPH_URL}/{config['versao']}/{caminho.lstrip('/')}"
	headers = {"Authorization": f"Bearer {config['token']}"}
	logger = _logger()

	for tentativa in range(1, MAX_RETRIES + 1):
		try:
			response = requests.post(
				url, headers=headers, json=json, files=files, data=data, timeout=DEFAULT_TIMEOUT
			)
		except requests.ReadTimeout as exc:
			raise WhatsAppTalvezEntregueError(
				f"A API da Meta não respondeu em {DEFAULT_TIMEOUT}s; a mensagem pode ter sido entregue."
			) from exc
		except requests.RequestException as exc:
			raise WhatsAppRequestError(f"Falha de conexão ao chamar a API da Meta: {exc}") from exc

		if response.status_code < 400:
			try:
				return response.json()
			except ValueError:
				return {}

		if response.status_code not in RETRYABLE_STATUS_CODES or tentativa == MAX_RETRIES:
			codigo, texto = _erro_da_meta(response)
			raise _excecao_para(response.status_code, codigo, texto)

		logger.warning(
			f"API da Meta HTTP {response.status_code} na tentativa {tentativa}/{MAX_RETRIES}. Retentando..."
		)
		time.sleep(2 ** (tentativa - 1))

	raise WhatsAppRequestError("Número máximo de tentativas atingido.")  # pragma: no cover


def subir_documento(
	conteudo: bytes, nome_arquivo: str, mimetype: str = "application/pdf", *, config: dict | None = None
) -> str:
	"""Sobe o arquivo na Meta e devolve o ``media_id`` (vale 30 dias)."""
	config = config or _get_config_meta()
	resposta = _post_graph(
		f"{config['phone_number_id']}/media",
		files={"file": (nome_arquivo or "documento.pdf", conteudo, mimetype)},
		data={"messaging_product": "whatsapp", "type": mimetype},
		config=config,
	)
	media_id = (resposta or {}).get("id")
	if not media_id:
		raise WhatsAppRequestError(f"A Meta não devolveu o id do arquivo enviado: {resposta}")
	return str(media_id)


# ─── Envio ────────────────────────────────────────────────────────────────────


def montar_payload(
	numero: str,
	modelo: str,
	parametros: dict[str, str],
	*,
	idioma: str,
	media_id: str | None = None,
	nome_arquivo: str = "",
) -> dict:
	componentes: list[dict] = []
	if media_id:
		documento = {"id": media_id}
		if nome_arquivo:
			documento["filename"] = nome_arquivo
		componentes.append({"type": "header", "parameters": [{"type": "document", "document": documento}]})
	componentes.append(
		{
			"type": "body",
			"parameters": [
				{"type": "text", "parameter_name": nome, "text": valor} for nome, valor in parametros.items()
			],
		}
	)
	return {
		"messaging_product": "whatsapp",
		"recipient_type": "individual",
		"to": _normalize_phone(numero),
		"type": "template",
		"template": {"name": modelo, "language": {"code": idioma}, "components": componentes},
	}


def _registrar_sucesso_meta() -> None:
	# `ultimo_envio_em` fica para a Evolution: é dele que a fila cadenciada conta o intervalo.
	frappe.db.set_single_value(SETTINGS_DOCTYPE, {"meta_ultimo_envio_em": now_datetime(), "ultimo_erro": ""})
	frappe.db.commit()  # nosemgrep


def _enviar_modelo_sync(
	numero: str,
	modelo: str,
	parametros: dict,
	*,
	documento_base64: str = "",
	nome_arquivo: str = "",
	mimetype: str = "application/pdf",
	conteudo: str = "",
	contexto: dict | None = None,
	log_name: str | None = None,
) -> dict:
	"""Uma tentativa de envio de modelo: sobe o PDF (se houver), envia e registra o desfecho."""
	config: dict | None = None
	enviado = False
	try:
		config = _get_config_meta()
		valores = preparar_parametros(modelo, parametros)
		media_id = None
		if modelo_tem_documento(modelo):
			if not documento_base64:
				raise WhatsAppRequestError(f"O modelo {modelo} pede um documento e nenhum foi enviado.")
			media_id = subir_documento(
				base64.b64decode(documento_base64), nome_arquivo, mimetype or "application/pdf", config=config
			)
		payload = montar_payload(
			numero, modelo, valores, idioma=config["idioma"], media_id=media_id, nome_arquivo=nome_arquivo
		)
		resultado = _post_graph(f"{config['phone_number_id']}/messages", json=payload, config=config)
		enviado = True
		mensagens = (resultado or {}).get("messages") or [{}]
		contatos = (resultado or {}).get("contacts") or [{}]
		wamid = mensagens[0].get("id")
		_registrar_log(
			contexto,
			numero=numero,
			conteudo=conteudo,
			status=STATUS_ENVIADA,
			id_mensagem=wamid,
			jid_destino=contatos[0].get("wa_id"),
			entrega=ENTREGA_AGUARDANDO if wamid else "",
			log_name=log_name,
			provedor=PROVEDOR_META,
		)
		_registrar_sucesso_meta()
	except Exception as erro:
		if enviado:
			raise
		_registrar_log(
			contexto,
			numero=numero,
			conteudo=conteudo,
			status=STATUS_FALHOU,
			erro=str(erro),
			log_name=log_name,
			provedor=PROVEDOR_META,
		)
		_registrar_erro(f"meta:{modelo}:{numero}")
		raise

	_logger().info(f"Modelo {modelo} enviado pela Meta para {numero}.")
	return resultado
