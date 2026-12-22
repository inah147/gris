# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""API dos aparelhos que recebem as notificações do Gris por push.

Consentimento por aparelho e revogável (LGPD, art. 8º §5): a inscrição só nasce de um toque em
"Ativar" e some quando a pessoa desliga, remove o aparelho ou sai do Gris nele. Todas as rotas
leem e gravam só os aparelhos de ``frappe.session.user``; as duas que o service worker chama
sem sessão (``recibo`` e ``lida_pelo_aviso``) valem só com o token aleatório da notificação,
que viaja cifrado dentro do push.

Spec: ``docs/specs/central-de-notificacoes/spec.md`` (RF-08 a RF-10).
"""

from __future__ import annotations

import hmac
import re
from typing import Any

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import now_datetime

from gris.utils import notificacoes as central
from gris.utils import push

PLATAFORMAS = ("Android", "iOS", "Computador")
_ROTULO_PERMITIDO = re.compile(r"[^\w ·.\-()]+", re.UNICODE)


def _usuario() -> str:
	usuario = frappe.session.user
	if not usuario or usuario == "Guest":
		frappe.throw(_("Entre no portal para gerenciar as notificações."), frappe.PermissionError)
	return usuario


def _rotulo(dispositivo: str | None) -> str:
	"""Rótulo curto do aparelho ("Android · Chrome"), sem nada que vire marcação."""
	return (_ROTULO_PERMITIDO.sub("", dispositivo or "").strip() or "Aparelho")[:60]


def _minha_inscricao(endpoint: str, usuario: str) -> str | None:
	return frappe.db.get_value(
		push.INSCRICAO, {"endpoint_hash": push.hash_do_endpoint(endpoint), "usuario": usuario}, "name"
	)


# ─── Estado ───────────────────────────────────────────────────────────────────


@frappe.whitelist(methods=["GET"])
def estado() -> dict[str, Any]:
	"""Se o push vale para a pessoa e a chave pública para o ``pushManager.subscribe``."""
	usuario = _usuario()
	config = push.configuracao()
	liberado = push.liberado_para(usuario, config)
	return {"liberado": liberado, "chave": config["publica"] if liberado else ""}


# ─── Inscrição ────────────────────────────────────────────────────────────────


@frappe.whitelist(methods=["POST"])
# Por IP: famílias numa reunião dividem o Wi-Fi da sede, então o teto é folgado.
@rate_limit(limit=120, seconds=60 * 60)
def inscrever(endpoint: str, p256dh: str, auth: str, dispositivo: str = "", plataforma: str = "") -> dict:
	"""Liga as notificações neste aparelho (o toque em "Ativar" já pediu a permissão)."""
	usuario = _usuario()
	if not push.liberado_para(usuario):
		frappe.throw(_("As notificações no celular ainda não estão disponíveis para você."))
	endpoint = (endpoint or "").strip()
	if not push.endpoint_valido(endpoint):
		frappe.throw(_("Este navegador usa um serviço de notificação que o Gris não reconhece."))
	try:
		chaves_validas = len(push.de_b64url(p256dh)) == 65 and len(push.de_b64url(auth)) == 16
	except Exception:
		chaves_validas = False
	if not chaves_validas:
		frappe.throw(_("A inscrição do aparelho veio incompleta. Tente ativar de novo."))

	hash_ = push.hash_do_endpoint(endpoint)
	anterior = frappe.db.get_value(
		push.INSCRICAO, {"endpoint_hash": hash_}, ["name", "usuario"], as_dict=True
	)
	if anterior:
		# Mesmo aparelho de antes (ou de outra pessoa que usou este navegador): a inscrição
		# passa a ser de quem acabou de ativar, e o resto recomeça do zero.
		push.apagar_inscricoes([anterior.name])
	_respeitar_limite_de_aparelhos(usuario)

	agora = now_datetime()
	doc = frappe.get_doc(
		{
			"doctype": push.INSCRICAO,
			"usuario": usuario,
			"endpoint": endpoint,
			"endpoint_hash": hash_,
			"p256dh": p256dh.strip(),
			"auth": auth.strip(),
			"dispositivo": _rotulo(dispositivo),
			"plataforma": plataforma if plataforma in PLATAFORMAS else "Computador",
			"ativa": 1,
			"criada_em": agora,
			"ultimo_contato_em": agora,
		}
	)
	# Sem permissão de portal no DocType: a inscrição é sempre do usuário da sessão.
	doc.insert(ignore_permissions=True)
	return {"ok": True, "aparelho": doc.name}


def _respeitar_limite_de_aparelhos(usuario: str) -> None:
	aparelhos = frappe.get_all(
		push.INSCRICAO, filters={"usuario": usuario}, order_by="ultimo_contato_em asc", pluck="name"
	)
	excedentes = len(aparelhos) - (push.APARELHOS_POR_PESSOA - 1)
	if excedentes > 0:
		push.apagar_inscricoes(aparelhos[:excedentes])


@frappe.whitelist(methods=["POST"])
def ressincronizar(endpoint: str, p256dh: str = "", auth: str = "") -> dict[str, bool]:
	"""A cada abertura do app: o aparelho continua valendo para quem está logado?

	``existe: False`` manda o navegador cancelar a inscrição dele: o aparelho foi removido, ficou
	ocioso ou era de outra pessoa (que não saiu do Gris neste navegador).
	"""
	usuario = _usuario()
	endpoint = (endpoint or "").strip()
	nome = _minha_inscricao(endpoint, usuario) if endpoint else None
	if not nome:
		outro = (
			frappe.db.get_value(push.INSCRICAO, {"endpoint_hash": push.hash_do_endpoint(endpoint)}, "name")
			if endpoint
			else None
		)
		if outro:
			# Quem ativou não é quem está aqui agora: o aparelho para de receber os avisos dele.
			push.apagar_inscricoes([outro])
		return {"existe": False}
	if not push.liberado_para(usuario):
		push.apagar_inscricoes([nome])
		return {"existe": False}
	frappe.db.set_value(push.INSCRICAO, nome, "ultimo_contato_em", now_datetime(), update_modified=False)
	return {"existe": True}


@frappe.whitelist(methods=["POST"])
def desinscrever(endpoint: str) -> dict[str, bool]:
	"""Desliga neste aparelho (interruptor de Preferências ou saída do Gris)."""
	usuario = _usuario()
	nome = _minha_inscricao(endpoint or "", usuario)
	push.apagar_inscricoes([nome] if nome else [])
	return {"ok": True}


# ─── Aparelhos ────────────────────────────────────────────────────────────────


@frappe.whitelist(methods=["GET"])
def meus_aparelhos(endpoint_hash: str = "") -> dict[str, Any]:
	usuario = _usuario()
	linhas = frappe.get_all(
		push.INSCRICAO,
		filters={"usuario": usuario, "ativa": 1},
		fields=["name", "dispositivo", "plataforma", "criada_em", "ultimo_sucesso_em", "endpoint_hash"],
		order_by="criada_em desc",
	)
	return {
		"aparelhos": [
			{
				"name": linha.name,
				"dispositivo": linha.dispositivo,
				"plataforma": linha.plataforma,
				"ativado_em": linha.criada_em.strftime("%d/%m") if linha.criada_em else "",
				"ultimo_aviso": _quando(linha.ultimo_sucesso_em),
				"este": bool(endpoint_hash) and linha.endpoint_hash == endpoint_hash,
			}
			for linha in linhas
		]
	}


def _quando(momento) -> str:
	if not momento:
		return ""
	from gris.api.notificacoes.central import quando

	return quando(momento)


@frappe.whitelist(methods=["POST"])
def remover_aparelho(name: str) -> dict[str, bool]:
	usuario = _usuario()
	if not frappe.db.exists(push.INSCRICAO, {"name": name, "usuario": usuario}):
		frappe.throw(_("Aparelho não encontrado."), frappe.DoesNotExistError)
	push.apagar_inscricoes([name])
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=5, seconds=60)
def enviar_teste() -> dict[str, Any]:
	"""Uma notificação de teste para os aparelhos da pessoa (e para a central)."""
	usuario = _usuario()
	if not push.tem_aparelho_ativo(usuario):
		frappe.throw(_("Ative as notificações em um aparelho antes de enviar o teste."))
	envio = central.notificar(
		usuario,
		"sistema.teste",
		titulo="Teste de notificação",
		resumo="Se este aviso apareceu no aparelho, as notificações do Gris estão funcionando.",
	)
	return {"ok": True, "notificacao": envio.notificacao}


# ─── Chamadas do service worker ───────────────────────────────────────────────
# allow_guest revisado: o service worker não tem sessão. recibo e lida_pelo_aviso só aceitam o
# token aleatório da notificação; renovar exige o segredo auth da inscrição antiga.


@frappe.whitelist(allow_guest=True, methods=["GET"])  # nosemgrep
# Operadora móvel põe muita gente atrás do mesmo IP; o token já impede tentativa às cegas.
@rate_limit(limit=3000, seconds=60 * 60)
def recibo(t: str, i: str = "") -> dict[str, bool]:
	"""O aparelho mostrou o push. Token aleatório de 24 bytes: não dá para adivinhar."""
	ok = push.confirmar_recebimento(t, i)
	# GET não comita sozinho no Frappe; o recibo é idempotente.
	frappe.local.flags.commit = True
	return {"ok": ok}


@frappe.whitelist(allow_guest=True, methods=["GET"])  # nosemgrep
@rate_limit(limit=3000, seconds=60 * 60)
def lida_pelo_aviso(t: str) -> dict[str, bool]:
	"""Botão "Marcar como lida" da notificação no Android (o service worker não tem CSRF)."""
	token = (t or "").strip()
	if len(token) < 16:
		return {"ok": False}
	dados = frappe.db.get_value(
		central.DOCTYPE, {"token_recebimento": token}, ["name", "lida_em"], as_dict=True
	)
	if not dados:
		return {"ok": False}
	if not dados.lida_em:
		frappe.db.set_value(central.DOCTYPE, dados.name, "lida_em", now_datetime(), update_modified=False)
		frappe.local.flags.commit = True
	return {"ok": True}


@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep
@rate_limit(limit=30, seconds=60 * 60)
def renovar(anterior: str, auth_anterior: str, endpoint: str, p256dh: str, auth: str) -> dict[str, bool]:
	"""``pushsubscriptionchange``: o navegador trocou a inscrição sem a pessoa abrir o Gris.

	O service worker não tem sessão; quem prova que a inscrição antiga é dele é o segredo
	``auth`` dela, que só o navegador e o Gris conhecem.
	"""
	from frappe.utils.password import get_decrypted_password

	nome = frappe.db.get_value(
		push.INSCRICAO, {"endpoint_hash": push.hash_do_endpoint(anterior or "")}, "name"
	)
	if not nome or not push.endpoint_valido(endpoint):
		return {"ok": False}
	guardado = get_decrypted_password(push.INSCRICAO, nome, "auth", raise_exception=False) or ""
	if not auth_anterior or not hmac.compare_digest(guardado.encode(), auth_anterior.strip().encode()):
		return {"ok": False}
	try:
		if len(push.de_b64url(p256dh)) != 65 or len(push.de_b64url(auth)) != 16:
			return {"ok": False}
	except Exception:
		return {"ok": False}
	hash_novo = push.hash_do_endpoint(endpoint)
	if frappe.db.exists(push.INSCRICAO, {"endpoint_hash": hash_novo, "name": ["!=", nome]}):
		return {"ok": False}
	doc = frappe.get_doc(push.INSCRICAO, nome)
	doc.update(
		{
			"endpoint": endpoint.strip(),
			"endpoint_hash": hash_novo,
			"p256dh": p256dh.strip(),
			"auth": auth.strip(),
			"ultimo_contato_em": now_datetime(),
			"falhas_consecutivas": 0,
			"pushes_sem_recibo": 0,
		}
	)
	# Chamada sem sessão, validada pelo segredo da inscrição antiga logo acima.
	doc.save(ignore_permissions=True)
	return {"ok": True}
