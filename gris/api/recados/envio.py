"""Envio dos recados pelo WhatsApp.

Um recado publicado vai, uma vez só, para os grupos escolhidos e, se a gestão pediu e o
público couber no limite, para cada pessoa dos públicos. O limite existe porque todo
envio do GRIS sai pelo mesmo número: em 24/10/2026 uma rajada de ~150 mensagens fez o
WhatsApp remover o aparelho por 16 dias. Para públicos grandes, o caminho é o grupo.

Quando sai:

- ao gravar um recado publicado que já está no ar (`agendar_envio_se_devido`, chamado
  pelo `on_update` do DocType);
- pelo job agendado (`enviar_agendados`), para os recados com data futura que chegaram
  na hora. Ele só olha as últimas 24 horas: um recado antigo nunca dispara de repente.

`whatsapp_enviado_em` é a trava: é marcado (com commit) antes do primeiro envio, então
um job repetido ou um segundo save não mandam nada de novo. Para mandar outra vez, a
gestão usa "Reenviar", que limpa a marca.
"""

from __future__ import annotations

import re

import frappe
from frappe.query_builder import Order
from frappe.utils import add_to_date, get_datetime, get_url, now_datetime, strip_html

from gris.api.recados.constantes import (
	LIMITE_DO_TEXTO_NO_WHATSAPP,
	LIMITE_INDIVIDUAL_PADRAO,
	LOG_GRUPO,
	LOG_PADRAO,
	LOG_POR_TIPO,
	RECADO_DOCTYPE,
	ROTA_MURAL,
	SETTINGS_DOCTYPE,
	STATUS_PUBLICADO,
)
from gris.api.recados.publico import destinatarios_individuais
from gris.utils import whatsapp
from gris.utils.job_logger import definir_resumo, metrica, obter_logger
from gris.utils.whatsapp_errors import WhatsAppConfigurationError

JANELA_DOS_AGENDADOS_HORAS = 24
TIMEOUT_DO_ENVIO = 1800


def _logger():
	return obter_logger("recados")


# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------


def whatsapp_habilitado() -> bool:
	valor = frappe.db.get_single_value(SETTINGS_DOCTYPE, "whatsapp_habilitado")
	return bool(int(valor or 0))


def limite_individual() -> int:
	valor = frappe.db.get_single_value(SETTINGS_DOCTYPE, "limite_envio_individual")
	return int(valor) if valor not in (None, "") else LIMITE_INDIVIDUAL_PADRAO


# ---------------------------------------------------------------------------
# Quando enviar
# ---------------------------------------------------------------------------


def tem_o_que_enviar(doc) -> bool:
	return bool(doc.get("grupos_whatsapp")) or bool(doc.get("enviar_individual") and doc.get("publicos"))


def esta_no_ar(doc, agora=None) -> bool:
	agora = agora or now_datetime()
	if doc.get("status") != STATUS_PUBLICADO:
		return False
	if doc.get("publicar_em") and get_datetime(doc.publicar_em) > agora:
		return False
	if doc.get("expira_em") and get_datetime(doc.expira_em) <= agora:
		return False
	return True


def deve_enviar(doc, agora=None) -> bool:
	return (
		not doc.get("whatsapp_enviado_em")
		and esta_no_ar(doc, agora)
		and tem_o_que_enviar(doc)
		and whatsapp_habilitado()
	)


def _enfileirar(name: str) -> None:
	frappe.enqueue(
		"gris.api.recados.envio.enviar_recado",
		queue="long",
		timeout=TIMEOUT_DO_ENVIO,
		enqueue_after_commit=True,
		job_id=f"recado-whatsapp-{name}",
		deduplicate=True,
		name=name,
	)


def agendar_envio_se_devido(doc) -> bool:
	if not deve_enviar(doc):
		return False
	_enfileirar(doc.name)
	return True


def enviar_agendados() -> None:
	"""Job agendado: os recados que chegaram na hora e ainda não foram enviados."""
	log = _logger()
	if not whatsapp_habilitado():
		definir_resumo("Envio de recados pelo WhatsApp desligado nas configurações.")
		return
	agora = now_datetime()
	recado = frappe.qb.DocType(RECADO_DOCTYPE)
	nomes = [
		linha[0]
		for linha in (
			frappe.qb.from_(recado)
			.select(recado.name)
			.where(recado.status == STATUS_PUBLICADO)
			.where(recado.whatsapp_enviado_em.isnull())
			.where(recado.publicar_em <= agora)
			.where(recado.publicar_em >= add_to_date(agora, hours=-JANELA_DOS_AGENDADOS_HORAS))
			.where(recado.expira_em.isnull() | (recado.expira_em > agora))
			.orderby(recado.publicar_em, order=Order.asc)
		).run()
	]
	enfileirados = 0
	for name in nomes:
		if tem_o_que_enviar(frappe.get_doc(RECADO_DOCTYPE, name)):
			_enfileirar(name)
			enfileirados += 1
	metrica("recados_enfileirados", enfileirados, incrementar=False)
	log.info(f"{enfileirados} recado(s) agendado(s) enfileirado(s) para o WhatsApp.")
	definir_resumo(
		f"{enfileirados} recado(s) agendado(s) foram para a fila do WhatsApp."
		if enfileirados
		else "Nenhum recado agendado chegou na hora."
	)


# ---------------------------------------------------------------------------
# A mensagem
# ---------------------------------------------------------------------------


def texto_simples(html: str | None) -> str:
	"""HTML do editor em texto de WhatsApp, com os parágrafos preservados.

	As quebras viram `\\n` antes do `strip_html`, senão os parágrafos grudam.
	"""
	bruto = re.sub(r"(?i)<br\s*/?>", "\n", html or "")
	bruto = re.sub(r"(?i)</(p|div|li|h[1-6])>", "\n", bruto)
	bruto = re.sub(r"(?i)<li[^>]*>", "• ", bruto)
	texto = strip_html(bruto)
	texto = "\n".join(linha.strip() for linha in texto.splitlines())
	return re.sub(r"\n{3,}", "\n\n", texto).strip()


def link_do_recado(name: str) -> str:
	return get_url(f"{ROTA_MURAL}#recado-{name}")


def montar_mensagem(doc) -> str:
	titulo = f"*{doc.categoria}: {doc.titulo}*" if doc.get("categoria") else f"*{doc.titulo}*"
	texto = texto_simples(doc.get("conteudo"))
	if len(texto) > LIMITE_DO_TEXTO_NO_WHATSAPP:
		texto = texto[:LIMITE_DO_TEXTO_NO_WHATSAPP].rsplit(" ", 1)[0].rstrip() + "…"
	partes = [titulo]
	if texto:
		partes.append(texto)
	partes.append(f"Leia no mural: {link_do_recado(doc.name)}")
	return "\n\n".join(partes)


# ---------------------------------------------------------------------------
# O envio
# ---------------------------------------------------------------------------


def _commit() -> None:
	frappe.db.commit()  # nosemgrep


def _marcar_enviado(name: str) -> bool:
	"""Trava o recado para este envio. False quando outro envio já o marcou."""
	enviado = frappe.db.get_value(RECADO_DOCTYPE, name, "whatsapp_enviado_em", for_update=True)
	if enviado:
		return False
	frappe.db.set_value(RECADO_DOCTYPE, name, "whatsapp_enviado_em", now_datetime(), update_modified=False)
	# A marca precisa valer antes da primeira mensagem: se o job cair no meio, rodar de
	# novo mandaria tudo outra vez para quem já recebeu.
	_commit()
	return True


def _gravar_resumo(name: str, resumo: str) -> None:
	frappe.db.set_value(RECADO_DOCTYPE, name, "whatsapp_resumo", resumo, update_modified=False)
	_commit()


def enviar_recado(name: str) -> dict:
	"""Job: manda o recado para os grupos e, se couber no limite, para cada pessoa."""
	log = _logger()
	if not frappe.db.exists(RECADO_DOCTYPE, name):
		definir_resumo(f"Recado {name} não existe mais.")
		return {"enviado": False}

	doc = frappe.get_doc(RECADO_DOCTYPE, name)
	if not deve_enviar(doc) or not _marcar_enviado(name):
		definir_resumo(f"Recado {doc.titulo!r}: nada a enviar (já enviado, fora do ar ou sem destino).")
		return {"enviado": False}

	mensagem = montar_mensagem(doc)
	assunto = f"Recado: {doc.titulo}"
	contagem = {"grupos_ok": 0, "grupos_falha": 0, "pessoas_ok": 0, "pessoas_falha": 0}
	partes: list[str] = []

	try:
		for grupo in doc.grupos_whatsapp or []:
			try:
				whatsapp.enviar_para_grupo(
					grupo.grupo_jid,
					mensagem,
					enqueue=False,
					contexto={
						"assunto": assunto,
						"destinatario_tipo": LOG_GRUPO,
						"destinatario_nome": grupo.rotulo,
					},
				)
				contagem["grupos_ok"] += 1
			except WhatsAppConfigurationError:
				raise
			except Exception:
				contagem["grupos_falha"] += 1
				log.exception(f"Recado {name}: falha ao enviar para o grupo {grupo.rotulo}.")

		if doc.enviar_individual and doc.publicos:
			destinatarios = destinatarios_individuais(doc.publicos)
			limite = limite_individual()
			if len(destinatarios) > limite:
				partes.append(
					f"envio individual não feito: {len(destinatarios)} pessoas passam do limite de {limite}"
				)
				log.warning(
					f"Recado {name}: {len(destinatarios)} destinatários, acima do limite de {limite}."
				)
			else:
				for pessoa in destinatarios:
					try:
						whatsapp.enviar_texto(
							pessoa.telefone,
							mensagem,
							enqueue=False,
							contexto={
								"assunto": assunto,
								"destinatario_tipo": LOG_POR_TIPO.get(pessoa.tipo, LOG_PADRAO),
								"destinatario_nome": pessoa.nome,
							},
						)
						contagem["pessoas_ok"] += 1
					except WhatsAppConfigurationError:
						raise
					except Exception:
						contagem["pessoas_falha"] += 1
						log.exception(f"Recado {name}: falha ao enviar para {pessoa.nome}.")
	except WhatsAppConfigurationError as erro:
		partes.append(f"WhatsApp indisponível: {erro}")
		log.warning(f"Recado {name}: WhatsApp indisponível ({erro}).")

	for chave, valor in contagem.items():
		metrica(chave, valor, incrementar=False)

	resumo = _resumo(contagem, partes)
	_gravar_resumo(name, resumo)
	definir_resumo(f"Recado {doc.titulo!r}: {resumo}")
	return {"enviado": True, "resumo": resumo, **contagem}


def _resumo(contagem: dict, extras: list[str]) -> str:
	partes = []
	if contagem["grupos_ok"] or contagem["grupos_falha"]:
		texto = f"{contagem['grupos_ok']} grupo(s)"
		if contagem["grupos_falha"]:
			texto += f", {contagem['grupos_falha']} com falha"
		partes.append(texto)
	if contagem["pessoas_ok"] or contagem["pessoas_falha"]:
		texto = f"{contagem['pessoas_ok']} pessoa(s)"
		if contagem["pessoas_falha"]:
			texto += f", {contagem['pessoas_falha']} com falha"
		partes.append(texto)
	partes.extend(extras)
	return "; ".join(partes) or "nada enviado"


def reenviar(name: str) -> bool:
	"""Limpa a trava e manda de novo, se o recado ainda estiver no ar."""
	frappe.db.set_value(
		RECADO_DOCTYPE,
		name,
		{"whatsapp_enviado_em": None, "whatsapp_resumo": None},
		update_modified=False,
	)
	return agendar_envio_se_devido(frappe.get_doc(RECADO_DOCTYPE, name))
