"""Webhook da API oficial do WhatsApp (Meta): status das mensagens de festas e contribuições.

A Meta responde 200 assim que aceita uma mensagem; se ela chegou, foi lida ou falhou, quem diz
é este webhook, com o ``wamid`` que o envio gravou em ``Log de Mensagem.id_mensagem``. Número
sem WhatsApp também só aparece aqui (erro 131026), por isso uma falha chama o retorno de quem
pediu a mensagem: o convite volta a "Erro" e a cobrança do mês perde o carimbo de envio.

Configuração na Meta (App > WhatsApp > Configuration): URL de callback
``https://<domínio>/api/method/gris.api.whatsapp_meta_webhook.webhook``, o mesmo token de
verificação de Configuracoes WhatsApp e assinatura do campo ``messages``.
"""

from __future__ import annotations

import hashlib
import hmac
import json

import frappe
from frappe.utils import now_datetime
from werkzeug.wrappers import Response

from gris.utils.whatsapp import LOG_DOCTYPE, PROVEDOR_META, SETTINGS_DOCTYPE

ENTREGA_ENTREGUE = "Entregue"
ENTREGA_LIDA = "Lida"
ENTREGA_ERRO = "Erro na entrega"

# A ordem só avança: um "delivered" que chega depois do "read" não desfaz a leitura.
_ORDEM = {"": 0, "Aguardando confirmação": 0, "Sem confirmação": 0, ENTREGA_ENTREGUE: 1, ENTREGA_LIDA: 2}
_STATUS_META = {"delivered": ENTREGA_ENTREGUE, "read": ENTREGA_LIDA}


def _senha(campo: str) -> str:
	return frappe.get_single(SETTINGS_DOCTYPE).get_password(campo, raise_exception=False) or ""


def _texto(conteudo: str, status: int) -> Response:
	return Response(conteudo, status=status, mimetype="text/plain")


# Público por necessidade: quem chama é a Meta, sem sessão Frappe. O GET só devolve o desafio
# a quem conhece o token de verificação; o POST só é lido com a assinatura HMAC do app secret.
@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])  # nosemgrep
def webhook(**kwargs):
	if frappe.request.method == "GET":
		return _verificar_assinatura_do_webhook()

	corpo = frappe.request.get_data() or b""
	if not assinatura_valida(corpo, frappe.request.headers.get("X-Hub-Signature-256") or ""):
		return _texto("Assinatura inválida.", 403)

	try:
		dados = json.loads(corpo)
	except ValueError:
		return _texto("Payload inválido.", 400)

	processar_avisos(dados)
	return {"ok": True}


def _verificar_assinatura_do_webhook() -> Response:
	"""Handshake da Meta: devolve ``hub.challenge`` se o token de verificação bater."""
	modo = frappe.form_dict.get("hub.mode")
	token = frappe.form_dict.get("hub.verify_token") or ""
	desafio = frappe.form_dict.get("hub.challenge") or ""
	esperado = _senha("meta_verify_token")
	if modo == "subscribe" and esperado and hmac.compare_digest(str(token), esperado):
		return _texto(str(desafio), 200)
	return _texto("Token de verificação inválido.", 403)


def assinatura_valida(corpo: bytes, assinatura: str) -> bool:
	segredo = _senha("meta_app_secret")
	if not segredo or not assinatura.startswith("sha256="):
		return False
	esperada = hmac.new(segredo.encode(), corpo, hashlib.sha256).hexdigest()
	return hmac.compare_digest(assinatura.removeprefix("sha256="), esperada)


def processar_avisos(dados: dict) -> int:
	"""Aplica os ``statuses`` do aviso no Log de Mensagem. Devolve quantas linhas mudaram."""
	alteradas = 0
	for entrada in (dados or {}).get("entry") or []:
		for mudanca in entrada.get("changes") or []:
			valor = mudanca.get("value") or {}
			for status in valor.get("statuses") or []:
				try:
					if aplicar_status(status):
						alteradas += 1
				except Exception:
					frappe.log_error(frappe.get_traceback(), "WhatsApp Meta: aviso do webhook")
	return alteradas


def aplicar_status(status: dict) -> bool:
	wamid = status.get("id")
	tipo = status.get("status")
	if not wamid or tipo not in ("delivered", "read", "failed"):
		return False

	linha = frappe.db.get_value(
		LOG_DOCTYPE,
		{"id_mensagem": wamid, "provedor": PROVEDOR_META},
		["name", "entrega", "retorno", "referencia_name", "destinatario_numero"],
		as_dict=True,
	)
	if not linha:
		return False

	atual = linha.entrega or ""
	if tipo == "failed":
		if atual in (ENTREGA_ERRO, ENTREGA_LIDA):
			return False
		erro = _descrever_falha(status)
		frappe.db.set_value(
			LOG_DOCTYPE,
			linha.name,
			{"entrega": ENTREGA_ERRO, "entrega_atualizada_em": now_datetime(), "erro": erro[:2000]},
			update_modified=False,
		)
		if linha.retorno:
			from gris.utils.whatsapp_fila import _concluir

			_concluir(linha, {"enviado": False, "erro": erro})
		return True

	nova = _STATUS_META[tipo]
	if atual == ENTREGA_ERRO or _ORDEM.get(atual, 0) >= _ORDEM[nova]:
		return False
	frappe.db.set_value(
		LOG_DOCTYPE,
		linha.name,
		{"entrega": nova, "entrega_atualizada_em": now_datetime()},
		update_modified=False,
	)
	return True


def _descrever_falha(status: dict) -> str:
	erros = status.get("errors") or [{}]
	erro = erros[0] if isinstance(erros[0], dict) else {}
	codigo = erro.get("code")
	detalhe = ((erro.get("error_data") or {}).get("details") or erro.get("message") or "").strip()
	titulo = (erro.get("title") or "Falha na entrega").strip()
	if codigo == 131026:
		titulo = "O número não recebe mensagens no WhatsApp"
	partes = [titulo]
	if detalhe and detalhe != titulo:
		partes.append(detalhe)
	texto = ": ".join(partes)
	return f"{texto} (código {codigo})" if codigo is not None else texto
