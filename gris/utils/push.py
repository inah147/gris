# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Web Push das notificações do Gris (RFC 8030, 8291 e 8292), sem dependência nova.

A cifra (``aes128gcm``) e a assinatura VAPID (JWT ES256) usam o ``cryptography`` e o ``PyJWT``
que o Frappe já traz: o ``pywebpush`` puxaria ``aiohttp`` e disputaria o pin do
``cryptography``. As contas seguem o RFC 8291 e são conferidas contra o vetor do Apêndice A
nos testes.

O que vai no push é o mínimo para a tela bloqueada: título, resumo, o caminho
``/notificacoes/abrir/<id>`` e o contador. O link real (às vezes com token, como o da
contribuição) nunca sai do servidor.

Spec: ``docs/specs/central-de-notificacoes/spec.md`` (RF-08 a RF-10).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import time
from urllib.parse import urlsplit

import frappe
import jwt
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from frappe.utils import add_days, cint, now_datetime

from gris.utils.job_logger import metrica, obter_logger

INSCRICAO = "Inscricao Push"
SETTINGS = "Configuracoes de Notificacoes"
NOTIFICACAO = "Notificacao"

# Só estes serviços recebem POST do Gris: o endpoint vem do navegador, e aceitar qualquer URL
# faria do servidor um cliente HTTP para onde alguém mandasse (SSRF).
SERVICOS_DE_PUSH = (
	"fcm.googleapis.com",
	"android.googleapis.com",
	"push.services.mozilla.com",
	"push.apple.com",
	"notify.windows.com",
)

TTL_SEGUNDOS = 72 * 3600
TAMANHO_DO_REGISTRO = 4096
TEMPO_LIMITE = 10
FALHAS_PARA_DESATIVAR = 5
# O iPhone pode aceitar (201) push de uma inscrição que já morreu: sem recibo de 3 pushes, o
# aparelho deixa de valer como "confiável" e o informativo volta a sair pelo WhatsApp.
PUSHES_SEM_RECIBO_TOLERADOS = 3
DIAS_SEM_CONTATO_CONFIAVEL = 30
APARELHOS_POR_PESSOA = 10

NOME_LOGGER = "notificacoes_push"


# ─── Base64url ────────────────────────────────────────────────────────────────


def b64url(dados: bytes) -> str:
	return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


def de_b64url(texto: str) -> bytes:
	texto = (texto or "").strip()
	return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


# ─── Chaves VAPID ─────────────────────────────────────────────────────────────


def gerar_chaves_vapid() -> tuple[str, str]:
	"""Par de chaves P-256: (pública não comprimida, privada crua), em base64url."""
	privada = ec.generate_private_key(ec.SECP256R1())
	numero = privada.private_numbers().private_value.to_bytes(32, "big")
	return _publica_crua(privada.public_key()), b64url(numero)


def _publica_crua(publica: ec.EllipticCurvePublicKey) -> str:
	return b64url(
		publica.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
	)


def _privada(cru_b64: str) -> ec.EllipticCurvePrivateKey:
	return ec.derive_private_key(int.from_bytes(de_b64url(cru_b64), "big"), ec.SECP256R1())


def configuracao() -> dict:
	"""As configurações de push lidas do Single (o Check pelo dict cru: ver central_habilitada)."""
	cru = frappe.db.get_singles_dict(SETTINGS)
	privada = None
	if cru.get("vapid_public_key"):
		from frappe.utils.password import get_decrypted_password

		privada = get_decrypted_password(SETTINGS, SETTINGS, "vapid_private_key", raise_exception=False)
	return {
		"habilitado": bool(cint(cru.get("habilitar_push"))),
		"publica": (cru.get("vapid_public_key") or "").strip(),
		"privada": privada,
		"subject": (cru.get("vapid_subject") or "").strip(),
		"dias_ociosa": cint(cru.get("dias_inscricao_ociosa")) or 60,
	}


def papeis_liberados() -> list[str]:
	return frappe.get_all(
		"Has Role",
		filters={"parent": SETTINGS, "parenttype": SETTINGS, "parentfield": "push_somente_papeis"},
		pluck="role",
	)


def liberado_para(usuario: str | None, config: dict | None = None) -> bool:
	"""Se o push está ligado e liberado para ``usuario`` (rollout gradual por papel)."""
	if not usuario or usuario == "Guest":
		return False
	config = config or configuracao()
	if not (config["habilitado"] and config["publica"] and config["privada"]):
		return False
	papeis = papeis_liberados()
	return not papeis or bool(set(papeis) & set(frappe.get_roles(usuario)))


def cabecalho_vapid(endpoint: str, config: dict, agora: float | None = None) -> str:
	"""``Authorization: vapid t=<JWT>, k=<chave pública>`` (RFC 8292)."""
	partes = urlsplit(endpoint)
	claims = {
		"aud": f"{partes.scheme}://{partes.netloc}",
		# O máximo aceito é 24 h; 12 h dá folga para relógio adiantado.
		"exp": int((agora or time.time()) + 12 * 3600),
		"sub": config["subject"],
	}
	token = jwt.encode(claims, _privada(config["privada"]), algorithm="ES256", headers={"typ": "JWT"})
	return f"vapid t={token}, k={config['publica']}"


# ─── Cifra (RFC 8291, aes128gcm) ──────────────────────────────────────────────


def _hmac(chave: bytes, dados: bytes) -> bytes:
	return hmac.new(chave, dados, hashlib.sha256).digest()


def cifrar(
	carga: bytes,
	p256dh: str,
	auth: str,
	*,
	sal: bytes | None = None,
	efemera: ec.EllipticCurvePrivateKey | None = None,
	tamanho_do_registro: int = TAMANHO_DO_REGISTRO,
) -> bytes:
	"""O corpo cifrado do push para a inscrição (``p256dh`` e ``auth`` em base64url).

	``sal`` e ``efemera`` só são passados pelos testes (vetor do RFC 8291, Apêndice A).
	"""
	ua_publica = de_b64url(p256dh)
	segredo_auth = de_b64url(auth)
	efemera = efemera or ec.generate_private_key(ec.SECP256R1())
	sal = sal or os.urandom(16)
	as_publica = efemera.public_key().public_bytes(
		serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
	)
	chave_ua = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_publica)
	segredo_ecdh = efemera.exchange(ec.ECDH(), chave_ua)

	# IKM = HKDF(auth, ecdh, "WebPush: info" || 0 || ua || as, 32)
	prk_chave = _hmac(segredo_auth, segredo_ecdh)
	ikm = _hmac(prk_chave, b"WebPush: info\x00" + ua_publica + as_publica + b"\x01")
	prk = _hmac(sal, ikm)
	cek = _hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
	nonce = _hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12]

	# Um registro só, com o delimitador de último registro (0x02) e sem preenchimento.
	cifrado = AESGCM(cek).encrypt(nonce, carga + b"\x02", None)
	cabecalho = sal + struct.pack("!IB", tamanho_do_registro, len(as_publica)) + as_publica
	return cabecalho + cifrado


# ─── Inscrições ───────────────────────────────────────────────────────────────


def endpoint_valido(endpoint: str | None) -> bool:
	partes = urlsplit((endpoint or "").strip())
	host = (partes.hostname or "").lower()
	if partes.scheme != "https" or not host or partes.port not in (None, 443):
		return False
	return any(host == servico or host.endswith("." + servico) for servico in SERVICOS_DE_PUSH)


def hash_do_endpoint(endpoint: str) -> str:
	return hashlib.sha256(endpoint.strip().encode()).hexdigest()


def aparelhos_ativos(usuario: str) -> list[frappe._dict]:
	return frappe.get_all(
		INSCRICAO,
		filters={"usuario": usuario, "ativa": 1},
		fields=["name", "endpoint", "ultimo_contato_em", "pushes_sem_recibo"],
		order_by="creation asc",
	)


def tem_aparelho_ativo(usuario: str | None) -> bool:
	return bool(usuario and frappe.db.exists(INSCRICAO, {"usuario": usuario, "ativa": 1}))


def tem_aparelho_confiavel(usuario: str | None) -> bool:
	"""Aparelho que abriu o Gris há pouco e confirma os pushes que recebe.

	É o que decide se um aviso informativo pode ir só pelo celular.
	"""
	if not usuario or not liberado_para(usuario):
		return False
	return bool(
		frappe.db.exists(
			INSCRICAO,
			{
				"usuario": usuario,
				"ativa": 1,
				"ultimo_contato_em": [">=", add_days(now_datetime(), -DIAS_SEM_CONTATO_CONFIAVEL)],
				"pushes_sem_recibo": ["<", PUSHES_SEM_RECIBO_TOLERADOS],
			},
		)
	)


def apagar_inscricoes(nomes: list[str]) -> None:
	"""Apaga aparelhos junto com as chaves cifradas deles (no ``__Auth``, à parte do DocType)."""
	nomes = [n for n in nomes if n]
	if not nomes:
		return
	frappe.db.delete("__Auth", {"doctype": INSCRICAO, "name": ["in", nomes]})
	frappe.db.delete(INSCRICAO, {"name": ["in", nomes]})


def apagar_inscricoes_de(usuario: str) -> None:
	apagar_inscricoes(frappe.get_all(INSCRICAO, filters={"usuario": usuario}, pluck="name"))


# ─── Envio ────────────────────────────────────────────────────────────────────


def carga_da_notificacao(notificacao: frappe._dict, inscricao: str, nao_lidas: int) -> dict:
	return {
		"id": notificacao.name,
		"titulo": notificacao.titulo,
		"resumo": notificacao.resumo or "",
		"url": f"/notificacoes/abrir/{notificacao.name}",
		"tag": notificacao.tipo,
		"acao": notificacao.rotulo_acao if notificacao.link else "",
		"nao_lidas": nao_lidas,
		"recibo": notificacao.token_recebimento,
		"aparelho": inscricao,
	}


def enviar_para(inscricao: frappe._dict, carga: dict, config: dict, *, urgente: bool) -> int:
	"""POST no serviço de push; devolve o status HTTP (0 se nem chegou a responder)."""
	from frappe.utils.password import get_decrypted_password

	if not endpoint_valido(inscricao.endpoint):
		return 0
	p256dh = get_decrypted_password(INSCRICAO, inscricao.name, "p256dh", raise_exception=False)
	auth = get_decrypted_password(INSCRICAO, inscricao.name, "auth", raise_exception=False)
	if not (p256dh and auth):
		return 0
	corpo = cifrar(json.dumps(carga, ensure_ascii=False).encode(), p256dh, auth)
	resposta = requests.post(
		inscricao.endpoint,
		data=corpo,
		headers={
			"Authorization": cabecalho_vapid(inscricao.endpoint, config),
			"Content-Encoding": "aes128gcm",
			"Content-Type": "application/octet-stream",
			"TTL": str(TTL_SEGUNDOS),
			"Urgency": "high" if urgente else "normal",
		},
		timeout=TEMPO_LIMITE,
	)
	return resposta.status_code


def _registrar_resultado(inscricao: frappe._dict, status: int) -> bool:
	"""Atualiza a saúde do aparelho; ``True`` se o serviço aceitou o push."""
	if status in (200, 201, 202):
		frappe.db.set_value(
			INSCRICAO,
			inscricao.name,
			{
				"ultimo_sucesso_em": now_datetime(),
				"falhas_consecutivas": 0,
				"pushes_sem_recibo": cint(inscricao.pushes_sem_recibo) + 1,
			},
			update_modified=False,
		)
		return True
	if status in (404, 410):
		# A inscrição acabou (app apagado, permissão revogada): some daqui também (LGPD).
		apagar_inscricoes([inscricao.name])
		return False
	falhas = cint(frappe.db.get_value(INSCRICAO, inscricao.name, "falhas_consecutivas")) + 1
	valores = {"falhas_consecutivas": falhas}
	if falhas >= FALHAS_PARA_DESATIVAR:
		valores["ativa"] = 0
	frappe.db.set_value(INSCRICAO, inscricao.name, valores, update_modified=False)
	return False


def entregar(notificacao: str, whatsapp_reserva: dict | None = None) -> str:
	"""Job: manda o push da notificação para os aparelhos da pessoa.

	Se nenhum aparelho aceitar e houver ``whatsapp_reserva`` (aviso informativo que deixou de ir
	pelo WhatsApp porque a pessoa tinha aparelho confiável), o WhatsApp sai agora.
	Devolve o ``push_status`` gravado.
	"""
	from gris.utils import notificacoes as central

	logger = obter_logger(NOME_LOGGER)
	dados = frappe.db.get_value(
		NOTIFICACAO,
		notificacao,
		[
			"name",
			"usuario",
			"tipo",
			"titulo",
			"resumo",
			"link",
			"rotulo_acao",
			"criticidade",
			"token_recebimento",
		],
		as_dict=True,
	)
	if not dados:
		return ""
	config = configuracao()
	aparelhos = aparelhos_ativos(dados.usuario) if liberado_para(dados.usuario, config) else []
	aceitos = 0
	nao_lidas = central.contar_nao_lidas(dados.usuario)
	for aparelho in aparelhos:
		carga = carga_da_notificacao(dados, aparelho.name, nao_lidas)
		try:
			status = enviar_para(aparelho, carga, config, urgente=dados.criticidade != "Informativa")
		except Exception:
			logger.exception(f"Push não saiu para o aparelho {aparelho.name}.")
			status = 0
		metrica(f"push_http_{status or 'erro'}")
		aceitos += _registrar_resultado(aparelho, status)

	if aceitos:
		situacao = "Enviada"
	elif aparelhos:
		situacao = "Falhou"
	else:
		situacao = "Sem aparelho"
	frappe.db.set_value(
		NOTIFICACAO,
		notificacao,
		{"push_status": situacao, "push_enviado_em": now_datetime() if aceitos else None},
		update_modified=False,
	)
	if not aceitos and whatsapp_reserva:
		central.enviar_whatsapp_de_reserva(whatsapp_reserva, notificacao)
	return situacao


def novo_token() -> str:
	return secrets.token_urlsafe(24)


def enfileirar(notificacao: str, whatsapp_reserva: dict | None = None) -> None:
	frappe.enqueue(
		"gris.utils.push.entregar",
		queue="short",
		enqueue_after_commit=True,
		notificacao=notificacao,
		whatsapp_reserva=whatsapp_reserva,
	)


# ─── Recibo e limpeza ─────────────────────────────────────────────────────────


def confirmar_recebimento(token: str, aparelho: str) -> bool:
	"""O service worker mostrou o push: grava o recibo e devolve a confiança ao aparelho."""
	token = (token or "").strip()
	if len(token) < 16:
		return False
	notificacao = frappe.db.get_value(
		NOTIFICACAO, {"token_recebimento": token}, ["name", "usuario"], as_dict=True
	)
	if not notificacao:
		return False
	frappe.db.set_value(
		NOTIFICACAO,
		notificacao.name,
		{"push_status": "Recebida", "push_recebido_em": now_datetime()},
		update_modified=False,
	)
	if aparelho and frappe.db.exists(INSCRICAO, {"name": aparelho, "usuario": notificacao.usuario}):
		frappe.db.set_value(
			INSCRICAO,
			aparelho,
			{"pushes_sem_recibo": 0, "ultimo_contato_em": now_datetime()},
			update_modified=False,
		)
	return True


def limpar_inscricoes_ociosas() -> None:
	"""Diário: apaga aparelho desativado ou sem contato há ``dias_inscricao_ociosa`` (LGPD)."""
	limite = add_days(now_datetime(), -configuracao()["dias_ociosa"])
	desativadas = frappe.get_all(INSCRICAO, filters={"ativa": 0}, pluck="name")
	sem_contato = frappe.get_all(
		INSCRICAO, filters={"ultimo_contato_em": ["is", "not set"], "criada_em": ["<", limite]}, pluck="name"
	)
	ociosas = frappe.get_all(INSCRICAO, filters={"ultimo_contato_em": ["<", limite]}, pluck="name")
	apagar_inscricoes(list({*desativadas, *ociosas, *sem_contato}))


def ao_atualizar_usuario(doc, method=None) -> None:
	"""Usuário desativado não recebe mais push: as inscrições dele são apagadas."""
	if not cint(doc.enabled):
		apagar_inscricoes_de(doc.name)
