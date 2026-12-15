"""Contexto das páginas /calendario/atividades e /calendario/atividades/<id>.

Tudo o que as páginas mostram sai daqui em consultas agregadas: a lista junta atividades,
seções, detalhes e contagens de participantes sem consultar por atividade. As regras de
quais abas aparecem e do cartão "Preparação" são funções puras, testadas à parte.
"""

from __future__ import annotations

from urllib.parse import urlencode

import frappe
from frappe import _
from frappe.utils import cint, cstr, getdate, today

from gris.api.atividades import permissoes
from gris.api.atividades.cobranca import situacao_para_preparacao as situacao_dos_pagamentos
from gris.api.atividades.cobranca import status_por_atividade
from gris.api.atividades.mapas import origem_da_sede, tem_coordenadas
from gris.api.atividades.oficios import ROTA as ROTA_DOS_OFICIOS
from gris.api.atividades.oficios import listar as listar_oficios
from gris.api.atividades.oficios import modelos_ativos, quantos_da_atividade
from gris.api.atividades.oficios import situacao_para_preparacao as situacao_dos_oficios
from gris.api.atividades.participantes import contagens_por_atividade, nao_autorizados
from gris.api.atividades.seguranca import situacao_da_atividade
from gris.api.calendario.atividades import (
	anexar_detalhes,
	catalogo_de_secoes,
	serializar,
)
from gris.api.calendario.consulta import CAMPOS_DA_ATIVIDADE, anexar_secoes, atividades_no_periodo
from gris.utils import google_maps
from gris.utils.contato import format_phone

ABAS = {
	"dados": "Dados gerais",
	"participantes": "Participantes",
	"seguranca": "Segurança",
	"oficios": "Ofícios",
	"pagamentos": "Pagamentos",
}
EMBED = "https://www.google.com/maps/embed/v1/"


# ------------------------------------------------------------------ funções puras


def abas_visiveis(
	tipo: str,
	tem_participantes,
	tem_cobranca,
	ve_participantes: bool,
	ve_pagamentos: bool,
	ve_oficios: bool = False,
) -> list[str]:
	"""Dados gerais sempre; Segurança em Atividade e Abertura geral; Participantes só com a
	lista ligada e Pagamentos só com a cobrança ligada, e cada uma só para quem pode ver.
	Ofícios em Atividade, para quem gere a atividade."""
	abas = ["dados"]
	atividade = tipo == "atv"
	if atividade and cint(tem_participantes) and ve_participantes:
		abas.append("participantes")
	if tipo in ("atv", "abr"):
		abas.append("seguranca")
	if atividade and ve_oficios:
		abas.append("oficios")
	if atividade and cint(tem_cobranca) and ve_pagamentos:
		abas.append("pagamentos")
	return abas


def _item_participantes(participantes: int, nao_autorizados: int) -> dict:
	if not participantes:
		return {"estado": "pendente", "texto": "Lista ainda não montada"}
	if nao_autorizados:
		rotulo = "não autorizado" if nao_autorizados == 1 else "não autorizados"
		return {
			"estado": "parcial",
			"texto": f"{participantes} na lista · {nao_autorizados} {rotulo} (registro)",
		}
	return {"estado": "ok", "texto": f"{participantes} na lista"}


def preparacao(
	atividade: dict,
	abas: list[str],
	participantes: int,
	nao_autorizados: int = 0,
	seguranca: dict | None = None,
	oficios: int | None = None,
	pagamentos: dict | None = None,
) -> list[dict]:
	"""O que falta para a atividade sair, só com os itens que se aplicam a ela.

	``seguranca``: estado do plano (`seguranca.situacao_para_preparacao`); sem ele, pendente.
	``oficios``: quantos ofícios a atividade já tem; None quando o item não se aplica.
	``pagamentos``: estado da cobrança (`cobranca.situacao_para_preparacao`); sem ele, pendente.
	"""
	endereco = atividade.get("endereco") or {}
	if endereco.get("lat") is not None:
		item_endereco = {"estado": "ok", "texto": "No mapa"}
	elif endereco.get("texto"):
		item_endereco = {"estado": "parcial", "texto": "Só o texto, sem mapa"}
	else:
		item_endereco = {"estado": "pendente", "texto": "Falta o endereço"}
	itens = [
		{
			"chave": "endereco",
			"rotulo": "Endereço",
			"icone": "map-pin",
			"acao": "editar-endereco",
			**item_endereco,
		}
	]
	if "participantes" in abas:
		itens.append(
			{
				"chave": "participantes",
				"rotulo": "Participantes",
				"icone": "users",
				"aba": "participantes",
				**_item_participantes(participantes, nao_autorizados),
			}
		)
	if "seguranca" in abas:
		itens.append(
			{
				"chave": "seguranca",
				"rotulo": "Segurança",
				"icone": "shield-check",
				"aba": "seguranca",
				**(seguranca or {"estado": "pendente", "texto": "Plano ainda não preenchido"}),
			}
		)
	if oficios is not None and atividade.get("tipo") == "atv":
		itens.append(
			{
				"chave": "oficios",
				"rotulo": "Ofícios",
				"icone": "file-text",
				**(
					{"aba": "oficios"}
					if "oficios" in abas
					else {
						"href": f"/administracao/oficios?{urlencode({'atividade': atividade.get('name') or ''})}"
					}
				),
				**situacao_dos_oficios(oficios),
			}
		)
	if "pagamentos" in abas:
		itens.append(
			{
				"chave": "pagamentos",
				"rotulo": "Pagamentos",
				"icone": "wallet",
				"aba": "pagamentos",
				**(pagamentos or {"estado": "pendente", "texto": "Cobrança ainda não configurada"}),
			}
		)
	return itens


def mapa_embutido(endereco: dict, chave: str, sede: tuple | None) -> dict | None:
	"""URLs do Maps Embed (modo lugar e, com a sede, modo rota). Sem chave ou endereço, None."""
	if not chave or not endereco:
		return None
	lat, lng, place_id = endereco.get("lat"), endereco.get("lng"), endereco.get("place_id")
	if place_id and google_maps.place_id_valido(place_id):
		destino = f"place_id:{place_id}"
	elif tem_coordenadas(lat, lng):
		destino = f"{lat},{lng}"
	elif cstr(endereco.get("texto")).strip():
		destino = cstr(endereco.get("texto")).strip()
	else:
		return None
	saida = {"lugar": f"{EMBED}place?{urlencode({'key': chave, 'q': destino, 'language': 'pt-BR'})}"}
	if sede and tem_coordenadas(lat, lng):
		saida["rota"] = f"{EMBED}directions?" + urlencode(
			{
				"key": chave,
				"origin": f"{sede[0]},{sede[1]}",
				"destination": destino,
				"mode": "driving",
				"language": "pt-BR",
			}
		)
	return saida


def texto_da_duracao(ini: str, fim: str) -> str:
	"""'2 dias · 1 noite fora' para quem passa a noite; vazio quando é num dia só."""
	if not ini or not fim:
		return ""
	dias = (getdate(fim) - getdate(ini)).days + 1
	if dias <= 1:
		return ""
	noites = dias - 1
	return f"{dias} dias · {noites} {'noite' if noites == 1 else 'noites'} fora"


def texto_da_rota(rota: dict | None) -> str:
	"""'38 km · 52 min' ou '4,2 km · 1h10'."""
	if not rota or not rota.get("km"):
		return ""
	km = float(rota["km"])
	km_texto = f"{km:.0f}" if km >= 10 else f"{km:.1f}".replace(".", ",")
	minutos = cint(rota.get("min"))
	if minutos < 60:
		tempo = f"{minutos} min"
	else:
		horas, resto = divmod(minutos, 60)
		tempo = f"{horas}h{resto:02d}" if resto else f"{horas}h"
	return f"{km_texto} km · {tempo}"


def pendencias_da_lista(atividade: dict, participantes: int) -> list[str]:
	"""Pendências curtas para a linha da lista (só para quem gere)."""
	pendencias = []
	if atividade["tipo"] == "atv" and not (atividade.get("endereco") or {}).get("texto"):
		pendencias.append("Sem endereço")
	if atividade["tipo"] == "atv" and atividade.get("tem_participantes") and not participantes:
		pendencias.append("Lista não montada")
	return pendencias


# ------------------------------------------------------------------ lista


def atividades_abertas(user: str | None = None) -> dict:
	"""Atividades abertas (término ≥ hoje) que a pessoa pode ver.

	Só atividade de verdade: "Sem atividade" e "Abertura geral" ficam no calendário, não
	aqui. Uma linha por atividade, mesmo com várias seções: o doc ``Calendario`` já é único.
	"""
	hoje = today()
	atividades = [
		a
		for a in atividades_no_periodo(hoje, "9999-12-31")
		if not cint(a.sem_atividade) and not cint(a.abertura_geral)
	]
	anexar_detalhes(atividades)

	papeis = permissoes.papeis_do_usuario(user)
	ve_tudo = bool(papeis & permissoes.PAPEIS_QUE_VEEM)
	gestor = bool(papeis & permissoes.PAPEIS_QUE_GEREM)
	financeiro = bool(papeis & permissoes.PAPEIS_FINANCEIRO)
	coordeno = set(permissoes.atividades_que_coordena(user))

	visiveis = [
		a for a in atividades if ve_tudo or a.name in coordeno or (financeiro and cint(a.get("tem_cobranca")))
	]
	contagens = contagens_por_atividade([a.name for a in visiveis])
	cobrancas = status_por_atividade([a.name for a in visiveis if cint(a.get("tem_cobranca"))])
	itens = []
	for a in visiveis:
		item = serializar(a)
		pode_gerir = gestor or a.name in coordeno
		conta = contagens.get(a.name, {"total": 0, "adultos": 0, "jovens": 0})
		ve_lista = pode_gerir or (financeiro and item["tem_cobranca"])
		item.update(
			{
				"coordeno": a.name in coordeno,
				"pode_gerir": pode_gerir,
				"cobranca_status": cobrancas.get(a.name, "Rascunho") if item["tem_cobranca"] else "",
				"participantes": conta if ve_lista and item["tem_participantes"] else None,
				"pendencias": pendencias_da_lista(item, conta["total"]) if pode_gerir else [],
			}
		)
		itens.append(item)
	usadas = sorted({s for a in visiveis for s in a.nomes_secoes})
	return {
		"hoje": hoje,
		"atividades": itens,
		"secoes": catalogo_de_secoes(usadas),
		"coordena_alguma": bool(coordeno),
		"pode_criar": gestor,
	}


def pode_abrir_a_lista(user: str | None = None) -> bool:
	papeis = permissoes.papeis_do_usuario(user)
	return bool(
		papeis & (permissoes.PAPEIS_QUE_VEEM | permissoes.PAPEIS_FINANCEIRO)
		or permissoes.atividades_que_coordena(user)
	)


# ------------------------------------------------------------------ página


def _coordenadores(nomes: list[str], com_telefone: bool) -> list[dict]:
	if not nomes:
		return []
	dados = {
		a.name: a
		for a in frappe.get_all(
			"Associado",
			filters={"name": ["in", nomes]},
			fields=["name", "nome_completo", "funcao", "secao", "telefone"],
		)
	}
	saida = []
	for nome in nomes:
		a = dados.get(nome)
		if not a:
			continue
		detalhe = " · ".join(p for p in (cstr(a.funcao).strip(), cstr(a.secao).strip()) if p)
		telefone = cstr(a.telefone).strip() if com_telefone else ""
		saida.append(
			{
				"associado": a.name,
				"nome": a.nome_completo or "",
				"detalhe": detalhe,
				"telefone": telefone,
				"whatsapp": numero_do_whatsapp(telefone),
			}
		)
	return saida


def numero_do_whatsapp(telefone: str) -> str:
	"""Só os dígitos com o DDI, para o link wa.me. Sem normalizar (número estranho), vazio.

	`format_phone` devolve a entrada crua quando não consegue normalizar; o `+` é o sinal de
	que deu certo.
	"""
	normalizado = cstr(format_phone(telefone) or "") if telefone else ""
	if not normalizado.startswith("+"):
		return ""
	return "".join(c for c in normalizado if c.isdigit())


def adultos_para_coordenar() -> list[dict]:
	"""Associados adultos ativos, para o campo Coordenação do formulário."""
	return [
		{"value": a.name, "label": a.nome_completo, "secao": a.secao or ""}
		for a in frappe.get_all(
			"Associado",
			filters={"status_no_grupo": "Ativo", "categoria": ["!=", "Beneficiário"]},
			fields=["name", "nome_completo", "secao"],
			order_by="nome_completo asc",
		)
		if a.nome_completo
	]


def carregar(nome: str) -> dict:
	"""Atividade no formato de `serializar`, com seções, detalhes e coordenadores."""
	linhas = frappe.get_all("Calendario", filters={"name": nome}, fields=list(CAMPOS_DA_ATIVIDADE))
	if not linhas:
		frappe.throw(_("Atividade não encontrada."), frappe.DoesNotExistError)
	anexar_detalhes(anexar_secoes(linhas))
	return serializar(linhas[0])


def local_vinculado(nome: str | None) -> dict | None:
	"""Resumo do Local de Atividade ligado à atividade: nome, link e a última visita técnica."""
	if not nome:
		return None
	from gris.api.atividades.locais import data_br, situacao_da_visita, url_do_local

	local = frappe.db.get_value("Local de Atividade", nome, ["name", "nome", "ultima_visita"], as_dict=True)
	if not local:
		return None
	return {
		"name": local.name,
		"nome": local.nome,
		"ultima_visita": str(local.ultima_visita) if local.ultima_visita else "",
		"ultima_visita_br": data_br(local.ultima_visita),
		"visita": situacao_da_visita(local.ultima_visita),
		"url": url_do_local(local.name),
	}


def _aba_oficios(nome: str) -> dict:
	"""Ofícios desta atividade e os links de "Novo ofício" (um por modelo ativo)."""
	novo = f"{ROTA_DOS_OFICIOS}/novo"
	daqui = urlencode({"atividade": nome})
	# ``?atividade=`` faz a trilha do ofício voltar para esta aba.
	lista = [{**o, "url": f"{o['url']}?{daqui}"} for o in listar_oficios(nome)["oficios"]]
	return {
		"lista": lista,
		"novo": f"{novo}?{urlencode({'atividade': nome})}",
		"modelos": [
			{"titulo": m.titulo, "url": f"{novo}?{urlencode({'modelo': m.name, 'atividade': nome})}"}
			for m in modelos_ativos()
		],
		"lista_geral": ROTA_DOS_OFICIOS,
	}


def contexto_da_atividade(nome: str, aba: str | None = None, user: str | None = None) -> dict:
	permissoes.exigir_ver(nome)
	atividade = carregar(nome)
	pode_gerir = permissoes.pode_gerir_atividade(nome, user)
	ve_participantes = permissoes.pode_ver_participantes(nome, user)
	ve_pagamentos = permissoes.pode_ver_pagamentos(nome, user)
	abas = abas_visiveis(
		atividade["tipo"],
		atividade["tem_participantes"],
		atividade["tem_cobranca"],
		ve_participantes,
		ve_pagamentos,
		ve_oficios=pode_gerir,
	)
	contagem = contagens_por_atividade([nome]).get(nome, {"total": 0, "adultos": 0, "jovens": 0})
	chave = google_maps.chave_do_navegador()
	atividade["coordenadores"] = _coordenadores(
		[c["associado"] for c in atividade["coordenadores"]], com_telefone=ve_participantes
	)
	encerrada = getdate(atividade["fim"]) < getdate(today())
	sede = origem_da_sede()
	sem_autorizacao = (
		nao_autorizados(nome, atividade["fim"])
		if pode_gerir and "participantes" in abas and contagem["total"]
		else 0
	)
	ve_locais = permissoes.pode_ver_locais(user)
	edita_locais = pode_gerir and permissoes.pode_editar_locais(user)
	return {
		"atividade": atividade,
		"local_salvo": local_vinculado(atividade["local_atividade"]) if ve_locais else None,
		"ve_locais": ve_locais,
		"locais_no_endereco": pode_gerir and ve_locais,
		"pode_salvar_como_local": edita_locais and not atividade["local_atividade"],
		"hoje": today(),
		"abas": [{"chave": a, "rotulo": ABAS[a]} for a in abas],
		"aba": aba if aba in abas else "dados",
		"pode_gerir": pode_gerir,
		# Fechamento, repasses e finalização na aba Pagamentos (gris.api.atividades.financeiro).
		"eh_financeiro": "pagamentos" in abas and permissoes.eh_do_financeiro(user),
		"eh_gestor_financeiro": "pagamentos" in abas and permissoes.eh_gestor_financeiro(user),
		"cobranca_status": status_por_atividade([nome]).get(nome, "Rascunho")
		if atividade["tem_cobranca"]
		else "",
		"pode_editar_tudo": permissoes.eh_gestor_do_calendario(user),
		"ve_participantes": "participantes" in abas,
		"participantes": contagem if "participantes" in abas else None,
		"preparacao": preparacao(
			atividade,
			abas,
			contagem["total"],
			sem_autorizacao,
			situacao_da_atividade(nome) if pode_gerir and "seguranca" in abas else None,
			quantos_da_atividade(nome) if pode_gerir and atividade["tipo"] == "atv" else None,
			situacao_dos_pagamentos(nome) if pode_gerir and "pagamentos" in abas else None,
		)
		if pode_gerir
		else [],
		"mapa": mapa_embutido(atividade["endereco"], chave, sede),
		"sede_localizada": sede is not None,
		"mapa_sem_chave": not chave,
		"busca_de_endereco": google_maps.disponivel() if pode_gerir else False,
		"secoes": catalogo_de_secoes([s["secao"] for s in atividade["secoes"]]),
		"encerrada": encerrada,
		"rota_texto": texto_da_rota(atividade["rota"]),
		"oficios": _aba_oficios(nome) if "oficios" in abas else None,
		"km_texto": texto_da_rota(atividade["rota"]).split(" · ")[0],
		"duracao": texto_da_duracao(atividade["ini"], atividade["fim"]),
	}
