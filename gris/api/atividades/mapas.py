"""Endereço e mapa das atividades: proxies do autocomplete, links externos e rota da sede.

O navegador nunca fala com o Google com a chave de servidor: a busca de endereço passa pelos
proxies daqui (GET, com rate limit). O mapa embutido usa a chave do navegador, que fica num
campo separado e restrito por referrer.
"""

from __future__ import annotations

from urllib.parse import quote, urlencode

import frappe
from frappe.rate_limiter import rate_limit
from frappe.utils import cstr, flt, now_datetime, today

from gris.api.atividades.permissoes import exigir_mapas
from gris.utils import google_maps

DOCTYPE_UEL = "Definicao da UEL"


# ------------------------------------------------------------------ funções puras


def tem_coordenadas(lat, lng) -> bool:
	if lat in (None, "") or lng in (None, ""):
		return False
	lat, lng = flt(lat), flt(lng)
	return -90 <= lat <= 90 and -180 <= lng <= 180 and (lat, lng) != (0.0, 0.0)


def links_externos(lat=None, lng=None, place_id: str | None = None, endereco: str | None = None) -> dict:
	"""Links para abrir no Google Maps e no Waze. Sem coordenadas, usa o texto do endereço."""
	if tem_coordenadas(lat, lng):
		ponto = f"{flt(lat):.7f},{flt(lng):.7f}"
		busca = {"api": 1, "query": ponto}
		if place_id and google_maps.place_id_valido(place_id):
			busca["query_place_id"] = place_id.strip()
		return {
			"google_maps": f"https://www.google.com/maps/search/?{urlencode(busca)}",
			"waze": f"https://waze.com/ul?ll={ponto}&navigate=yes",
		}
	texto = cstr(endereco).strip()
	if not texto:
		return {}
	return {
		"google_maps": f"https://www.google.com/maps/search/?{urlencode({'api': 1, 'query': texto})}",
		"waze": f"https://waze.com/ul?q={quote(texto)}&navigate=yes",
	}


def endereco_da_uel(uel: dict) -> str:
	"""'Rua X, 123 - Bairro, Cidade - UF, 00000-000' a partir da Definicao da UEL."""
	rua = ", ".join(p for p in (cstr(uel.get("rua")).strip(), cstr(uel.get("numero")).strip()) if p)
	cidade = " - ".join(p for p in (cstr(uel.get("cidade")).strip(), cstr(uel.get("uf")).strip()) if p)
	partes = [rua, cstr(uel.get("bairro")).strip(), cidade, cstr(uel.get("cep")).strip()]
	return ", ".join(p for p in partes if p)


# ------------------------------------------------------------------ sede


def origem_da_sede() -> tuple | None:
	valores = frappe.db.get_singles_dict(DOCTYPE_UEL)
	lat, lng = valores.get("latitude"), valores.get("longitude")
	return (flt(lat), flt(lng)) if tem_coordenadas(lat, lng) else None


def geocodificar_sede(forcar: bool = False) -> dict:
	"""Grava cidade, UF e coordenadas da sede a partir do endereço da Definicao da UEL."""
	uel = frappe.db.get_singles_dict(DOCTYPE_UEL)
	if not forcar and tem_coordenadas(uel.get("latitude"), uel.get("longitude")):
		return {"ok": True, "pulado": True}
	endereco = endereco_da_uel(uel)
	if not endereco:
		return {"ok": False, "codigo": "sem_endereco", "erro": "A Definição da UEL não tem endereço."}
	r = google_maps.geocodificar(endereco)
	if not r["ok"]:
		return r
	lugar = r["lugar"]
	valores = {"latitude": lugar["latitude"], "longitude": lugar["longitude"]}
	if not cstr(uel.get("cidade")).strip() and lugar["cidade"]:
		valores["cidade"] = lugar["cidade"]
	if not cstr(uel.get("uf")).strip() and lugar["uf"]:
		valores["uf"] = lugar["uf"]
	frappe.db.set_single_value(DOCTYPE_UEL, valores)
	# Sem sede o job da rota não calcula nada: quem já tinha endereço fica sem distância.
	enfileirar_rotas_das_atividades()
	return {"ok": True, "lugar": lugar}


# DocTypes com endereço e o cache da rota da sede (mesmos nomes de campo).
COM_ROTA_DA_SEDE = ("Calendario", "Local de Atividade")


def calcular_rota_da_sede(atividade: str, doctype: str = "Calendario") -> dict:
	"""Distância e tempo de carro da sede até a atividade (ou o local), gravados nela (job em fila).

	Grava com ``update_modified=False``: o cache da rota não é uma edição, e mudar o
	``modified`` faria quem está com o formulário aberto cair no conflito de versão.
	"""
	if doctype not in COM_ROTA_DA_SEDE:
		return {"ok": False, "codigo": "doctype"}
	dados = frappe.db.get_value(doctype, atividade, ["latitude", "longitude"], as_dict=True)
	if not dados or not tem_coordenadas(dados.latitude, dados.longitude):
		return {"ok": False, "codigo": "sem_endereco"}
	origem = origem_da_sede()
	if not origem:
		return {"ok": False, "codigo": "sem_sede"}
	r = google_maps.rota(origem, (dados.latitude, dados.longitude))
	if not r["ok"]:
		return r
	frappe.db.set_value(
		doctype,
		atividade,
		{
			"distancia_sede_km": r["distancia_km"],
			"duracao_sede_min": r["duracao_min"],
			"rota_calculada_em": now_datetime(),
		},
		update_modified=False,
	)
	return r


def recalcular_rotas_das_atividades() -> int:
	"""Rota da sede para as atividades por vir que têm ponto no mapa (job, depois de localizar a sede)."""
	nomes = frappe.get_all(
		"Calendario",
		filters={"termino": [">=", f"{today()} 00:00:00"], "latitude": ["!=", 0]},
		pluck="name",
	)
	feitas = 0
	for nome in nomes:
		feitas += 1 if calcular_rota_da_sede(nome).get("ok") else 0
	# Locais salvos sem distância (a sede acabou de ser localizada).
	for nome in frappe.get_all(
		"Local de Atividade",
		filters={"latitude": ["!=", 0], "rota_calculada_em": ["is", "not set"]},
		pluck="name",
	):
		feitas += 1 if calcular_rota_da_sede(nome, "Local de Atividade").get("ok") else 0
	return feitas


def enfileirar_rotas_das_atividades() -> None:
	frappe.enqueue(
		"gris.api.atividades.mapas.recalcular_rotas_das_atividades",
		queue="long",
		enqueue_after_commit=True,
		deduplicate=True,
		job_id="rotas-da-sede",
	)


def enfileirar_rota_da_sede(atividade: str, doctype: str = "Calendario") -> None:
	frappe.enqueue(
		"gris.api.atividades.mapas.calcular_rota_da_sede",
		queue="short",
		atividade=atividade,
		doctype=doctype,
		enqueue_after_commit=True,
		deduplicate=True,
		job_id=f"rota-da-sede:{doctype}:{atividade}",
	)


# ------------------------------------------------------------------ proxies


def _guardar_contagem():
	# GET não grava sozinho (o Frappe dá rollback): o contador diário e o último erro
	# do Single precisam ficar.
	frappe.local.flags.commit = True


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=60)
def sugerir_enderecos(texto: str, sessao: str | None = None) -> dict:
	"""Sugestões do Google para o campo Endereço. Texto curto não chega ao Google."""
	exigir_mapas()
	texto = cstr(texto).strip()
	if len(texto) < 3:
		return {"ok": True, "sugestoes": []}
	if not google_maps.disponivel():
		return {"ok": False, "codigo": "sem_chave", "erro": "O Google Maps não está configurado."}
	_guardar_contagem()
	return google_maps.autocompletar(texto, sessao, origem_da_sede())


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=60)
def detalhar_endereco(place_id: str, sessao: str | None = None) -> dict:
	"""Endereço formatado, cidade, UF e coordenadas do lugar escolhido nas sugestões."""
	exigir_mapas()
	if not google_maps.disponivel():
		return {"ok": False, "codigo": "sem_chave", "erro": "O Google Maps não está configurado."}
	_guardar_contagem()
	return google_maps.detalhar(cstr(place_id), sessao)
