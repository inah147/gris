"""Plano de segurança da atividade: aba Segurança e PDF.

- **Criação.** O plano nasce na primeira abertura da aba por quem gere (`abrir_plano`, POST),
  com os riscos e o checklist de `seguranca_padrao`. A semeadura é idempotente: vai pela
  ``chave`` de cada item e só acrescenta o que falta. Atividade "Para adultos" semeia os
  riscos de jovens como "não se aplica" e deixa "Pais informados" de fora.
- **Serviços próximos.** `buscar_servicos` consulta o Google (5 tipos, raio de
  `raio_de_busca_km`) e calcula a rota de carro de todos numa chamada só. Guarda até 3 por
  tipo, pelo tempo, e só troca as linhas que ninguém conferiu nem editou.
- **Gravação por bloco.** Cada endpoint mexe só no seu pedaço (campos, uma linha de uma
  tabela, uma resposta do checklist) sobre o documento relido do banco: dois blocos salvos
  quase juntos não se sobrescrevem.
- **Telefones.** Quem só consulta (sem ver participantes) não recebe telefone pessoal:
  escotistas, apoio, condutor e contato do transporte. Os dos serviços públicos vão sempre.

Quem gere: `permissoes.exigir_gerir` (papel do calendário ou coordenação). O coordenador não
tem papel no DocType: as gravações usam ``ignore_permissions=True`` **depois** da checagem.
"""

from __future__ import annotations

import base64
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote, urlencode, urlparse

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, cstr, flt, format_datetime, get_datetime, now_datetime

from gris.api.atividades import permissoes
from gris.api.atividades import seguranca_padrao as padrao
from gris.api.atividades.mapas import links_externos, tem_coordenadas
from gris.gris.doctype.configuracoes_de_atividades.configuracoes_de_atividades import raio_de_busca_km
from gris.gris.doctype.plano_de_seguranca.plano_de_seguranca import cnpj_valido, formatar_cnpj
from gris.utils import cnes, google_maps
from gris.utils.contato import format_phone, partes_telefone

DOCTYPE = "Plano de Seguranca"
PUBLICO_ADULTOS = "Adultos"
TABELAS_DE_CONTATO = ("apoio", "escotistas")
CAMPOS_LIVRES = (
	"veiculo_apoio",
	"condutor_apoio",
	"telefone_condutor",
	"transporte_contratado",
	"transporte_descricao",
	"empresa_nome",
	"empresa_cnpj",
	"contato_nome",
	"contato_telefone",
	"hospital_referencia",
)
LIMITES = {"transporte_descricao": 1000}
TAMANHO_PADRAO = 140
_TEMPLATE_PDF = "templates/pages/plano_seguranca_pdf.html"


# ------------------------------------------------------------------ funções puras


def _texto(valor, limite: int = TAMANHO_PADRAO) -> str:
	return cstr(valor).strip()[:limite]


def semear(doc, publico: str | None = None) -> dict:
	"""Acrescenta ao plano os riscos e os itens do checklist que faltam. Não grava.

	Devolve quantos entraram. Nada que já existe muda: resposta, texto e "aplica" ficam.
	"""
	adultos = publico == PUBLICO_ADULTOS
	riscos = {cstr(r.chave) for r in doc.get("riscos") or [] if r.chave}
	itens = {cstr(i.chave) for i in doc.get("checklist") or [] if i.chave}
	novos_riscos = novos_itens = 0
	for chave, risco, tipo, so_jovens in padrao.RISCOS:
		if chave in riscos:
			continue
		doc.append(
			"riscos",
			{
				"chave": chave,
				"risco": risco,
				"tipo": tipo,
				"aplica": 0 if (adultos and so_jovens) else 1,
			},
		)
		novos_riscos += 1
	for chave, item, so_jovens in padrao.CHECKLIST:
		if chave in itens or (adultos and so_jovens):
			continue
		doc.append("checklist", {"chave": chave, "item": item})
		novos_itens += 1
	return {"riscos": novos_riscos, "checklist": novos_itens}


def _chave_de_ordem(servico: dict) -> tuple:
	tipo = servico.get("tipo")
	ordem = padrao.TIPOS_DE_SERVICO_COM_OUTRO
	posicao = ordem.index(tipo) if tipo in ordem else len(ordem)
	duracao = servico.get("duracao_min")
	distancia = servico.get("distancia_km")
	return (
		posicao,
		cint(duracao) if duracao not in (None, "") else 10**6,
		flt(distancia) if distancia not in (None, "") else 10**6,
		cstr(servico.get("nome")),
	)


def ordenar_servicos(servicos: list[dict]) -> list[dict]:
	"""Na ordem do plano (Hospital, UPA, UBS, Bombeiros, Delegacia, Outro), o mais rápido antes."""
	return sorted(servicos, key=_chave_de_ordem)


def mesclar_servicos(atuais: list[dict], encontrados: list[dict], por_tipo: int | None = None) -> list[dict]:
	"""Linhas que ficam depois de buscar de novo.

	Ficam as conferidas e as manuais (incluídas ou editadas à mão). Das encontradas, entram as
	que não repetem um lugar que ficou, até ``por_tipo`` linhas no tipo (contando as que
	ficaram), pela ordem de tempo.
	"""
	por_tipo = por_tipo or padrao.SERVICOS_POR_TIPO
	ficam = [s for s in atuais if cint(s.get("conferido")) or cint(s.get("manual"))]
	lugares = {s.get("place_id") for s in ficam if s.get("place_id")}
	contagem: dict[str, int] = {}
	for s in ficam:
		contagem[s.get("tipo")] = contagem.get(s.get("tipo"), 0) + 1
	saida = list(ficam)
	for s in ordenar_servicos(encontrados):
		tipo = s.get("tipo")
		if s.get("place_id") and s["place_id"] in lugares:
			continue
		if contagem.get(tipo, 0) >= por_tipo:
			continue
		saida.append(s)
		contagem[tipo] = contagem.get(tipo, 0) + 1
		if s.get("place_id"):
			lugares.add(s["place_id"])
	return ordenar_servicos(saida)


def natureza_informada(tipo: str, natureza) -> str:
	"""Natureza escolhida à mão: só vale em serviço de saúde e só um dos três valores."""
	return natureza if tipo in cnes.TIPOS_DE_SAUDE and natureza in cnes.NATUREZAS else ""


def agrupar_servicos(servicos: list[dict]) -> list[dict]:
	"""Saúde, Bombeiros, Polícia e Outros, só os que têm serviço, cada um na ordem do plano."""
	grupos = []
	for titulo, tipos, nota in padrao.GRUPOS_DE_SERVICO:
		itens = [s for s in servicos if s.get("tipo") in tipos]
		if itens:
			grupos.append({"titulo": titulo, "nota": nota, "itens": itens})
	# Tipo fora da lista (dado antigo): vai para Outros, para não sumir da tela.
	conhecidos = {t for _, tipos, _ in padrao.GRUPOS_DE_SERVICO for t in tipos}
	soltos = [s for s in servicos if s.get("tipo") not in conhecidos]
	if soltos:
		outros = next((g for g in grupos if g["titulo"] == "Outros"), None)
		if outros:
			outros["itens"].extend(soltos)
		else:
			grupos.append({"titulo": "Outros", "nota": "", "itens": soltos})
	return grupos


def hospital_mais_proximo(servicos: list[dict]) -> dict | None:
	"""Hospital mais rápido; sem hospital, a UPA mais rápida."""
	for tipo in ("Hospital", "UPA"):
		candidatos = [s for s in servicos if s.get("tipo") == tipo]
		if candidatos:
			return ordenar_servicos(candidatos)[0]
	return None


def texto_da_rota(km, minutos) -> str:
	"""'9,2 km · 14 min'. Sem distância, vazio."""
	if km in (None, "") or flt(km) <= 0:
		return ""
	km = flt(km)
	km_texto = f"{km:.0f}" if km >= 10 else f"{km:.1f}".replace(".", ",")
	if minutos in (None, "") or cint(minutos) <= 0:
		return f"{km_texto} km"
	minutos = cint(minutos)
	if minutos < 60:
		return f"{km_texto} km · {minutos} min"
	horas, resto = divmod(minutos, 60)
	return f"{km_texto} km · {horas}h{resto:02d}" if resto else f"{km_texto} km · {horas}h"


def link_de_telefone(telefone) -> str:
	"""Número para o `tel:` (só dígitos, com o + do DDI quando normalizou)."""
	bruto = cstr(telefone).strip()
	if not bruto:
		return ""
	normalizado = cstr(format_phone(bruto) or "")
	if normalizado.startswith("+"):
		return "+" + "".join(c for c in normalizado if c.isdigit())
	return "".join(c for c in bruto if c.isdigit())


def telefone_legivel(telefone) -> str:
	"""'(41) 9 0000-0001' para número brasileiro gravado em E.164; o resto, como veio."""
	bruto = cstr(telefone).strip()
	if not bruto:
		return ""
	partes = partes_telefone(bruto)
	return partes["nacional_formatado"] if partes["ddd"] else bruto


def _transporte_completo(plano: dict) -> bool:
	if cint(plano.get("transporte_contratado")):
		return all(
			cstr(plano.get(c)).strip()
			for c in ("empresa_nome", "empresa_cnpj", "contato_nome", "contato_telefone")
		)
	return bool(cstr(plano.get("transporte_descricao")).strip())


def _plural(n: int, um: str, varios: str) -> str:
	return f"{n} {um if n == 1 else varios}"


def pendencias(plano: dict, escotistas: int) -> list[dict]:
	"""O que falta para o plano ficar pronto, na ordem da aba. Função pura (dicts)."""
	saida = []
	servicos = plano.get("servicos") or []
	if not servicos:
		saida.append({"bloco": "servicos", "texto": "buscar os serviços de emergência"})
	else:
		sem_conferir = sum(1 for s in servicos if not cint(s.get("conferido")))
		if sem_conferir:
			saida.append(
				{
					"bloco": "servicos",
					"texto": _plural(sem_conferir, "serviço sem conferir", "serviços sem conferir"),
				}
			)
	if servicos and not hospital_mais_proximo(servicos) and not plano.get("hospital_referencia"):
		saida.append({"bloco": "hospital", "texto": "o hospital de referência"})
	valem = [r for r in plano.get("riscos") or [] if cint(r.get("aplica"))]
	sem_avaliar = sum(1 for r in valem if not (r.get("probabilidade") and r.get("impacto")))
	sem_acao = sum(1 for r in valem if not cstr(r.get("acao")).strip())
	if sem_avaliar:
		saida.append(
			{
				"bloco": "riscos",
				"texto": _plural(
					sem_avaliar, "risco sem probabilidade e impacto", "riscos sem probabilidade e impacto"
				),
			}
		)
	if sem_acao:
		saida.append(
			{
				"bloco": "riscos",
				"texto": _plural(sem_acao, "risco sem ação de prevenção", "riscos sem ação de prevenção"),
			}
		)
	sem_resposta = sum(1 for i in plano.get("checklist") or [] if not i.get("resposta"))
	if sem_resposta:
		saida.append(
			{
				"bloco": "checklist",
				"texto": _plural(sem_resposta, "pergunta do checklist", "perguntas do checklist"),
			}
		)
	if not escotistas:
		saida.append({"bloco": "escotistas", "texto": "quem acompanha a atividade"})
	if not _transporte_completo(plano):
		saida.append({"bloco": "transporte", "texto": "o transporte"})
	return saida


def frase_das_pendencias(itens: list[dict]) -> str:
	"""'2 perguntas do checklist e 1 serviço sem conferir'."""
	textos = [i["texto"] for i in itens]
	if len(textos) <= 1:
		return "".join(textos)
	return ", ".join(textos[:-1]) + " e " + textos[-1]


def situacao_para_preparacao(plano: dict | None, escotistas: int) -> dict:
	"""Estado do item "Segurança" no cartão Preparação."""
	if not plano:
		return {"estado": "pendente", "texto": "Plano ainda não preenchido"}
	faltam = pendencias(plano, escotistas)
	if not faltam:
		return {"estado": "ok", "texto": "Plano completo"}
	if len(faltam) <= 2:
		texto = frase_das_pendencias(faltam)
	else:
		texto = f"{faltam[0]['texto']} e mais {len(faltam) - 1} itens"
	return {"estado": "parcial", "texto": texto[:1].upper() + texto[1:]}


def url_da_rota(origem: tuple | None, servico: dict) -> str:
	"""Rota de carro no Google Maps da atividade até o serviço."""
	if tem_coordenadas(servico.get("latitude"), servico.get("longitude")):
		destino = f"{servico['latitude']},{servico['longitude']}"
	elif cstr(servico.get("endereco")).strip():
		destino = cstr(servico.get("endereco")).strip()
	else:
		return ""
	params = {"api": "1", "destination": destino, "travelmode": "driving"}
	if origem:
		params["origin"] = f"{origem[0]},{origem[1]}"
	if servico.get("place_id") and google_maps.place_id_valido(servico.get("place_id")):
		params["destination_place_id"] = servico["place_id"]
	return "https://www.google.com/maps/dir/?" + urlencode(params)


def mapa_da_rota(origem: tuple | None, servico: dict) -> str:
	"""Maps Embed (chave do navegador, gratuito) com a rota de carro da atividade ao serviço."""
	chave = google_maps.chave_do_navegador()
	if not chave or not origem or not tem_coordenadas(servico.get("latitude"), servico.get("longitude")):
		return ""
	return "https://www.google.com/maps/embed/v1/directions?" + urlencode(
		{
			"key": chave,
			"origin": f"{origem[0]},{origem[1]}",
			"destination": f"{servico['latitude']},{servico['longitude']}",
			"mode": "driving",
			"language": "pt-BR",
		}
	)


# ------------------------------------------------------------------ leitura


def _atividade(nome: str) -> frappe._dict:
	dados = frappe.db.get_value(
		"Calendario",
		nome,
		[
			"name",
			"atividade",
			"inicio",
			"termino",
			"local",
			"endereco",
			"cidade",
			"uf",
			"place_id",
			"latitude",
			"longitude",
			"publico",
			"abertura_geral",
			"sem_atividade",
			"tem_participantes",
			"local_atividade",
		],
		as_dict=True,
	)
	if not dados:
		frappe.throw(_("Atividade não encontrada."), frappe.DoesNotExistError)
	return dados


def usa_lista(atividade) -> bool:
	"""Escotistas saem da lista de participantes só em atividade comum com a lista ligada."""
	return (
		not cint(atividade.get("abertura_geral"))
		and not cint(atividade.get("sem_atividade"))
		and bool(cint(atividade.get("tem_participantes")))
	)


def _origem(atividade) -> tuple | None:
	if tem_coordenadas(atividade.get("latitude"), atividade.get("longitude")):
		return (flt(atividade.latitude), flt(atividade.longitude))
	return None


def _detalhe_do_associado(a) -> str:
	return " · ".join(p for p in (cstr(a.get("funcao")).strip(), cstr(a.get("secao")).strip()) if p)


def adultos_da_lista(nome: str) -> list[dict]:
	"""Adultos da lista (não removidos), com o telefone atual do cadastro. Duas consultas."""
	linhas = frappe.get_all(
		"Participante da Atividade",
		filters={"atividade": nome, "removido": 0, "adulto": 1},
		fields=["name", "tipo_pessoa", "pessoa", "nome", "secao", "telefone", "categoria", "acompanha"],
		order_by="nome asc",
	)
	associados = sorted({p.pessoa for p in linhas if p.tipo_pessoa == "Associado" and p.pessoa})
	cadastro = (
		{
			a.name: a
			for a in frappe.get_all(
				"Associado",
				filters={"name": ["in", associados]},
				fields=["name", "funcao", "secao", "telefone"],
			)
		}
		if associados
		else {}
	)
	saida = []
	for p in linhas:
		a = cadastro.get(p.pessoa) if p.tipo_pessoa == "Associado" else None
		detalhe = _detalhe_do_associado(a) if a else (p.categoria or "")
		telefone = cstr((a.telefone if a else "") or p.telefone).strip()
		saida.append(
			{
				"name": p.name,
				"nome": p.nome or "",
				"detalhe": detalhe,
				"telefone": telefone,
				"acompanha": cint(p.acompanha),
			}
		)
	return saida


def _contatos(linhas, com_telefone: bool) -> list[dict]:
	return [
		{
			"name": c.name,
			"nome": c.nome or "",
			"funcao": c.funcao or "",
			"telefone": telefone_legivel(c.telefone) if com_telefone else "",
			"tel": link_de_telefone(c.telefone) if com_telefone else "",
		}
		for c in linhas or []
	]


def escotistas_do_plano(atividade, doc, com_telefone: bool, pode_gerir: bool) -> dict:
	"""Quem acompanha: da lista de participantes, ou informado à mão quando não há lista."""
	adultos_atividade = atividade.get("publico") == PUBLICO_ADULTOS
	titulo = "Adultos na atividade" if adultos_atividade else "Escotistas que acompanham"
	if not usa_lista(atividade):
		itens = _contatos(doc.get("escotistas") if doc else [], com_telefone)
		return {"fonte": "manual", "titulo": titulo, "itens": itens, "adultos": [], "total": len(itens)}
	adultos = adultos_da_lista(atividade.name)
	itens = [
		{
			"nome": a["nome"],
			"funcao": a["detalhe"],
			"telefone": telefone_legivel(a["telefone"]) if com_telefone else "",
			"tel": link_de_telefone(a["telefone"]) if com_telefone else "",
		}
		for a in adultos
		if a["acompanha"]
	]
	return {
		"fonte": "lista",
		"titulo": titulo,
		"itens": itens,
		"total": len(itens),
		"tem_adultos": bool(adultos),
		"adultos": [
			{"name": a["name"], "nome": a["nome"], "detalhe": a["detalhe"], "acompanha": a["acompanha"]}
			for a in adultos
		]
		if pode_gerir
		else [],
	}


def contar_escotistas(atividade, doc) -> int:
	if not usa_lista(atividade):
		return len(doc.get("escotistas") or []) if doc else 0
	return frappe.db.count(
		"Participante da Atividade",
		{"atividade": atividade.name, "removido": 0, "adulto": 1, "acompanha": 1},
	)


def _quando(valor) -> str:
	return format_datetime(get_datetime(valor), "dd/MM/yyyy 'às' HH:mm") if valor else ""


def _servico(linha, origem) -> dict:
	s = {
		"name": linha.name,
		"tipo": linha.tipo or "Outro",
		"rotulo": padrao.ROTULO_DO_TIPO.get(linha.tipo, linha.tipo or "Outro"),
		"natureza": (linha.natureza or "") if linha.tipo in cnes.TIPOS_DE_SAUDE else "",
		"cnes": linha.cnes or "",
		"nome": linha.nome or "",
		"endereco": linha.endereco or "",
		"telefone": cstr(linha.telefone).strip(),
		"tel": link_de_telefone(linha.telefone),
		"distancia_km": linha.distancia_km,
		"duracao_min": linha.duracao_min,
		"latitude": linha.latitude,
		"longitude": linha.longitude,
		"place_id": linha.place_id or "",
		"conferido": cint(linha.conferido),
		"conferido_em": _quando(linha.conferido_em),
		"manual": cint(linha.manual),
	}
	s["rota_texto"] = texto_da_rota(s["distancia_km"], s["duracao_min"])
	s["rota_url"] = url_da_rota(origem, s)
	return s


def resumo_da_visita(local: str | None) -> dict | None:
	"""Última visita técnica concluída do local ligado (RF-47): data, pontos e fotos."""
	if not local:
		return None
	from gris.api.atividades.locais import url_do_local
	from gris.api.atividades.visitas import ultima_concluida

	nome_local = frappe.db.get_value("Local de Atividade", local, "nome")
	if not nome_local:
		return None
	visita = ultima_concluida(local)
	base = {"local": local, "local_nome": nome_local, "local_url": url_do_local(local)}
	if not visita:
		return {**base, "existe": False}
	return {
		**base,
		"existe": True,
		"data_br": visita["data_br"],
		"quem": visita["quem"],
		"url": visita["url"],
		"pontos": visita["pontos"],
		"faltam": len(visita["faltam"]),
		"fotos": visita["fotos"][:8],
		"total_fotos": len(visita["fotos"]),
		"comentarios": cstr(visita["respostas"].get("comentarios")).strip(),
	}


def _plano_existente(nome: str):
	return frappe.get_doc(DOCTYPE, nome) if frappe.db.exists(DOCTYPE, nome) else None


def serializar(nome: str, doc=None, user: str | None = None) -> dict:
	"""Tudo o que a aba mostra. Sem plano gravado, ``existe = False`` (e o que não depende dele)."""
	atividade = _atividade(nome)
	doc = doc if doc is not None else _plano_existente(nome)
	pode_gerir = permissoes.pode_gerir_atividade(nome, user)
	com_telefone = permissoes.pode_ver_participantes(nome, user)
	origem = _origem(atividade)
	ve_locais = permissoes.pode_ver_locais(user)
	base = {
		"atividade": nome,
		"publico": atividade.publico or "Jovens",
		"pode_gerir": pode_gerir,
		"ve_telefones": com_telefone,
		"tem_coordenadas": origem is not None,
		"maps_disponivel": google_maps.disponivel() if pode_gerir else False,
		"raio_km": raio_de_busca_km(),
		"numeros_publicos": list(padrao.NUMEROS_PUBLICOS),
		"observacao_adultos": padrao.OBSERVACAO_ADULTOS,
		"tipos_de_risco": list(padrao.TIPOS_DE_RISCO),
		"niveis": list(padrao.NIVEIS),
		"tipos_de_servico": list(padrao.TIPOS_DE_SERVICO_COM_OUTRO),
		"tipos_de_saude": list(cnes.TIPOS_DE_SAUDE),
		"naturezas": list(cnes.NATUREZAS),
		"visita": resumo_da_visita(atividade.local_atividade) if ve_locais else None,
		"pdf_url": "/api/method/gris.api.atividades.seguranca.exportar_plano?"
		+ urlencode({"atividade": nome}),
	}
	escotistas = escotistas_do_plano(atividade, doc, com_telefone, pode_gerir)
	base["escotistas"] = escotistas
	if not doc:
		return {**base, "existe": False}

	servicos = ordenar_servicos([_servico(linha, origem) for linha in doc.get("servicos") or []])
	escolhido = next((s for s in servicos if s["name"] == doc.hospital_referencia), None)
	hospital = escolhido or hospital_mais_proximo(servicos)
	if hospital:
		hospital = {**hospital, "automatico": escolhido is None, "embed": mapa_da_rota(origem, hospital)}
	riscos = [
		{
			"name": r.name,
			"risco": r.risco or "",
			"tipo": r.tipo or "",
			"probabilidade": r.probabilidade or "",
			"impacto": r.impacto or "",
			"acao": r.acao or "",
			"responsavel": r.responsavel or "",
			"aplica": cint(r.aplica),
			"padrao": bool(r.chave),
		}
		for r in doc.get("riscos") or []
	]
	checklist = [
		{"name": i.name, "item": i.item or "", "resposta": i.resposta or "", "observacao": i.observacao or ""}
		for i in doc.get("checklist") or []
	]
	plano_dict = doc.as_dict()
	faltam = pendencias(plano_dict, escotistas["total"])
	return {
		**base,
		"existe": True,
		"modified": cstr(doc.modified),
		"buscado_em": _quando(doc.buscado_em),
		"servicos": servicos,
		"servicos_por_grupo": agrupar_servicos(servicos),
		"hospital": hospital,
		"veiculo_apoio": doc.veiculo_apoio or "",
		"condutor_apoio": doc.condutor_apoio or "",
		"telefone_condutor": cstr(doc.telefone_condutor).strip() if com_telefone else "",
		"tel_condutor": link_de_telefone(doc.telefone_condutor) if com_telefone else "",
		"riscos": riscos,
		"checklist": checklist,
		"apoio": _contatos(doc.get("apoio"), com_telefone),
		"transporte": {
			"contratado": cint(doc.transporte_contratado),
			"descricao": doc.transporte_descricao or "",
			"empresa_nome": doc.empresa_nome or "",
			"empresa_cnpj": doc.empresa_cnpj or "",
			"contato_nome": doc.contato_nome or "",
			"contato_telefone": cstr(doc.contato_telefone).strip() if com_telefone else "",
		},
		"pendencias": faltam,
		"pendencias_texto": frase_das_pendencias(faltam),
	}


def situacao_da_atividade(nome: str) -> dict:
	"""Item "Segurança" da Preparação, a partir do plano gravado. Duas consultas."""
	atividade = _atividade(nome)
	doc = _plano_existente(nome)
	return situacao_para_preparacao(doc.as_dict() if doc else None, contar_escotistas(atividade, doc))


# ------------------------------------------------------------------ gravação


def _criar(nome: str):
	atividade = _atividade(nome)
	doc = frappe.new_doc(DOCTYPE)
	doc.atividade = nome
	semear(doc, atividade.publico)
	doc.insert(ignore_permissions=True)  # acesso conferido em `exigir_gerir`
	return doc


def _plano_para_gravar(atividade: str):
	"""O plano travado até o fim da requisição.

	Os campos gravam sozinhos ao sair de cada um: duas requisições quase juntas carregariam o
	mesmo documento e a segunda a salvar devolveria o valor velho do campo da primeira.
	"""
	permissoes.exigir_gerir(atividade)
	if frappe.db.exists(DOCTYPE, atividade):
		return frappe.get_doc(DOCTYPE, atividade, for_update=True)
	try:
		return _criar(atividade)
	except frappe.DuplicateEntryError:
		# Outra aba criou o plano no mesmo instante (o insert recusado não gravou nada).
		return frappe.get_doc(DOCTYPE, atividade, for_update=True)


def _gravar(doc):
	doc.save(ignore_permissions=True)  # acesso conferido em `exigir_gerir`


def _linha(doc, tabela: str, nome: str):
	for linha in doc.get(tabela) or []:
		if linha.name == nome:
			return linha
	frappe.throw(_("Esse item não está mais no plano. Recarregue a página."), frappe.DoesNotExistError)


def _acrescentar(doc, tabela: str, valores: dict):
	"""Linha nova já com nome: o hospital de referência pode apontar para ela no mesmo save.

	O nome vai depois do ``append``: linha anexada com ``name`` no dict não é tratada como
	nova (o Frappe faria UPDATE em vez de INSERT e ela não seria gravada).
	"""
	linha = doc.append(tabela, valores)
	linha.name = frappe.generate_hash(length=10)
	return linha


def _dados(valor) -> dict:
	if isinstance(valor, str):
		try:
			valor = json.loads(valor or "{}")
		except ValueError:
			frappe.throw(_("Dados inválidos."))
	if not isinstance(valor, dict):
		frappe.throw(_("Dados inválidos."))
	return valor


def _resposta(doc, user: str | None = None, **extra) -> dict:
	return {"ok": True, "plano": serializar(doc.atividade, doc, user), "salvo_em": _hora(), **extra}


def _hora() -> str:
	return now_datetime().strftime("%H:%M")


@frappe.whitelist(methods=["GET"])
def ler_plano(atividade: str) -> dict:
	"""O plano para a aba, com os telefones de acordo com quem pede."""
	permissoes.exigir_ver(atividade)
	return serializar(atividade)


@frappe.whitelist(methods=["POST"])
def abrir_plano(atividade: str) -> dict:
	"""Abre a aba para quem gere: cria o plano (semeado) se ainda não existir."""
	doc = _plano_para_gravar(atividade)
	return {"ok": True, "plano": serializar(atividade, doc)}


@frappe.whitelist(methods=["POST"])
def salvar_campos(atividade: str, campos: str | dict) -> dict:
	"""Campos soltos de um bloco (hospital, veículo, transporte). CNPJ inválido volta como dado
	e não é gravado; os outros campos do bloco são."""
	doc = _plano_para_gravar(atividade)
	dados = _dados(campos)
	erros = {}
	for campo in CAMPOS_LIVRES:
		if campo not in dados:
			continue
		valor = dados[campo]
		if campo == "transporte_contratado":
			doc.transporte_contratado = 1 if cint(valor) else 0
			continue
		texto = _texto(valor, LIMITES.get(campo, TAMANHO_PADRAO))
		if campo == "empresa_cnpj" and texto and not cnpj_valido(texto):
			erros[campo] = _("CNPJ inválido: confira os 14 números.")
			continue
		if campo == "empresa_cnpj":
			texto = formatar_cnpj(texto)
		if campo == "hospital_referencia" and texto and texto not in {s.name for s in doc.servicos}:
			erros[campo] = _("Esse hospital não está mais na lista. Recarregue a página.")
			continue
		doc.set(campo, texto)
	_gravar(doc)
	return _resposta(doc, erros=erros)


def _naturezas(pedido, quantos: int) -> tuple[list[dict], bool]:
	"""Resultado do CNES. Erro inesperado não derruba a busca: fica sem natureza e avisa."""
	try:
		return pedido.result()
	except Exception:
		frappe.log_error(title="Plano de segurança: consulta ao CNES")
		return [{"natureza": "", "cnes": ""} for _linha in range(quantos)], True


def _completar_naturezas(doc, encontrados: list[dict]) -> None:
	"""Linha conferida que ficou e ainda não tem natureza ganha a do mesmo lugar encontrado agora.

	Linha manual não muda: a natureza dela é a que a coordenação escolheu.
	"""
	por_lugar = {s["place_id"]: s for s in encontrados if s.get("place_id") and s.get("natureza")}
	for linha in doc.servicos:
		achado = por_lugar.get(linha.place_id) if linha.place_id else None
		if achado and not linha.natureza and not cint(linha.manual):
			linha.natureza, linha.cnes = achado["natureza"], achado["cnes"]


def _encontrados(lat: float, lng: float, raio: int) -> tuple[list[dict], list[str], str]:
	"""Lugares de cada tipo (até 5), os tipos que falharam e o motivo da última falha."""
	lugares, falhas, motivo = [], [], ""
	for tipo in padrao.TIPOS_DE_SERVICO:
		r = google_maps.proximos(lat, lng, tipo, raio, limite=5)
		if not r.get("ok"):
			falhas.append(tipo)
			motivo = r.get("erro") or motivo
			continue
		lugares.extend(r.get("lugares") or [])
	return lugares, falhas, motivo


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=60)
def buscar_servicos(atividade: str) -> dict:
	"""Busca hospital, UPA, UBS, bombeiros e delegacia perto da atividade (até 3 de cada)."""
	permissoes.exigir_gerir(atividade)
	dados = _atividade(atividade)
	origem = _origem(dados)
	if not origem:
		return {"ok": False, "erro": _("Ponha o endereço da atividade no mapa antes de buscar os serviços.")}
	if not google_maps.disponivel():
		return {"ok": False, "erro": _("O Google Maps não está configurado. Inclua os serviços à mão.")}
	frappe.local.flags.commit = True  # contador diário do Maps e último erro ficam mesmo em falha

	lugares, falhas, motivo = _encontrados(origem[0], origem[1], raio_de_busca_km())
	if len(falhas) == len(padrao.TIPOS_DE_SERVICO):
		return {
			"ok": False,
			"erro": motivo or _("Não foi possível buscar agora. Tente de novo em alguns minutos."),
		}
	# O CNES não usa o banco: roda numa thread enquanto as rotas (que contam chamadas) saem daqui.
	with ThreadPoolExecutor(max_workers=1) as executor:
		pedido_cnes = executor.submit(cnes.classificar, lugares)
		rotas = google_maps.rotas_para_varios(
			origem, [(lugar["latitude"], lugar["longitude"]) for lugar in lugares]
		)
		naturezas, cnes_falhou = _naturezas(pedido_cnes, len(lugares))
	# Sem a matriz de rotas, a busca segue com a distância em linha reta (e avisa).
	sem_rotas = bool(lugares) and not rotas.get("ok")
	rotas = rotas.get("rotas") if rotas.get("ok") else [None] * len(lugares)
	encontrados = []
	for lugar, rota, natureza in zip(lugares, rotas, naturezas, strict=False):
		encontrados.append(
			{
				"tipo": lugar["tipo"],
				"natureza": natureza["natureza"],
				"cnes": natureza["cnes"],
				"nome": _texto(lugar.get("nome")),
				"endereco": _texto(lugar.get("endereco"), 500),
				"telefone": _texto(lugar.get("telefone"), 40),
				"place_id": lugar.get("place_id") or "",
				"latitude": lugar.get("latitude"),
				"longitude": lugar.get("longitude"),
				# Sem rota de carro, fica a linha reta (melhor que nada para ordenar).
				"distancia_km": rota["distancia_km"] if rota else lugar.get("linha_reta_km"),
				"duracao_min": rota["duracao_min"] if rota else None,
			}
		)

	doc = _plano_para_gravar(atividade)
	atuais = [linha.as_dict() for linha in doc.servicos]
	hospital_antes = next((s for s in atuais if s.name == doc.hospital_referencia), None)
	novas = mesclar_servicos(atuais, encontrados)
	_completar_naturezas(doc, encontrados)
	ficam = {s["name"] for s in novas if s.get("name")}
	for linha in list(doc.servicos):
		if linha.name not in ficam:
			doc.remove(linha)
	for s in novas:
		if not s.get("name"):
			_acrescentar(doc, "servicos", {k: s.get(k) for k in _CAMPOS_DO_SERVICO if k in s})
	for idx, linha in enumerate(sorted(doc.servicos, key=lambda x: _chave_de_ordem(x.as_dict())), start=1):
		linha.idx = idx
	# O hospital escolhido continua escolhido se o lugar continuou na lista (mesmo place_id).
	if hospital_antes:
		mesmo = next(
			(
				linha
				for linha in doc.servicos
				if linha.name == hospital_antes.name
				or (hospital_antes.place_id and linha.place_id == hospital_antes.place_id)
			),
			None,
		)
		doc.hospital_referencia = mesmo.name if mesmo else ""
	doc.buscado_em = now_datetime()
	_gravar(doc)
	avisos = []
	if falhas:
		avisos.append(
			_("Não foi possível buscar {0} agora; o resto foi atualizado.").format(
				frase_das_pendencias([{"texto": t} for t in falhas])
			)
		)
	if cnes_falhou:
		avisos.append(
			_(
				"O cadastro do Ministério da Saúde não respondeu: parte dos serviços de saúde ficou "
				"sem a indicação de público ou privado."
			)
		)
	if sem_rotas:
		avisos.append(
			_("O Google não calculou as rotas de carro: as distâncias estão em linha reta e sem tempo.")
		)
	return _resposta(doc, aviso=" ".join(avisos), encontrados=len(encontrados))


_CAMPOS_DO_SERVICO = (
	"tipo",
	"nome",
	"natureza",
	"cnes",
	"endereco",
	"telefone",
	"distancia_km",
	"duracao_min",
	"place_id",
	"latitude",
	"longitude",
	"conferido",
	"conferido_em",
	"conferido_por",
	"manual",
)


@frappe.whitelist(methods=["POST"])
def salvar_servico(atividade: str, servico: str | dict) -> dict:
	"""Inclui (sem ``name``) ou edita um serviço. Os dois viram "manual": buscar de novo não troca."""
	doc = _plano_para_gravar(atividade)
	dados = _dados(servico)
	nome = _texto(dados.get("nome"))
	if not nome:
		return {"ok": False, "erros": {"nome": _("Diga o nome do serviço.")}}
	tipo = dados.get("tipo") if dados.get("tipo") in padrao.TIPOS_DE_SERVICO_COM_OUTRO else "Outro"
	valores = {
		"tipo": tipo,
		"nome": nome,
		"endereco": _texto(dados.get("endereco"), 500),
		"telefone": _texto(dados.get("telefone"), 40),
		"natureza": natureza_informada(tipo, dados.get("natureza")),
		"manual": 1,
	}
	if dados.get("name"):
		linha = _linha(doc, "servicos", dados["name"])
		if cstr(linha.natureza) != valores["natureza"]:
			# A coordenação corrigiu: o código do CNES não sustenta mais a natureza.
			valores["cnes"] = ""
		if cstr(linha.endereco) != valores["endereco"]:
			# Endereço mudou: a distância e o lugar do Google não valem mais.
			valores.update({"place_id": "", "latitude": None, "longitude": None})
			valores.update({"distancia_km": None, "duracao_min": None})
		linha.update(valores)
	else:
		_acrescentar(doc, "servicos", valores)
	_gravar(doc)
	return _resposta(doc)


@frappe.whitelist(methods=["POST"])
def conferir_servico(atividade: str, linha: str, conferido: int | str = 1) -> dict:
	"""Marca (ou desmarca) que alguém ligou e conferiu o serviço."""
	doc = _plano_para_gravar(atividade)
	item = _linha(doc, "servicos", linha)
	item.conferido = 1 if cint(conferido) else 0
	item.conferido_em = now_datetime() if item.conferido else None
	item.conferido_por = frappe.session.user if item.conferido else None
	_gravar(doc)
	return _resposta(doc)


@frappe.whitelist(methods=["POST"])
def remover_servico(atividade: str, linha: str) -> dict:
	doc = _plano_para_gravar(atividade)
	item = _linha(doc, "servicos", linha)
	doc.remove(item)
	_gravar(doc)
	return _resposta(doc)


@frappe.whitelist(methods=["POST"])
def salvar_risco(atividade: str, risco: str | dict) -> dict:
	"""Inclui (sem ``name``) ou edita um risco. O texto do risco padrão também pode mudar."""
	doc = _plano_para_gravar(atividade)
	dados = _dados(risco)
	texto = _texto(dados.get("risco"))
	if not texto:
		return {"ok": False, "erros": {"risco": _("Diga qual é o risco.")}}

	def opcao(valor, opcoes):
		return valor if valor in opcoes else ""

	valores = {
		"risco": texto,
		"tipo": opcao(dados.get("tipo"), padrao.TIPOS_DE_RISCO),
		"probabilidade": opcao(dados.get("probabilidade"), padrao.NIVEIS),
		"impacto": opcao(dados.get("impacto"), padrao.NIVEIS),
		"acao": _texto(dados.get("acao"), 1000),
		"responsavel": _texto(dados.get("responsavel")),
		"aplica": 1 if cint(dados.get("aplica", 1)) else 0,
	}
	if dados.get("name"):
		_linha(doc, "riscos", dados["name"]).update(valores)
	else:
		_acrescentar(doc, "riscos", valores)
	_gravar(doc)
	return _resposta(doc)


@frappe.whitelist(methods=["POST"])
def marcar_risco(atividade: str, linha: str, aplica: int | str) -> dict:
	"""Liga ou desliga "existe nesta atividade" sem abrir o formulário do risco."""
	doc = _plano_para_gravar(atividade)
	_linha(doc, "riscos", linha).aplica = 1 if cint(aplica) else 0
	_gravar(doc)
	return _resposta(doc)


@frappe.whitelist(methods=["POST"])
def remover_risco(atividade: str, linha: str) -> dict:
	"""Só risco incluído pela coordenação sai; o do manual fica como "não se aplica"."""
	doc = _plano_para_gravar(atividade)
	item = _linha(doc, "riscos", linha)
	if item.chave:
		frappe.throw(_("Risco do manual não sai do plano: marque que ele não existe nesta atividade."))
	doc.remove(item)
	_gravar(doc)
	return _resposta(doc)


@frappe.whitelist(methods=["POST"])
def responder_item(
	atividade: str, linha: str, resposta: str | None = None, observacao: str | None = None
) -> dict:
	"""Resposta (Sim, Não ou vazio) e/ou observação de um item do checklist."""
	doc = _plano_para_gravar(atividade)
	item = _linha(doc, "checklist", linha)
	if resposta is not None:
		item.resposta = resposta if resposta in ("Sim", "Não") else ""
	if observacao is not None:
		item.observacao = _texto(observacao, 500)
	_gravar(doc)
	return _resposta(doc)


@frappe.whitelist(methods=["POST"])
def salvar_contato(atividade: str, tabela: str, contato: str | dict) -> dict:
	"""Contato de apoio, ou escotista informado à mão (atividade sem lista de participantes)."""
	if tabela not in TABELAS_DE_CONTATO:
		frappe.throw(_("Lista de contatos desconhecida."))
	doc = _plano_para_gravar(atividade)
	if tabela == "escotistas" and usa_lista(_atividade(atividade)):
		frappe.throw(_("Nesta atividade os escotistas saem da lista de participantes."))
	dados = _dados(contato)
	nome = _texto(dados.get("nome"))
	telefone = _texto(dados.get("telefone"), 40)
	erros = {}
	if not nome:
		erros["nome"] = _("Diga o nome.")
	if not telefone:
		erros["telefone"] = _("Diga o telefone: o plano serve para ligar.")
	if erros:
		return {"ok": False, "erros": erros}
	valores = {"nome": nome, "telefone": telefone, "funcao": _texto(dados.get("funcao"))}
	if dados.get("name"):
		_linha(doc, tabela, dados["name"]).update(valores)
	else:
		_acrescentar(doc, tabela, valores)
	_gravar(doc)
	return _resposta(doc)


@frappe.whitelist(methods=["POST"])
def remover_contato(atividade: str, tabela: str, linha: str) -> dict:
	if tabela not in TABELAS_DE_CONTATO:
		frappe.throw(_("Lista de contatos desconhecida."))
	doc = _plano_para_gravar(atividade)
	doc.remove(_linha(doc, tabela, linha))
	_gravar(doc)
	return _resposta(doc)


# ------------------------------------------------------------------ PDF


def _qr_data_uri(texto: str) -> str:
	if not texto:
		return ""
	import qrcode

	qr = qrcode.QRCode(border=1, box_size=8)
	qr.add_data(texto)
	qr.make(fit=True)
	buf = io.BytesIO()
	qr.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
	return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _logo_data_uri() -> str:
	from gris.festas.utils.convite_qr import _carregar_logo

	try:
		logo = _carregar_logo()
	except Exception:
		frappe.log_error(message=frappe.get_traceback(), title="Logo do PDF do plano de segurança")
		return ""
	if logo is None:
		return ""
	buf = io.BytesIO()
	logo.save(buf, format="PNG")
	return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def contexto_do_pdf(atividade: str) -> dict:
	"""O que o PDF mostra: o mesmo `serializar` da aba (com os telefones de quem pede)."""
	from gris.api.atividades.pagina import carregar
	from gris.api.atividades.participantes import contagens_por_atividade

	plano = serializar(atividade)
	atv = carregar(atividade)
	uel = frappe.db.get_singles_dict("Definicao da UEL")
	nome_uel = cstr(uel.get("nome_da_uel")).strip()
	if uel.get("numeral"):
		nome_uel = f"{nome_uel} — {uel.numeral}{('/' + uel.uf) if uel.uf else ''}"
	links = links_externos(
		atv["endereco"].get("lat"),
		atv["endereco"].get("lng"),
		atv["endereco"].get("place_id"),
		atv["endereco"].get("texto"),
	)
	maps = links.get("google_maps") or ""
	contagem = contagens_por_atividade([atividade]).get(atividade)
	riscos = [r for r in plano.get("riscos") or [] if r["aplica"]]
	return {
		"plano": plano,
		"atividade": atv,
		"uel": nome_uel or "Plano de segurança",
		"logo": _logo_data_uri(),
		"maps_url": maps,
		"qr": _qr_data_uri(maps),
		"participantes": contagem,
		"riscos": riscos,
		"riscos_fora": len(plano.get("riscos") or []) - len(riscos),
		"documentos": padrao.DOCUMENTOS_A_ANEXAR,
		"gerado_em": _quando(now_datetime()),
		"conferidos": [s for s in plano.get("servicos") or [] if s["conferido"]],
	}


def _render(ctx: dict) -> str:
	caminho = os.path.join(frappe.get_app_path("gris"), _TEMPLATE_PDF)
	# Caminho fixo do módulo (constante acima), nunca vem de entrada do usuário.
	with open(caminho, encoding="utf-8") as fh:  # nosemgrep
		return frappe.render_template(fh.read(), ctx)  # nosemgrep


def _url_fetcher(url: str, *args, **kwargs):
	"""Só data-URIs e arquivos de `gris/public/` (fontes): o PDF tem texto digitado por gente."""
	try:
		from weasyprint import URLFetcher

		fetch = URLFetcher().fetch
	except ImportError:  # WeasyPrint < 66
		from weasyprint import default_url_fetcher as fetch

	if url.startswith("data:"):
		return fetch(url, *args, **kwargs)
	if url.startswith("file://"):
		publico = os.path.realpath(frappe.get_app_path("gris", "public")) + os.sep
		caminho = os.path.realpath(unquote(urlparse(url).path))
		if caminho.startswith(publico):
			return fetch(url, *args, **kwargs)
	raise ValueError(f"Recurso externo bloqueado no PDF do plano: {url[:80]}")


def gerar_pdf(atividade: str) -> bytes:
	from weasyprint import HTML

	html = _render(contexto_do_pdf(atividade))
	base_url = frappe.get_app_path("gris", "public") + os.sep
	return HTML(string=html, base_url=base_url, url_fetcher=_url_fetcher).write_pdf()


@frappe.whitelist(methods=["GET"])
def exportar_plano(atividade: str) -> None:
	"""PDF A4 do plano. Quem só consulta recebe sem os telefones pessoais."""
	permissoes.exigir_ver(atividade)
	if not frappe.db.exists(DOCTYPE, atividade):
		frappe.throw(
			_("O plano de segurança desta atividade ainda não foi preenchido."), frappe.DoesNotExistError
		)
	titulo = frappe.db.get_value("Calendario", atividade, "atividade") or atividade
	frappe.local.response.filename = f"plano-de-seguranca-{frappe.scrub(titulo)}.pdf"
	frappe.local.response.filecontent = gerar_pdf(atividade)
	frappe.local.response.type = "pdf"
