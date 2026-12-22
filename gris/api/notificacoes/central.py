# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""API da central de notificações (sino da topbar e página ``/notificacoes``).

Tudo aqui lê e grava só as notificações de ``frappe.session.user``: o DocType ``Notificacao``
não tem permissão de portal, então as consultas usam ``frappe.get_all``/``frappe.db`` com o
filtro de usuário explícito em cada uma. Visitante recebe 403.

Spec: ``docs/specs/central-de-notificacoes/spec.md`` (RF-01 a RF-05, RNF-01).
"""

from __future__ import annotations

import hashlib
from typing import Any

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from gris.utils import notificacoes as central
from gris.utils import notificacoes_tipos as tipos

DOCTYPE = central.DOCTYPE
LIMITE_MAXIMO = 50
CAMPOS = (
	"name",
	"titulo",
	"resumo",
	"categoria",
	"criticidade",
	"link",
	"rotulo_acao",
	"lida_em",
	"creation",
	"log_whatsapp",
	"push_status",
)

# push_status → texto do selo "Celular · …". "Sem aparelho" e vazio: o push nem foi tentado.
ESTADO_DO_PUSH = {"Enviada": "enviada", "Recebida": "recebida", "Falhou": "não entregue"}

DIAS_DA_SEMANA = ("seg.", "ter.", "qua.", "qui.", "sex.", "sáb.", "dom.")


def _usuario() -> str:
	usuario = frappe.session.user
	if not usuario or usuario == "Guest":
		frappe.throw(_("Entre no portal para ver suas notificações."), frappe.PermissionError)
	return usuario


# ─── Apresentação ─────────────────────────────────────────────────────────────


def quando(momento, agora=None) -> str:
	"""Data relativa curta: "agora", "há 5 min", "há 2 h", "ontem, 19:40", "seg., 15/12"."""
	momento = get_datetime(momento)
	agora = agora or now_datetime()
	segundos = (agora - momento).total_seconds()
	if segundos < 60:
		return "agora"
	if segundos < 3600:
		return f"há {int(segundos // 60)} min"
	dias = (agora.date() - momento.date()).days
	if dias == 0:
		return f"há {int(segundos // 3600)} h"
	if dias == 1:
		return f"ontem, {momento:%H:%M}"
	if dias < 7:
		return f"{DIAS_DA_SEMANA[momento.weekday()]}, {momento:%d/%m}"
	if momento.year == agora.year:
		return f"{momento:%d/%m}"
	return f"{momento:%d/%m/%Y}"


def grupo_do_dia(momento, agora=None) -> str:
	"""Grupo da página: Hoje, Ontem, Esta semana ou Anteriores."""
	momento = get_datetime(momento)
	agora = agora or now_datetime()
	dias = (agora.date() - momento.date()).days
	if dias <= 0:
		return "Hoje"
	if dias == 1:
		return "Ontem"
	if dias < 7:
		return "Esta semana"
	return "Anteriores"


def _estado_do_whatsapp(log: dict | None) -> str:
	if not log:
		return "não enviada"
	status = log.get("status")
	if status == "Na fila":
		return "na fila"
	if status in ("Falhou", "Cancelada"):
		return "não enviada"
	entrega = log.get("entrega")
	if entrega == "Lida":
		return "lida"
	if entrega == "Entregue":
		return "entregue"
	return "enviada"


def _canais(item: dict, log: dict | None) -> list[dict[str, str]]:
	canais = []
	if item.get("log_whatsapp"):
		estado = _estado_do_whatsapp(log)
		canais.append({"canal": "whatsapp", "estado": estado, "rotulo": f"WhatsApp · {estado}"})
	estado_push = ESTADO_DO_PUSH.get(item.get("push_status") or "")
	if estado_push:
		canais.append({"canal": "push", "estado": estado_push, "rotulo": f"Celular · {estado_push}"})
	return canais


def _texto_dos_canais(canais: list[dict]) -> str:
	nomes = [{"whatsapp": "WhatsApp", "push": "celular"}[c["canal"]] for c in canais]
	if not nomes:
		return "Só aqui"
	texto = " e ".join(nomes)
	return texto[0].upper() + texto[1:]


def serializar(item: dict, log: dict | None = None, agora=None) -> dict[str, Any]:
	canais = _canais(item, log)
	categoria = item.get("categoria") or tipos.SISTEMA
	return {
		"name": item["name"],
		"titulo": item.get("titulo") or "",
		"resumo": item.get("resumo") or "",
		"categoria": categoria,
		"classe": tipos.CLASSE_DA_CATEGORIA.get(categoria, "sistema"),
		"icone": tipos.ICONE_DA_CATEGORIA.get(categoria, "bell"),
		"lida": bool(item.get("lida_em")),
		"quando": quando(item["creation"], agora),
		"grupo": grupo_do_dia(item["creation"], agora),
		"criada_em": str(item["creation"]),
		"url": f"/notificacoes/abrir/{item['name']}",
		"rotulo_acao": (item.get("rotulo_acao") or "") if item.get("link") else "",
		"canais": canais,
		"canais_texto": _texto_dos_canais(canais),
		"tem_mensagem_whatsapp": bool(item.get("log_whatsapp") and log),
	}


def _logs(itens: list[dict]) -> dict[str, dict]:
	nomes = [i["log_whatsapp"] for i in itens if i.get("log_whatsapp")]
	if not nomes:
		return {}
	linhas = frappe.get_all(
		central.LOG_DOCTYPE,
		filters={"name": ["in", nomes]},
		fields=["name", "status", "entrega"],
	)
	return {linha.name: linha for linha in linhas}


# ─── Leitura ──────────────────────────────────────────────────────────────────


@frappe.whitelist(methods=["GET"])
def listar(
	limite: int = 10,
	antes_de: str | None = None,
	so_nao_lidas: int = 0,
	categoria: str | None = None,
) -> dict[str, Any]:
	"""As notificações da pessoa, da mais nova para a mais antiga.

	Paginação por cursor: ``antes_de`` é o ``criada_em`` do último item da página anterior
	(sem ``OFFSET``, que fica mais lento a cada página).
	"""
	usuario = _usuario()
	limite = max(1, min(int(limite or 10), LIMITE_MAXIMO))
	filtros: dict[str, Any] = {"usuario": usuario}
	if antes_de:
		filtros["creation"] = ["<", get_datetime(antes_de)]
	if int(so_nao_lidas or 0):
		filtros["lida_em"] = ["is", "not set"]
	if categoria:
		filtros["categoria"] = categoria

	itens = frappe.get_all(
		DOCTYPE,
		filters=filtros,
		fields=list(CAMPOS),
		order_by="creation desc",
		limit_page_length=limite + 1,
	)
	tem_mais = len(itens) > limite
	itens = itens[:limite]
	logs = _logs(itens)
	agora = now_datetime()
	resposta: dict[str, Any] = {
		"itens": [serializar(i, logs.get(i.log_whatsapp), agora) for i in itens],
		"tem_mais": tem_mais,
		"proximo": str(itens[-1].creation) if tem_mais and itens else None,
		"nao_lidas": central.contar_nao_lidas(usuario),
	}
	if not antes_de:
		categorias = frappe.get_all(DOCTYPE, filters={"usuario": usuario}, pluck="categoria", distinct=True)
		resposta["categorias"] = sorted(c for c in categorias if c)
	return resposta


@frappe.whitelist(methods=["GET"])
def contar_nao_lidas() -> dict[str, int]:
	return {"nao_lidas": central.contar_nao_lidas(_usuario())}


@frappe.whitelist(methods=["GET"])
def mensagem_whatsapp(name: str) -> dict[str, str]:
	"""O texto que foi pelo WhatsApp, para "Ver mensagem do WhatsApp". Só do dono."""
	usuario = _usuario()
	log = frappe.db.get_value(DOCTYPE, {"name": name, "usuario": usuario}, "log_whatsapp")
	conteudo = frappe.db.get_value(central.LOG_DOCTYPE, log, "conteudo") if log else None
	if conteudo is None:
		frappe.throw(_("Mensagem não encontrada."), frappe.DoesNotExistError)
	return {"conteudo": conteudo}


# ─── Escrita ──────────────────────────────────────────────────────────────────


def marcar_como_lida(name: str, usuario: str) -> bool:
	"""Marca uma notificação de ``usuario`` como lida. ``False`` se não for dele."""
	lida_em = frappe.db.get_value(DOCTYPE, {"name": name, "usuario": usuario}, "lida_em")
	existe = lida_em is not None or frappe.db.exists(DOCTYPE, {"name": name, "usuario": usuario})
	if not existe:
		return False
	if not lida_em:
		frappe.db.set_value(DOCTYPE, name, "lida_em", now_datetime(), update_modified=False)
	return True


@frappe.whitelist(methods=["POST"])
def marcar_lida(name: str) -> dict[str, Any]:
	usuario = _usuario()
	if not marcar_como_lida(name, usuario):
		frappe.throw(_("Notificação não encontrada."), frappe.DoesNotExistError)
	return {"ok": True, "nao_lidas": central.contar_nao_lidas(usuario)}


@frappe.whitelist(methods=["POST"])
def marcar_todas_lidas() -> dict[str, Any]:
	usuario = _usuario()
	tabela = frappe.qb.DocType(DOCTYPE)
	(
		frappe.qb.update(tabela)
		.set(tabela.lida_em, now_datetime())
		.where((tabela.usuario == usuario) & tabela.lida_em.isnull())
		.run()
	)
	return {"ok": True, "nao_lidas": 0}


# ─── Contexto do portal ───────────────────────────────────────────────────────


def contexto_do_sino(context) -> None:
	"""``update_website_context``: liga o sino e põe a contagem inicial de não lidas."""
	usuario = frappe.session.user
	context.notificacoes_nao_lidas = 0
	context.central_notificacoes_ativa = False
	context.notificacoes_push = {"liberado": False, "chave": ""}
	if not usuario or usuario == "Guest":
		return
	try:
		context.central_notificacoes_ativa = central.central_habilitada()
		if context.central_notificacoes_ativa:
			context.notificacoes_nao_lidas = central.contar_nao_lidas(usuario)
			context.notificacoes_push = _contexto_do_push(usuario)
	except Exception:
		# O sino nunca derruba uma página do portal (ex.: antes do migrate criar o DocType).
		context.central_notificacoes_ativa = False
		context.notificacoes_nao_lidas = 0
		context.notificacoes_push = {"liberado": False, "chave": ""}


def _contexto_do_push(usuario: str) -> dict[str, Any]:
	"""Se o convite de push aparece para a pessoa, e a chave pública para o navegador."""
	from gris.utils import push

	config = push.configuracao()
	liberado = push.liberado_para(usuario, config)
	return {
		"liberado": liberado,
		"chave": config["publica"] if liberado else "",
		# Marca de quem está logado (não o e-mail): troca de pessoa no mesmo navegador força a
		# ressincronização na hora, em vez de esperar o intervalo de 6 h.
		"marca": hashlib.sha256(usuario.encode()).hexdigest()[:16] if liberado else "",
	}
