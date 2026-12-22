# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Despacho único das mensagens pessoais do Gris e a central de notificações.

Toda mensagem **pessoal** sai por :func:`notificar`. Ela registra a ``Notificacao`` na central
de quem tem login e escolhe os canais pela criticidade do tipo
(``gris.utils.notificacoes_tipos``):

- **Essencial**: WhatsApp sempre (e recusa a chamada sem WhatsApp). O push, quando houver, é
  só reforço: a pessoa pode desligá-lo a qualquer momento.
- **Lembrete**: push, mais o WhatsApp que o chamador mandar.
- **Informativa**: push para quem tem aparelho confiável; o WhatsApp sai só de reserva.

Mensagem de **grupo** nunca passa por aqui: usa ``gris.utils.whatsapp.enviar_para_grupo`` e não
entra na central de ninguém.

Spec: ``docs/specs/central-de-notificacoes/``. Regra para quem escreve mensagem nova: AGENTS.md,
"Comunicações com o usuário".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlsplit

import frappe
from frappe.utils import add_months, now_datetime

from gris.utils import notificacoes_tipos as tipos
from gris.utils.job_logger import definir_resumo, metrica, obter_logger

DOCTYPE = "Notificacao"
SETTINGS_DOCTYPE = "Configuracoes de Notificacoes"
LOG_DOCTYPE = "Log de Mensagem"

LIMITE_TITULO = 80
LIMITE_RESUMO = 200
LIMITE_ROTULO = 30

_ESPACOS = re.compile(r"\s+")
# Marcação de WhatsApp (*negrito*, _itálico_, ~riscado~) não tem vez na central nem no push.
_MARCACAO_WHATSAPP = re.compile(r"[*_~`]")


@dataclass(frozen=True)
class Envio:
	"""O que :func:`notificar` fez: a notificação da central e a linha do WhatsApp, se houve."""

	notificacao: str | None
	log_whatsapp: str | None
	# Quando a mídia não saiu e foi o ``texto_de_reserva`` no lugar: o erro da mídia.
	falha_da_midia: str | None = None


# ─── Validação ────────────────────────────────────────────────────────────────


def _texto(valor: str | None, limite: int) -> str:
	"""Texto puro, numa linha, cortado em ``limite`` com reticências."""
	texto = _ESPACOS.sub(" ", _MARCACAO_WHATSAPP.sub("", valor or "")).strip()
	if len(texto) > limite:
		texto = texto[: limite - 1].rstrip() + "…"
	return texto


def link_interno(link: str | None) -> str | None:
	"""O ``link`` se for um caminho interno do portal; ``None`` se vier vazio.

	Interno = começa com uma barra só (``//host`` é outro site para o navegador) e não tem
	esquema, barra invertida, espaço nem caractere de controle. Qualquer outra coisa é erro de
	programação: levanta ``ValueError`` em vez de virar um redirecionamento aberto.
	"""
	link = (link or "").strip()
	if not link:
		return None
	# Controle e espaço também: o navegador descarta tab e quebra de linha da URL, e "/\t/host"
	# viraria "//host".
	tem_controle = any(ord(c) <= 0x20 or ord(c) == 0x7F for c in link)
	if (
		not link.startswith("/")
		or link.startswith("//")
		or "\\" in link
		or ":" in link.split("?")[0]
		or tem_controle
	):
		raise ValueError(f"Link de notificação precisa ser um caminho interno do portal: {link!r}")
	return link


def caminho(url: str | None) -> str | None:
	"""O caminho (com a query) de uma URL absoluta do próprio Gris, para virar ``link``.

	As mensagens levam o link absoluto (``https://gris.../contribuicao/abc``); a central guarda
	só o caminho, que vale em qualquer domínio do site e passa por :func:`link_interno`.
	"""
	url = (url or "").strip()
	if not url:
		return None
	partes = urlsplit(url)
	caminho_ = partes.path or "/"
	if not caminho_.startswith("/"):
		caminho_ = "/" + caminho_
	return caminho_ + (f"?{partes.query}" if partes.query else "")


def primeiro_nome(nome: str | None) -> str:
	"""Só o primeiro nome: o texto da notificação aparece na tela bloqueada."""
	return (nome or "").strip().split(" ")[0] if nome else ""


def _e_grupo(numero: str | None) -> bool:
	return (numero or "").strip().endswith("@g.us")


def central_habilitada() -> bool:
	# Lido pelo dict cru: num Check, o get_single_value converte "nunca salvo" em 0, e o padrão
	# do campo é ligado.
	valor = frappe.db.get_singles_dict(SETTINGS_DOCTYPE).get("habilitar_central")
	if valor in (None, ""):
		return True
	return bool(int(valor))


def _usuario_valido(usuario: str | None) -> str | None:
	usuario = (usuario or "").strip()
	if not usuario or usuario == "Guest":
		return None
	if not frappe.db.get_value("User", usuario, "enabled"):
		return None
	return usuario


def tem_aparelho_confiavel(usuario: str | None) -> bool:
	"""Se a pessoa tem um aparelho que recebe push com confirmação recente (``gris.utils.push``)."""
	from gris.utils import push

	return push.tem_aparelho_confiavel(usuario)


# ─── Despacho ─────────────────────────────────────────────────────────────────


def notificar(
	usuario: str | None,
	tipo: str,
	*,
	titulo: str,
	resumo: str = "",
	link: str | None = None,
	rotulo_acao: str | None = None,
	referencia: tuple[str, str] | None = None,
	whatsapp: dict | None = None,
	agrupar: dict | None = None,
) -> Envio:
	"""Registra a notificação na central de ``usuario`` e envia pelos canais do tipo.

	Args:
		usuario: ``User`` de quem recebe. ``None`` (convidado externo, responsável sem login):
			nada entra na central e a mensagem sai só pelo WhatsApp, como antes.
		tipo: chave de ``gris.utils.notificacoes_tipos.TIPOS``.
		titulo, resumo: o que a central (e a tela bloqueada, no push) mostra. Texto puro: sem
			valores, CPF, dado de saúde ou nome completo de criança. Cortados em 80 e 200.
		link: caminho interno do portal aonde o botão de ação leva.
		rotulo_acao: texto do botão (até 30), ex.: "Pagar contribuição".
		referencia: ``(doctype, name)`` de onde a notificação nasceu. Apagar esse documento
			apaga as notificações dele (``apagar_notificacoes_de``).
		whatsapp: o envio de WhatsApp, como as funções de ``gris.utils.whatsapp`` recebem:
			``numero`` e ``mensagem`` (texto) ou ``midia`` (kwargs de ``enviar_midia``), mais
			``contexto``, ``enqueue`` e ``fila`` (dict com as opções da fila). Com ``midia``,
			``texto_de_reserva`` sai no lugar se a mídia der erro (menos integração desligada,
			número sem WhatsApp ou instância caída, em que o texto também não passaria).
		agrupar: para avisos que chegam em rajada ou se repetem (edição em lote do calendário,
			lembrete diário de aprovação). Se a pessoa tem uma notificação não lida do mesmo
			tipo dentro de ``janela`` (padrão: 1 hora), ela é atualizada e sobe para o topo em
			vez de nascer outra: ``titulo`` e ``resumo`` deste dict (com ``{n}``, o total de
			avisos juntados), mais ``link`` e ``rotulo_acao`` opcionais.
			``mesma_referencia=True`` só junta avisos da mesma ``referencia``.

	Returns:
		:class:`Envio` com o ``name`` da notificação e da linha do Log de Mensagem.

	Raises:
		ValueError: tipo desconhecido, link externo, destino de grupo ou tipo essencial sem
			WhatsApp. Erros do WhatsApp (ex.: integração desligada com ``enqueue=False``)
			sobem como hoje, depois de a notificação ficar registrada na central.
	"""
	definicao = tipos.tipo(tipo)
	link = link_interno(link)
	if whatsapp and _e_grupo(whatsapp.get("numero")):
		raise ValueError("Mensagem de grupo não é notificação: use enviar_para_grupo.")
	if definicao.criticidade == tipos.ESSENCIAL and not whatsapp:
		raise ValueError(
			f"O tipo {tipo!r} é essencial: precisa sair pelo WhatsApp (o push pode estar desligado)."
		)

	usuario = _usuario_valido(usuario)
	nome = None
	if usuario and central_habilitada():
		nome = _registrar(
			usuario,
			tipo,
			definicao,
			titulo=titulo,
			resumo=resumo,
			link=link,
			rotulo_acao=rotulo_acao,
			referencia=referencia,
			agrupar=agrupar,
		)

	log = falha = None
	# Sem notificação (central desligada ou sem login) não há push: o WhatsApp sai sempre.
	pelo_whatsapp = bool(whatsapp and (not nome or _vai_pelo_whatsapp(definicao, usuario)))
	if pelo_whatsapp:
		log, falha = _enviar_whatsapp(whatsapp, nome)

	if nome:
		# Informativo que não foi pelo WhatsApp leva o WhatsApp junto, de reserva: sai se
		# nenhum aparelho aceitar o push.
		_enfileirar_push(nome, usuario, None if pelo_whatsapp else whatsapp)

	return Envio(notificacao=nome, log_whatsapp=log, falha_da_midia=falha)


def _enfileirar_push(notificacao: str, usuario: str, whatsapp_reserva: dict | None) -> None:
	from gris.utils import push

	if push.tem_aparelho_ativo(usuario) and push.liberado_para(usuario):
		push.enfileirar(notificacao, whatsapp_reserva)
	elif whatsapp_reserva:
		# O aparelho confiável sumiu entre a decisão e aqui: o WhatsApp não pode se perder.
		enviar_whatsapp_de_reserva(whatsapp_reserva, notificacao)


def enviar_whatsapp_de_reserva(whatsapp: dict, notificacao: str) -> str | None:
	"""O WhatsApp de um informativo cujo push não chegou a nenhum aparelho."""
	try:
		log, _falha = _enviar_whatsapp(whatsapp, notificacao)
	except Exception:
		frappe.log_error(
			message=frappe.get_traceback(), title=f"WhatsApp de reserva da notificação {notificacao}"
		)
		return None
	return log


def _vai_pelo_whatsapp(definicao: tipos.TipoDeNotificacao, usuario: str | None) -> bool:
	if definicao.criticidade == tipos.INFORMATIVA:
		return not (usuario and tem_aparelho_confiavel(usuario))
	return True


def _registrar(
	usuario: str,
	tipo: str,
	definicao: tipos.TipoDeNotificacao,
	*,
	titulo: str,
	resumo: str,
	link: str | None,
	rotulo_acao: str | None,
	referencia: tuple[str, str] | None,
	agrupar: dict | None = None,
) -> str:
	from gris.utils import push

	if agrupar:
		agrupada = _agrupar(usuario, tipo, agrupar, link=link, rotulo_acao=rotulo_acao, referencia=referencia)
		if agrupada:
			return agrupada
	referencia_doctype, referencia_name = referencia or (None, None)
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"usuario": usuario,
			"tipo": tipo,
			"categoria": definicao.categoria,
			"criticidade": definicao.criticidade,
			"titulo": _texto(titulo, LIMITE_TITULO) or "Aviso do Gris",
			"resumo": _texto(resumo, LIMITE_RESUMO),
			"link": link,
			"rotulo_acao": _texto(rotulo_acao, LIMITE_ROTULO) if link else "",
			"referencia_doctype": referencia_doctype,
			"referencia_name": referencia_name,
			"token_recebimento": push.novo_token(),
		}
	)
	# Registro de sistema, feito por job ou por quem disparou a mensagem (que não é o
	# destinatário): o DocType não tem permissão para ninguém além do System Manager, e quem lê
	# é sempre a API da central, filtrando pelo usuário da sessão.
	doc.insert(ignore_permissions=True)
	return doc.name


JANELA_DE_AGRUPAMENTO = timedelta(hours=1)


def _agrupar(
	usuario: str,
	tipo: str,
	agrupar: dict,
	*,
	link: str | None,
	rotulo_acao: str | None,
	referencia: tuple[str, str] | None,
) -> str | None:
	"""Junta o aviso à notificação não lida do mesmo tipo dentro da janela, se houver."""
	agora = now_datetime()
	filtros = {
		"usuario": usuario,
		"tipo": tipo,
		"lida_em": ["is", "not set"],
		"creation": [">=", agora - agrupar.get("janela", JANELA_DE_AGRUPAMENTO)],
	}
	if agrupar.get("mesma_referencia"):
		referencia_doctype, referencia_name = referencia or (None, None)
		filtros.update(referencia_doctype=referencia_doctype or "", referencia_name=referencia_name or "")
	existente = frappe.db.get_value(
		DOCTYPE,
		filtros,
		["name", "agrupadas"],
		as_dict=True,
		order_by="creation desc",
	)
	if not existente:
		return None
	total = int(existente.agrupadas or 1) + 1
	link = link_interno(agrupar.get("link")) if "link" in agrupar else link
	rotulo = agrupar.get("rotulo_acao", rotulo_acao)
	frappe.db.set_value(
		DOCTYPE,
		existente.name,
		{
			"agrupadas": total,
			"titulo": _texto(agrupar["titulo"].format(n=total), LIMITE_TITULO),
			"resumo": _texto(agrupar.get("resumo", "").format(n=total), LIMITE_RESUMO),
			"link": link,
			"rotulo_acao": _texto(rotulo, LIMITE_ROTULO) if link else "",
			# Sobe para o topo da lista: é o aviso mais recente.
			"creation": agora,
		},
		update_modified=False,
	)
	return existente.name


def _enviar_whatsapp(whatsapp: dict, notificacao: str | None) -> tuple[str | None, str | None]:
	from gris.utils import whatsapp as transporte
	from gris.utils.whatsapp_errors import (
		WhatsAppConfigurationError,
		WhatsAppDesconectadoError,
		WhatsAppNumberNotFoundError,
	)

	contexto = dict(whatsapp.get("contexto") or {})
	if notificacao:
		contexto["notificacao"] = notificacao
	comum = {
		"enqueue": whatsapp.get("enqueue", True),
		"contexto": contexto,
		**(whatsapp.get("fila") or {}),
	}
	falha = None
	try:
		if whatsapp.get("midia"):
			try:
				midia = dict(whatsapp["midia"])
				log = transporte.enviar_midia(
					whatsapp["numero"], midia.pop("tipo"), midia.pop("url_ou_base64"), **midia, **comum
				)
			except (WhatsAppConfigurationError, WhatsAppDesconectadoError, WhatsAppNumberNotFoundError):
				raise
			except Exception as exc:
				if not whatsapp.get("texto_de_reserva"):
					raise
				falha = str(exc) or exc.__class__.__name__
				log = transporte.enviar_texto(whatsapp["numero"], whatsapp["texto_de_reserva"], **comum)
		else:
			log = transporte.enviar_texto(whatsapp["numero"], whatsapp["mensagem"], **comum)
	finally:
		# Com a integração desligada a função devolve None (ou levanta), mas a linha "Falhou"
		# existe e aponta para a notificação: é por ela que a central mostra "não enviada".
		if notificacao:
			_ligar_log(notificacao)
	return log, falha


def _ligar_log(notificacao: str) -> None:
	log = frappe.db.get_value(LOG_DOCTYPE, {"notificacao": notificacao}, "name", order_by="creation desc")
	if log:
		frappe.db.set_value(DOCTYPE, notificacao, "log_whatsapp", log, update_modified=False)


# ─── Leitura ──────────────────────────────────────────────────────────────────


def contar_nao_lidas(usuario: str) -> int:
	if not usuario or usuario == "Guest":
		return 0
	return frappe.db.count(DOCTYPE, {"usuario": usuario, "lida_em": ["is", "not set"]})


# ─── Limpeza ──────────────────────────────────────────────────────────────────


def apagar_notificacoes_de(doctype: str, name: str) -> None:
	"""Apaga as notificações nascidas de um documento que está sendo apagado.

	Mesmo motivo do ``Log de Mensagem`` no ``on_trash`` do jovem do funil e do associado: o
	texto fala da pessoa apagada, e o histórico dela não pode sobreviver a isso (LGPD).
	"""
	if doctype and name:
		frappe.db.delete(DOCTYPE, {"referencia_doctype": doctype, "referencia_name": name})


def ao_apagar_usuario(doc, method=None) -> None:
	"""``User.on_trash``: a central e os aparelhos de push da pessoa vão junto."""
	from gris.utils import push

	frappe.db.delete(DOCTYPE, {"usuario": doc.name})
	push.apagar_inscricoes_de(doc.name)


def limpar_antigas() -> None:
	"""Job diário: apaga as notificações mais velhas que a retenção configurada (padrão 12)."""
	logger = obter_logger("notificacoes_limpeza")
	meses = frappe.db.get_singles_dict(SETTINGS_DOCTYPE).get("retencao_meses")
	meses = 12 if meses in (None, "") else int(meses)
	if meses <= 0:
		definir_resumo("Retenção desligada (0 meses): nada apagado.")
		return
	limite = add_months(now_datetime(), -meses)
	total = frappe.db.count(DOCTYPE, {"creation": ["<", limite]})
	if total:
		frappe.db.delete(DOCTYPE, {"creation": ["<", limite]})
	metrica("notificacoes_apagadas", total, incrementar=False)
	definir_resumo(f"{total} notificação(ões) com mais de {meses} meses apagada(s).")
	logger.info(f"Limpeza da central: {total} notificações anteriores a {limite} apagadas.")


__all__ = [
	"Envio",
	"apagar_notificacoes_de",
	"caminho",
	"contar_nao_lidas",
	"link_interno",
	"notificar",
	"primeiro_nome",
	"tem_aparelho_confiavel",
]
