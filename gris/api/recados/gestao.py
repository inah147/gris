"""Gestão do mural de recados pelo portal (/recados/gestao).

Escrever, agendar, publicar, fixar, ordenar, arquivar e excluir recados, e escolher quem
vê e quem recebe cada um. Todo endpoint começa por `garantir_gestor()`; depois disso, as
gravações passam pela permissão do DocType normalmente.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time

import frappe
from frappe import _
from frappe.utils import get_datetime, getdate, now_datetime

from gris.api.acessos.secoes import secao_entre, secoes_existentes
from gris.api.recados import envio
from gris.api.recados.constantes import (
	CATEGORIA_DOCTYPE,
	PAPEIS_FORA_DO_PUBLICO,
	PUBLICO_PAPEL,
	RAMOS,
	RECADO_DOCTYPE,
	SETTINGS_DOCTYPE,
	STATUS,
	STATUS_ARQUIVADO,
	STATUS_RASCUNHO,
	TIPOS_DE_PUBLICO,
)
from gris.api.recados.permissoes import garantir_gestor
from gris.api.recados.publico import destinatarios_individuais
from gris.utils.chefes import normalizar_texto

LIMITE_DE_LINHAS_DE_PUBLICO = 20

SITUACAO_RASCUNHO = "rascunho"
SITUACAO_AGENDADO = "agendado"
SITUACAO_NO_AR = "no_ar"
SITUACAO_EXPIRADO = "expirado"
SITUACAO_ARQUIVADO = "arquivado"


# ---------------------------------------------------------------------------
# Opções da página
# ---------------------------------------------------------------------------


def categorias() -> list[dict]:
	return [
		{"nome": linha.name, "cor": linha.cor or "primary", "icone": linha.icone or "megaphone"}
		for linha in frappe.get_all(
			CATEGORIA_DOCTYPE, fields=["name", "cor", "icone"], order_by="ordem asc, name asc"
		)
	]


def papeis_de_publico() -> list[str]:
	return sorted(
		nome
		for nome in frappe.get_all("Role", filters={"disabled": 0}, pluck="name")
		if nome not in PAPEIS_FORA_DO_PUBLICO
	)


def configuracoes() -> dict:
	settings = frappe.get_single(SETTINGS_DOCTYPE)
	return {
		"whatsapp_habilitado": bool(settings.whatsapp_habilitado),
		"limite_envio_individual": envio.limite_individual(),
		"grupos": [
			{"rotulo": linha.rotulo, "grupo_jid": linha.grupo_jid}
			for linha in settings.grupos_permitidos or []
		],
	}


def opcoes() -> dict:
	return {
		"tipos": list(TIPOS_DE_PUBLICO),
		"ramos": list(RAMOS),
		"secoes": secoes_existentes(),
		"papeis": papeis_de_publico(),
		"categorias": categorias(),
	}


# ---------------------------------------------------------------------------
# Lista
# ---------------------------------------------------------------------------


def situacao(linha, agora=None) -> str:
	agora = agora or now_datetime()
	if linha.status == STATUS_RASCUNHO:
		return SITUACAO_RASCUNHO
	if linha.status == STATUS_ARQUIVADO:
		return SITUACAO_ARQUIVADO
	if linha.expira_em and get_datetime(linha.expira_em) <= agora:
		return SITUACAO_EXPIRADO
	if linha.publicar_em and get_datetime(linha.publicar_em) > agora:
		return SITUACAO_AGENDADO
	return SITUACAO_NO_AR


def listar_recados() -> list[dict]:
	linhas = frappe.get_list(
		RECADO_DOCTYPE,
		fields=[
			"name",
			"titulo",
			"categoria",
			"conteudo",
			"imagem",
			"anexo",
			"status",
			"fixado",
			"ordem",
			"publicar_em",
			"expira_em",
			"para_todos",
			"enviar_individual",
			"whatsapp_enviado_em",
			"whatsapp_resumo",
			"publicado_em",
			"modified",
		],
		order_by="fixado desc, ordem asc, publicar_em desc, creation desc",
		limit_page_length=0,
	)
	if not linhas:
		return []
	nomes = [linha.name for linha in linhas]
	publicos = _filhos("Publico do Recado", "publicos", nomes, ["tipo", "ramo", "secao", "papel"])
	grupos = _filhos("Grupo de WhatsApp do Recado", "grupos_whatsapp", nomes, ["rotulo", "grupo_jid"])
	agora = now_datetime()
	return [
		{
			"name": linha.name,
			"titulo": linha.titulo,
			"categoria": linha.categoria,
			"conteudo": linha.conteudo or "",
			"imagem": linha.imagem,
			"anexo": linha.anexo,
			"status": linha.status,
			"situacao": situacao(linha, agora),
			"fixado": bool(linha.fixado),
			"ordem": linha.ordem or 0,
			"publicar_em": _iso(linha.publicar_em),
			"expira_em": _iso(linha.expira_em),
			"para_todos": bool(linha.para_todos),
			"enviar_individual": bool(linha.enviar_individual),
			"publicos": publicos.get(linha.name, []),
			"grupos": grupos.get(linha.name, []),
			"whatsapp_enviado_em": _iso(linha.whatsapp_enviado_em),
			"whatsapp_resumo": linha.whatsapp_resumo,
			"publicado_em": _iso(linha.publicado_em),
			"atualizado_em": _iso(linha.modified),
		}
		for linha in linhas
	]


def _filhos(doctype: str, campo: str, pais: list[str], campos: list[str]) -> dict[str, list[dict]]:
	por_pai: dict[str, list[dict]] = {}
	for linha in frappe.get_all(
		doctype,
		filters={"parenttype": RECADO_DOCTYPE, "parentfield": campo, "parent": ["in", pais]},
		fields=["parent", *campos],
		order_by="idx asc",
		limit_page_length=0,
	):
		por_pai.setdefault(linha.parent, []).append({c: linha.get(c) for c in campos})
	return por_pai


def _resposta(**extras) -> dict:
	return {"success": True, "recados": listar_recados(), **extras}


# ---------------------------------------------------------------------------
# Escrita
# ---------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def salvar_recado(payload: str) -> dict:
	"""Cria um recado, ou corrige um existente quando o payload traz `name`."""
	garantir_gestor()
	dados = _carregar(payload)

	name = _texto(dados.get("name"))
	doc = frappe.get_doc(RECADO_DOCTYPE, name) if name else frappe.new_doc(RECADO_DOCTYPE)

	doc.titulo = _texto(dados.get("titulo"))
	categoria = _texto(dados.get("categoria"))
	if categoria and not frappe.db.exists(CATEGORIA_DOCTYPE, categoria):
		frappe.throw(_("Categoria não encontrada."))
	doc.categoria = categoria or None
	doc.conteudo = dados.get("conteudo") or ""

	for campo in ("imagem", "anexo"):
		arquivo = _texto(dados.get(campo))
		if arquivo and arquivo != (doc.get(campo) or ""):
			_garantir_arquivo_do_usuario(arquivo)
		doc.set(campo, arquivo or None)

	status = _texto(dados.get("status")) or STATUS_RASCUNHO
	if status not in STATUS:
		frappe.throw(_("Situação inválida."))
	doc.status = status
	doc.fixado = 1 if _booleano(dados.get("fixado")) else 0
	doc.publicar_em = _data_e_hora(dados.get("publicar_em"), fim_do_dia=False)
	doc.expira_em = _data_e_hora(dados.get("expira_em"), fim_do_dia=True)

	doc.para_todos = 1 if _booleano(dados.get("para_todos")) else 0
	doc.set("publicos", [])
	for linha in _publicos(dados.get("publicos")):
		doc.append("publicos", linha)

	doc.set("grupos_whatsapp", [])
	for grupo in _grupos_escolhidos(dados.get("grupos")):
		doc.append("grupos_whatsapp", grupo)
	doc.enviar_individual = 1 if _booleano(dados.get("enviar_individual")) else 0

	if name:
		doc.save()
	else:
		# Ordem 0: entre os de ordem igual, o mais novo vem primeiro. A ordem manual
		# (`reordenar`) numera de 10 em 10, então o recado novo entra no topo.
		doc.ordem = 0
		doc.insert()
	return _resposta(name=doc.name)


@frappe.whitelist(methods=["POST"])
def mudar_status(name: str, status: str) -> dict:
	garantir_gestor()
	if status not in STATUS:
		frappe.throw(_("Situação inválida."))
	doc = frappe.get_doc(RECADO_DOCTYPE, name)
	doc.status = status
	doc.save()
	return _resposta()


@frappe.whitelist(methods=["POST"])
def alternar_fixado(name: str) -> dict:
	garantir_gestor()
	doc = frappe.get_doc(RECADO_DOCTYPE, name)
	doc.fixado = 0 if doc.fixado else 1
	# Entra no topo do grupo para onde foi, sem embaralhar a ordem de quem já estava lá.
	doc.ordem = 0
	doc.save()
	return _resposta()


@frappe.whitelist(methods=["POST"])
def reordenar(nomes: str | list) -> dict:
	"""Grava a ordem recebida (a lista inteira de um grupo, do primeiro ao último)."""
	garantir_gestor()
	lista = _carregar_lista(nomes)
	for posicao, name in enumerate(lista, start=1):
		doc = frappe.get_doc(RECADO_DOCTYPE, name)
		if (doc.ordem or 0) != posicao * 10:
			doc.ordem = posicao * 10
			doc.save()
	return _resposta()


@frappe.whitelist(methods=["POST"])
def excluir_recado(name: str) -> dict:
	garantir_gestor()
	frappe.delete_doc(RECADO_DOCTYPE, name)
	return _resposta()


@frappe.whitelist(methods=["POST"])
def reenviar_whatsapp(name: str) -> dict:
	garantir_gestor()
	frappe.get_doc(RECADO_DOCTYPE, name).check_permission("write")
	if not envio.whatsapp_habilitado():
		frappe.throw(_("O envio pelo WhatsApp está desligado nas configurações do mural."))
	if not envio.reenviar(name):
		frappe.throw(_("Só dá para reenviar um recado que está no ar e tem grupo ou envio individual."))
	return _resposta()


@frappe.whitelist(methods=["POST"])
def previa_destinatarios(payload: str) -> dict:
	"""Quantas pessoas o envio individual alcançaria, antes de gravar."""
	garantir_gestor()
	dados = _carregar(payload)
	publicos = [frappe._dict(linha) for linha in _publicos(dados.get("publicos"))]
	destinatarios = destinatarios_individuais(publicos)
	por_tipo: dict[str, int] = {}
	for pessoa in destinatarios:
		por_tipo[pessoa.tipo] = por_tipo.get(pessoa.tipo, 0) + 1
	limite = envio.limite_individual()
	return {
		"success": True,
		"total": len(destinatarios),
		"por_tipo": por_tipo,
		"limite": limite,
		"acima_do_limite": len(destinatarios) > limite,
	}


@frappe.whitelist(methods=["POST"])
def salvar_configuracoes(payload: str) -> dict:
	garantir_gestor()
	dados = _carregar(payload)
	settings = frappe.get_single(SETTINGS_DOCTYPE)
	settings.whatsapp_habilitado = 1 if _booleano(dados.get("whatsapp_habilitado")) else 0
	try:
		limite = int(dados.get("limite_envio_individual"))
	except (TypeError, ValueError):
		frappe.throw(_("Informe o limite do envio individual."))
	if limite < 0:
		frappe.throw(_("O limite não pode ser negativo."))
	settings.limite_envio_individual = limite

	settings.set("grupos_permitidos", [])
	vistos = set()
	for grupo in dados.get("grupos") or []:
		jid = _texto((grupo or {}).get("grupo_jid"))
		rotulo = _texto((grupo or {}).get("rotulo")) or jid
		if not jid or jid in vistos:
			continue
		if not jid.endswith("@g.us"):
			frappe.throw(_("{0} não é um grupo de WhatsApp.").format(rotulo))
		vistos.add(jid)
		settings.append("grupos_permitidos", {"rotulo": rotulo[:140], "grupo_jid": jid})
	settings.save()
	return {"success": True, "configuracoes": configuracoes()}


@frappe.whitelist(methods=["POST"])
def listar_grupos_disponiveis() -> dict:
	"""Os grupos do número conectado, para escolher quais a gestão de recados pode usar."""
	garantir_gestor()
	from gris.utils.whatsapp import listar_grupos_whatsapp

	try:
		grupos = listar_grupos_whatsapp()
	except Exception as erro:
		frappe.log_error(title="Recados: listar grupos do WhatsApp")
		return {"success": False, "grupos": [], "erro": str(erro)}
	return {"success": True, "grupos": [{"rotulo": g["subject"], "grupo_jid": g["id"]} for g in grupos]}


# ---------------------------------------------------------------------------
# Apoio
# ---------------------------------------------------------------------------


def _publicos(linhas) -> list[dict]:
	"""Valida e normaliza as linhas de público vindas do portal."""
	if isinstance(linhas, str):
		linhas = _carregar_lista(linhas)
	resultado = []
	secoes = None
	papeis = None
	for linha in linhas or []:
		if not isinstance(linha, dict):
			continue
		tipo = _texto(linha.get("tipo"))
		if not tipo:
			continue
		if tipo not in TIPOS_DE_PUBLICO:
			frappe.throw(_("Público inválido: {0}.").format(tipo))
		if tipo == PUBLICO_PAPEL:
			papel = _texto(linha.get("papel"))
			if papeis is None:
				papeis = set(papeis_de_publico())
			if papel not in papeis:
				frappe.throw(_("Escolha um papel válido para o público Papel."))
			resultado.append({"tipo": tipo, "papel": papel, "ramo": None, "secao": None})
			continue
		ramo = _texto(linha.get("ramo"))
		if ramo and ramo not in RAMOS:
			frappe.throw(_("Ramo inválido: {0}.").format(ramo))
		secao = _texto(linha.get("secao"))
		if secao:
			if secoes is None:
				secoes = secoes_existentes()
			grafia = secao_entre(secao, secoes)
			if not grafia:
				frappe.throw(_("Seção não encontrada: {0}.").format(secao))
			secao = grafia
		resultado.append({"tipo": tipo, "ramo": ramo or None, "secao": secao or None, "papel": None})

	if len(resultado) > LIMITE_DE_LINHAS_DE_PUBLICO:
		frappe.throw(_("Use no máximo {0} públicos por recado.").format(LIMITE_DE_LINHAS_DE_PUBLICO))
	# A mesma linha duas vezes não muda nada: fica uma.
	unicas = {}
	for linha in resultado:
		chave = (
			linha["tipo"],
			linha["papel"],
			normalizar_texto(linha["ramo"]),
			normalizar_texto(linha["secao"]),
		)
		unicas.setdefault(chave, linha)
	return list(unicas.values())


def _grupos_escolhidos(jids) -> list[dict]:
	"""Só os grupos liberados nas configurações: o portal não escolhe um JID qualquer."""
	if isinstance(jids, str):
		jids = _carregar_lista(jids)
	permitidos = {grupo["grupo_jid"]: grupo for grupo in configuracoes()["grupos"]}
	escolhidos = []
	for jid in dict.fromkeys(_texto(j) for j in jids or []):
		if not jid:
			continue
		if jid not in permitidos:
			frappe.throw(_("Grupo de WhatsApp não liberado para recados."))
		escolhidos.append(dict(permitidos[jid]))
	return escolhidos


def _garantir_arquivo_do_usuario(file_url: str) -> None:
	"""O link precisa ser de um arquivo que a própria pessoa acabou de enviar.

	Sem isso, qualquer `file_url` conhecido (inclusive o anexo privado de outro documento)
	viraria imagem ou anexo público do mural.
	"""
	arquivo = frappe.db.get_value(
		"File",
		{"file_url": file_url},
		["owner", "attached_to_name", "is_private"],
		as_dict=True,
		order_by="creation desc",
	)
	if not arquivo:
		frappe.throw(_("Arquivo não encontrado. Envie o arquivo de novo."))
	if arquivo.owner != frappe.session.user or arquivo.attached_to_name:
		frappe.throw(_("Use um arquivo enviado agora por você."), frappe.PermissionError)
	if arquivo.is_private:
		frappe.throw(_("O arquivo do recado precisa ser público."))


def _data_e_hora(valor, *, fim_do_dia: bool) -> datetime | None:
	"""Data do datepicker, com ou sem hora: `aaaa-mm-dd`, `aaaa-mm-ddTHH:MM` ou `dd/mm/aaaa`.

	Sem hora, o começo vale da meia-noite e o fim vale até 23:59 do dia escolhido.
	"""
	texto = _texto(valor)
	if not texto:
		return None
	parte_data, _sep, parte_hora = texto.replace(" ", "T", 1).partition("T")
	try:
		if "/" in parte_data:
			dia, mes, ano = (int(parte) for parte in parte_data.split("/"))
			data = date(ano, mes, dia)
		else:
			data = getdate(parte_data)
		if parte_hora:
			horas, minutos = (int(parte) for parte in parte_hora.split(":")[:2])
			hora = time(horas, minutos)
		else:
			hora = time(23, 59, 59) if fim_do_dia else time(0, 0)
	except (TypeError, ValueError):
		frappe.throw(_("Data inválida: {0}.").format(texto))
	return datetime.combine(data, hora)


def _iso(valor) -> str | None:
	return str(valor) if valor else None


def _carregar(payload) -> dict:
	if isinstance(payload, dict):
		return payload
	try:
		dados = json.loads(payload or "{}")
	except (TypeError, ValueError):
		frappe.throw(_("Dados inválidos."))
	if not isinstance(dados, dict):
		frappe.throw(_("Dados inválidos."))
	return dados


def _carregar_lista(valor) -> list:
	if isinstance(valor, list):
		return valor
	try:
		dados = json.loads(valor or "[]")
	except (TypeError, ValueError):
		frappe.throw(_("Dados inválidos."))
	if not isinstance(dados, list):
		frappe.throw(_("Dados inválidos."))
	return dados


def _texto(valor) -> str:
	return str(valor or "").strip()


def _booleano(valor) -> bool:
	if isinstance(valor, str):
		return valor.strip().lower() in ("1", "true", "sim", "on")
	return bool(valor)
