"""Calendário único: leitura e edição das atividades pelo portal.

Toda alteração passa por duas chamadas com os mesmos dados:

1. ``previa=1``: monta o documento em memória, roda as validações do controller e devolve
   o **plano** (o que muda, seções que entram e saem, avisos). Nada é gravado.
2. ``previa=0``: recalcula o mesmo plano e grava. A tela só chama esta depois que a
   pessoa confirma o plano que viu.

A ``versao`` (``modified`` da atividade quando foi aberta) impede gravar por cima de quem
salvou no meio do caminho.
"""

from __future__ import annotations

import unicodedata
from datetime import date, datetime

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, get_datetime, getdate, today

from gris.api.calendario.consulta import CAMPOS_DA_ATIVIDADE, anexar_secoes, atividades_no_periodo
from gris.gris.doctype.calendario.calendario import secoes_com_visita

PAPEIS_QUE_VEEM = ("Visualizador Calendario", "Gestor Calendario", "Editor Calendario", "System Manager")
PAPEIS_QUE_EDITAM = ("Gestor Calendario", "Editor Calendario", "System Manager")
ORDEM_DOS_RAMOS = ("Filhotes", "Lobinho", "Escoteiro", "Sênior", "Pioneiro")
NIVEIS = ("Local", "Distrital", "Regional", "Nacional", "Interamericano", "Mundial")
# Para quem é a atividade. "Adultos" muda a geração da lista (sem jovens nem responsáveis) e,
# na fase 6, a cobrança, que vai para a própria pessoa.
PUBLICOS = ("Jovens", "Adultos")
PUBLICO_PADRAO = "Jovens"
TIPOS = {"atv": "Atividade", "sem": "Sem atividade", "abr": "Abertura geral"}
ROTULOS = {
	"tipo": "Tipo do dia",
	"titulo": "Nome",
	"quando": "Quando",
	"local": "Local",
	"nivel": "Nível",
	"publico": "Para quem",
	"endereco": "Endereço",
	"no_mapa": "Ponto no mapa",
	"local_atividade": "Local salvo",
	"ponto_de_encontro": "Saída e retorno",
	"descricao": "Descrição",
	"coordenadores": "Coordenação",
	"tem_participantes": "Lista de participantes",
	"tem_cobranca": "Cobrança pelo Gris",
	"responsaveis_participam": "Responsáveis participam",
}
# Campos da atividade que a página do calendário mostra além dos de `consulta`.
CAMPOS_DE_DETALHE = (
	"name",
	"descricao",
	"ponto_de_encontro",
	"local_atividade",
	"endereco",
	"cidade",
	"uf",
	"place_id",
	"latitude",
	"longitude",
	"distancia_sede_km",
	"duracao_sede_min",
	"tem_participantes",
	"tem_cobranca",
	"responsaveis_participam",
)

_SEMANA = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
_MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")


# ------------------------------------------------------------------ acesso


def _papeis(user: str | None = None) -> set[str]:
	return set(frappe.get_roles(user or frappe.session.user))


def pode_ver(user: str | None = None) -> bool:
	return bool(_papeis(user) & set(PAPEIS_QUE_VEEM))


def pode_editar(user: str | None = None) -> bool:
	return bool(_papeis(user) & set(PAPEIS_QUE_EDITAM)) and bool(
		frappe.has_permission("Calendario", "write", user=user)
	)


def exigir_ver():
	if frappe.session.user == "Guest" or not pode_ver():
		frappe.throw(_("Você não tem acesso ao calendário."), frappe.PermissionError)


def _exigir_editor(ptype: str):
	if not pode_editar() or not frappe.has_permission("Calendario", ptype):
		frappe.throw(_("Você não pode alterar o calendário."), frappe.PermissionError)


# ------------------------------------------------------------------ formato


def _slug(texto: str | None) -> str:
	sem_acento = "".join(
		c for c in unicodedata.normalize("NFD", texto or "") if unicodedata.category(c) != "Mn"
	)
	return sem_acento.lower().strip()


def _hora(valor: datetime) -> str:
	return valor.strftime("%Hh%M").replace("h00", "h")


def _dia(valor: date) -> str:
	return f"{_SEMANA[valor.weekday()]}., {valor.day} {_MESES[valor.month - 1]}"


def _dia_inteiro(inicio: datetime, termino: datetime) -> bool:
	return inicio.strftime("%H:%M:%S") == "00:00:00" and termino.strftime("%H:%M:%S") in (
		"00:00:00",
		"23:59:59",
	)


def quando(inicio, termino) -> str:
	"""'sáb., 19 dez · 14h às 18h' ou 'sáb., 19 dez a dom., 20 dez · dia inteiro'."""
	inicio, termino = get_datetime(inicio), get_datetime(termino or inicio)
	dias = _dia(inicio.date())
	if termino.date() != inicio.date():
		dias = f"{dias} a {_dia(termino.date())}"
	if _dia_inteiro(inicio, termino):
		return f"{dias} · dia inteiro"
	return f"{dias} · {_hora(inicio)} às {_hora(termino)}"


def _tipo(doc) -> str:
	if cint(doc.get("abertura_geral")):
		return "abr"
	if cint(doc.get("sem_atividade")):
		return "sem"
	return "atv"


def serializar(atividade) -> dict:
	"""Atividade (dict de `atividades_no_periodo` ou documento) no formato da página."""
	inicio = get_datetime(atividade.get("inicio"))
	termino = get_datetime(atividade.get("termino") or atividade.get("inicio"))
	inteiro = _dia_inteiro(inicio, termino)
	if hasattr(atividade, "get") and atividade.get("nomes_secoes") is not None:
		secoes = [{"secao": s.secao, "visita": cint(s.permite_visita)} for s in atividade.get("secoes")]
	else:
		secoes = [
			{"secao": linha.secao, "visita": cint(linha.permite_visita_novos_associados)}
			for linha in atividade.get("secoes") or []
		]
	todo = cint(atividade.get("todo_o_grupo") or atividade.get("abertura_geral"))
	from gris.api.atividades.mapas import links_externos, tem_coordenadas

	lat, lng = atividade.get("latitude"), atividade.get("longitude")
	com_ponto = tem_coordenadas(lat, lng)
	return {
		"name": atividade.get("name"),
		"tipo": _tipo(atividade),
		"titulo": atividade.get("atividade") or TIPOS[_tipo(atividade)],
		"ini": str(inicio.date()),
		"fim": str(termino.date()),
		"hi": None if inteiro else inicio.strftime("%H:%M"),
		"hf": None if inteiro else termino.strftime("%H:%M"),
		"local": atividade.get("local") or "",
		"nivel": atividade.get("nivel") or "",
		"publico": _publico(atividade.get("publico")),
		"todo_o_grupo": todo,
		"todo_visita": cint(atividade.get("todo_grupo_recebe_visita")) if todo else 0,
		"secoes": [] if todo else secoes,
		"quando": quando(inicio, termino),
		"descricao": atividade.get("descricao") or "",
		"ponto_de_encontro": atividade.get("ponto_de_encontro") or "",
		"endereco": {
			"texto": atividade.get("endereco") or "",
			"cidade": atividade.get("cidade") or "",
			"uf": atividade.get("uf") or "",
			"place_id": (atividade.get("place_id") or "") if com_ponto else "",
			"lat": flt(lat) if com_ponto else None,
			"lng": flt(lng) if com_ponto else None,
		},
		"rota": {
			"km": flt(atividade.get("distancia_sede_km")),
			"min": cint(atividade.get("duracao_sede_min")),
		}
		if atividade.get("distancia_sede_km")
		else None,
		"links": links_externos(lat, lng, atividade.get("place_id"), atividade.get("endereco")),
		"local_atividade": atividade.get("local_atividade") or "",
		"coordenadores": [
			{"associado": c.get("associado"), "nome": c.get("nome") or ""}
			for c in atividade.get("coordenadores") or []
		],
		"tem_participantes": cint(atividade.get("tem_participantes")),
		"tem_cobranca": cint(atividade.get("tem_cobranca")),
		"responsaveis_participam": cint(atividade.get("responsaveis_participam")),
		"versao": cstr(atividade.get("modified")),
	}


# ------------------------------------------------------------------ leitura


def catalogo_de_secoes(extras: list[str] | None = None) -> list[dict]:
	"""Seções conhecidas com o ramo, na ordem Filhotes → Pioneiro, depois o resto."""
	ramo_da_secao: dict[str, str | None] = {}
	for linha in frappe.get_all(
		"Associado", filters={"secao": ["is", "set"]}, fields=["secao", "ramo"], distinct=True
	):
		ramo_da_secao.setdefault(linha.secao, linha.ramo)
	ramo_da_secao.setdefault("Diretoria", None)
	for secao in extras or []:
		ramo_da_secao.setdefault(secao, None)

	def ordem(item):
		secao, ramo = item
		posicao = ORDEM_DOS_RAMOS.index(ramo) if ramo in ORDEM_DOS_RAMOS else len(ORDEM_DOS_RAMOS)
		return (posicao, secao == "Diretoria", secao)

	return [
		{"secao": secao, "ramo": ramo or "", "ramo_slug": _slug(ramo) or "outro"}
		for secao, ramo in sorted(ramo_da_secao.items(), key=ordem)
	]


def anexar_detalhes(atividades: list) -> list:
	"""Endereço, descrição, switches e coordenadores das atividades, em duas consultas."""
	if not atividades:
		return atividades
	nomes = [a.name for a in atividades]
	detalhes = {
		d.name: d
		for d in frappe.get_all("Calendario", filters={"name": ["in", nomes]}, fields=list(CAMPOS_DE_DETALHE))
	}
	coordenadores: dict[str, list] = {}
	for linha in frappe.get_all(
		"Calendario Coordenador",
		filters={"parenttype": "Calendario", "parent": ["in", nomes]},
		fields=["parent", "associado", "nome"],
		order_by="idx asc",
	):
		coordenadores.setdefault(linha.parent, []).append(linha)
	for a in atividades:
		a.update({k: v for k, v in (detalhes.get(a.name) or {}).items() if k != "name"})
		a.coordenadores = coordenadores.get(a.name, [])
	return atividades


def dados_do_ano(ano: int) -> dict:
	atividades = anexar_detalhes(atividades_no_periodo(f"{ano}-01-01", f"{ano}-12-31"))
	usadas = sorted({s for a in atividades for s in a.nomes_secoes})
	feriados = frappe.get_all(
		"Feriados",
		filters={"data": ["between", [f"{ano}-01-01", f"{ano}-12-31"]]},
		fields=["nome", "data", "tipo"],
		order_by="data asc",
	)
	return {
		"ano": ano,
		"hoje": today(),
		"atividades": [serializar(a) for a in atividades],
		"feriados": [{"data": str(f.data), "nome": f.nome, "tipo": f.tipo or "Geral"} for f in feriados],
		"secoes": catalogo_de_secoes(usadas),
		"pode_editar": pode_editar(),
	}


@frappe.whitelist()
def listar_atividades(ano: int | str | None = None) -> dict:
	"""Atividades, feriados e seções de um ano, para a página trocar de ano sem recarregar."""
	exigir_ver()
	try:
		ano = int(ano)
	except (TypeError, ValueError):
		ano = getdate(today()).year
	return dados_do_ano(ano)


# ------------------------------------------------------------------ edição


def _publico(valor) -> str:
	return valor if valor in PUBLICOS else PUBLICO_PADRAO


def _foto(doc) -> dict:
	"""O que a confirmação compara, num formato que não muda com o save."""
	endereco = cstr(doc.get("endereco")).strip()
	cidade, uf = cstr(doc.get("cidade")).strip(), cstr(doc.get("uf")).strip()
	if endereco and cidade and cidade not in endereco:
		endereco = f"{endereco} · {' - '.join(p for p in (cidade, uf) if p)}"
	from gris.api.atividades.mapas import tem_coordenadas

	return {
		"endereco": endereco,
		# Escolher no Google o mesmo texto que já estava digitado também é mudança.
		"no_mapa": cstr(doc.get("place_id")).strip()
		if tem_coordenadas(doc.get("latitude"), doc.get("longitude"))
		else "",
		"local_atividade": _nome_do_local(doc.get("local_atividade")),
		"ponto_de_encontro": cstr(doc.get("ponto_de_encontro")).strip(),
		"descricao": cstr(doc.get("descricao")).strip(),
		"coordenadores": ", ".join(
			cstr(c.nome or c.associado) for c in doc.get("coordenadores") or [] if c.associado
		),
		"tem_participantes": cint(doc.get("tem_participantes")),
		"tem_cobranca": cint(doc.get("tem_cobranca")),
		"responsaveis_participam": cint(doc.get("responsaveis_participam")),
		"tipo": _tipo(doc),
		"titulo": doc.atividade or "",
		"quando": quando(doc.inicio, doc.termino) if doc.inicio else "",
		"local": doc.local or "",
		"nivel": doc.nivel or "",
		"publico": _publico(doc.get("publico")),
		"todo_o_grupo": cint(doc.todo_o_grupo or doc.abertura_geral),
		"secoes": [linha.secao for linha in doc.get("secoes") or []],
		"visitas": secoes_com_visita(doc),
		"ini": str(getdate(doc.inicio)) if doc.inicio else "",
		"fim": str(getdate(doc.termino)) if doc.termino else "",
	}


def _nome_do_local(nome: str | None) -> str:
	if not nome:
		return ""
	return frappe.db.get_value("Local de Atividade", nome, "nome") or nome


def _data(valor, rotulo: str) -> date:
	try:
		return getdate(valor)
	except Exception:
		frappe.throw(_("Confira a data de {0}.").format(rotulo))


def _horario(valor, rotulo: str) -> str:
	texto = cstr(valor).strip()
	try:
		return datetime.strptime(texto, "%H:%M").strftime("%H:%M:%S")
	except ValueError:
		frappe.throw(_("Confira o horário {0}: use o formato 14:30.").format(rotulo))


def _aplicar(doc, dados: dict):
	tipo_antes = None if doc.is_new() else _tipo(doc)
	tipo = dados.get("tipo") if dados.get("tipo") in TIPOS else "atv"
	doc.sem_atividade = 1 if tipo == "sem" else 0
	doc.abertura_geral = 1 if tipo == "abr" else 0
	doc.atividade = cstr(dados.get("titulo")).strip()
	if tipo != "abr" and not doc.atividade:
		frappe.throw(_("Dê um nome para a atividade."))

	ini, fim = _data(dados.get("ini"), _("início")), _data(dados.get("fim") or dados.get("ini"), _("término"))
	if cint(dados.get("dia_inteiro")):
		doc.inicio, doc.termino = f"{ini} 00:00:00", f"{fim} 23:59:59"
	else:
		doc.inicio = f"{ini} {_horario(dados.get('hi'), _('de início'))}"
		doc.termino = f"{fim} {_horario(dados.get('hf'), _('de término'))}"

	doc.local = "" if tipo == "sem" else cstr(dados.get("local")).strip()[:140]
	nivel = cstr(dados.get("nivel")).strip()
	doc.nivel = nivel if tipo != "sem" and nivel in NIVEIS else ""
	# Chave ausente mantém o gravado. Só atividade tem público; o resto fica no padrão.
	publico = dados.get("publico") if "publico" in dados else doc.get("publico")
	doc.publico = _publico(publico) if tipo == "atv" else PUBLICO_PADRAO

	_aplicar_detalhes(doc, dados, tipo, tipo_antes)

	doc.todo_o_grupo = 1 if (tipo == "abr" or cint(dados.get("todo_o_grupo"))) else 0
	doc.todo_grupo_recebe_visita = (
		1 if (tipo == "atv" and doc.todo_o_grupo and cint(dados.get("todo_visita"))) else 0
	)
	doc.set("secoes", [])
	if not doc.todo_o_grupo:
		for item in dados.get("secoes") or []:
			secao = cstr(item.get("secao") if isinstance(item, dict) else item).strip()[:140]
			if not secao:
				continue
			visita = cint(item.get("visita")) if isinstance(item, dict) and tipo == "atv" else 0
			doc.append("secoes", {"secao": secao, "permite_visita_novos_associados": visita})


def _texto(valor, limite: int) -> str:
	return cstr(valor).strip()[:limite]


def _aplicar_endereco(doc, endereco) -> None:
	"""Endereço do formulário: texto livre ou um lugar do Google (com place_id e coordenadas).

	As coordenadas vêm do navegador, que as recebeu do proxy `detalhar_endereco`. Fora da faixa
	válida, ou sem place_id, o endereço fica só como texto.
	"""
	from gris.api.atividades.mapas import tem_coordenadas
	from gris.utils.google_maps import place_id_valido

	endereco = endereco if isinstance(endereco, dict) else {"texto": endereco}
	doc.endereco = _texto(endereco.get("texto"), 500)
	doc.cidade = _texto(endereco.get("cidade"), 140)
	doc.uf = _texto(endereco.get("uf"), 2).upper()
	lat, lng, place_id = endereco.get("lat"), endereco.get("lng"), cstr(endereco.get("place_id")).strip()
	if doc.endereco and place_id_valido(place_id) and tem_coordenadas(lat, lng):
		doc.place_id, doc.latitude, doc.longitude = place_id, flt(lat), flt(lng)
	else:
		doc.place_id, doc.latitude, doc.longitude = "", None, None
	# Local salvo escolhido no campo: vem junto com o endereço dele. Endereço mudado à mão
	# depois da escolha chega sem o local (o navegador solta o vínculo).
	local = cstr(endereco.get("local_atividade")).strip()
	doc.local_atividade = (
		local if doc.endereco and local and frappe.db.exists("Local de Atividade", local) else None
	)


def _aplicar_coordenadores(doc, nomes) -> None:
	"""Coordenação: Associados adultos ativos. Quem já coordenava continua, mesmo se mudou."""
	ja_estavam = {c.associado for c in doc.get("coordenadores") or []}
	pedidos = []
	for item in nomes or []:
		nome = cstr(item.get("associado") if isinstance(item, dict) else item).strip()
		if nome and nome not in pedidos:
			pedidos.append(nome)
	novos = [n for n in pedidos if n not in ja_estavam]
	nomes_atuais = {c.associado: c.nome for c in doc.get("coordenadores") or []}
	if novos:
		validos = {
			a.name: a
			for a in frappe.get_all(
				"Associado",
				filters={"name": ["in", novos]},
				fields=["name", "nome_completo", "status_no_grupo", "categoria"],
			)
		}
		for nome in novos:
			a = validos.get(nome)
			if not a or a.status_no_grupo != "Ativo" or a.categoria == "Beneficiário":
				frappe.throw(_("A coordenação precisa ser de um associado adulto ativo."))
			nomes_atuais[nome] = a.nome_completo
	doc.set("coordenadores", [])
	for nome in pedidos:
		doc.append("coordenadores", {"associado": nome, "nome": nomes_atuais.get(nome)})


def _aplicar_detalhes(doc, dados: dict, tipo: str, tipo_antes: str | None = None) -> None:
	"""Campos da página da atividade. Chave ausente em `dados` mantém o valor gravado.

	O formulário do /calendario não manda nenhum deles: endereço, coordenação, descrição e os
	switches são editados só na página da atividade.
	"""
	if "descricao" in dados:
		doc.descricao = _texto(dados.get("descricao"), 2000)
	if tipo == "sem":
		# Sem atividade não acontece em lugar nenhum nem tem quem coordene.
		doc.ponto_de_encontro = ""
		_aplicar_endereco(doc, {})
		doc.set("coordenadores", [])
		doc.tem_participantes = doc.tem_cobranca = doc.responsaveis_participam = 0
		return
	if "ponto_de_encontro" in dados:
		doc.ponto_de_encontro = _texto(dados.get("ponto_de_encontro"), 140)
	if "endereco" in dados:
		_aplicar_endereco(doc, dados.get("endereco"))
	if "coordenadores" in dados:
		_aplicar_coordenadores(doc, dados.get("coordenadores"))
	if tipo != "atv":
		doc.tem_participantes = doc.tem_cobranca = doc.responsaveis_participam = 0
		return
	if tipo_antes != "atv" and "tem_participantes" not in dados:
		# Atividade nova, ou que era Abertura geral / Sem atividade: nasce com lista.
		doc.tem_participantes = 1
	if "tem_participantes" in dados:
		doc.tem_participantes = 1 if cint(dados.get("tem_participantes")) else 0
	if "tem_cobranca" in dados:
		doc.tem_cobranca = 1 if cint(dados.get("tem_cobranca")) else 0
	if "responsaveis_participam" in dados:
		doc.responsaveis_participam = 1 if cint(dados.get("responsaveis_participam")) else 0
	if doc.publico == "Adultos":
		# Atividade para adultos não leva os responsáveis dos jovens (nem os jovens).
		doc.responsaveis_participam = 0


def _avisos(doc, nome_atual: str | None) -> list[dict]:
	ini, fim = getdate(doc.inicio), getdate(doc.termino)
	avisos = []
	for feriado in frappe.get_all(
		"Feriados", filters={"data": ["between", [ini, fim]]}, fields=["nome", "data"], order_by="data"
	):
		avisos.append(
			{
				"tipo": "feriado",
				"texto": _("{0} é feriado ({1}). Confira se a atividade acontece mesmo assim.").format(
					_dia(getdate(feriado.data)), feriado.nome
				),
			}
		)

	if not cint(doc.sem_atividade):
		minhas = {linha.secao for linha in doc.get("secoes") or []}
		todo = cint(doc.todo_o_grupo)
		for outra in atividades_no_periodo(ini, fim):
			if outra.name == nome_atual or not cint(outra.sem_atividade):
				continue
			if outra.todo_o_grupo:
				quem = _("Todo o grupo")
			elif todo:
				quem = ", ".join(outra.nomes_secoes)
			else:
				comuns = [s for s in outra.nomes_secoes if s in minhas]
				if not comuns:
					continue
				quem = ", ".join(comuns)
			avisos.append(
				{
					"tipo": "sem_atividade",
					"texto": _('{0} tem "{1}" marcado nesse período.').format(quem, outra.atividade),
				}
			)

	if fim < getdate(today()):
		avisos.append({"tipo": "passado", "texto": _("Essa data já passou. A alteração muda o histórico.")})
	return avisos


def _plano(antes: dict | None, depois: dict, doc, nome_atual: str | None) -> dict:
	plano = {
		"acao": "alterar" if antes else "criar",
		"resumo": {"tipo": depois["tipo"], "titulo": depois["titulo"], "quando": depois["quando"]},
		"mudancas": [],
		"secoes_incluidas": [],
		"secoes_removidas": [],
		"visitas_incluidas": [],
		"visitas_removidas": [],
		"todo_o_grupo": depois["todo_o_grupo"],
		"secoes": depois["secoes"],
		"local": depois["local"],
		"nivel": depois["nivel"],
		"publico": depois["publico"],
		"endereco": depois["endereco"],
		"coordenadores": depois["coordenadores"],
		"tem_participantes": depois["tem_participantes"],
		"tem_cobranca": depois["tem_cobranca"],
		"responsaveis_participam": depois["responsaveis_participam"],
		"avisos": _avisos(doc, nome_atual),
	}
	plano["avisa_metodos"] = True
	if not antes:
		plano["secoes_incluidas"] = depois["secoes"]
		plano["visitas_incluidas"] = depois["visitas"]
		return plano

	for campo in CAMPOS_DA_PREVIA:
		if antes[campo] != depois[campo]:
			valor = _FORMATO_DA_PREVIA.get(campo, lambda v: v or "—")
			plano["mudancas"].append(
				{
					"campo": campo,
					"rotulo": ROTULOS[campo],
					"antes": valor(antes[campo]),
					"depois": valor(depois[campo]),
				}
			)

	grupo = _("Todo o grupo")
	quem_antes = [grupo] if antes["todo_o_grupo"] else antes["secoes"]
	quem_depois = [grupo] if depois["todo_o_grupo"] else depois["secoes"]
	plano["secoes_incluidas"] = [s for s in quem_depois if s not in quem_antes]
	plano["secoes_removidas"] = [s for s in quem_antes if s not in quem_depois]
	plano["visitas_incluidas"] = [s for s in depois["visitas"] if s not in antes["visitas"]]
	plano["visitas_removidas"] = [
		s for s in antes["visitas"] if s not in depois["visitas"] and s in quem_depois
	]
	# Descrição, coordenação e os switches não vão no aviso do WhatsApp de Métodos.
	plano["avisa_metodos"] = any(m["campo"] in CAMPOS_AVISADOS for m in plano["mudancas"]) or any(
		plano[k] for k in ("secoes_incluidas", "secoes_removidas", "visitas_incluidas", "visitas_removidas")
	)
	return plano


CAMPOS_DA_PREVIA = (
	"tipo",
	"titulo",
	"quando",
	"local",
	"endereco",
	"no_mapa",
	"local_atividade",
	"ponto_de_encontro",
	"nivel",
	"publico",
	"descricao",
	"coordenadores",
	"tem_participantes",
	"tem_cobranca",
	"responsaveis_participam",
)


CAMPOS_AVISADOS = frozenset({"tipo", "titulo", "quando", "local", "endereco", "ponto_de_encontro", "nivel"})


def _resumo_do_texto(texto: str) -> str:
	texto = " ".join((texto or "").split())
	return "—" if not texto else (texto if len(texto) <= 80 else f"{texto[:79]}…")


_FORMATO_DA_PREVIA = {
	"tipo": lambda v: TIPOS[v],
	"publico": lambda v: "Para adultos" if v == "Adultos" else "Para jovens",
	"descricao": _resumo_do_texto,
	"tem_participantes": lambda v: "ligada" if v else "desligada",
	"tem_cobranca": lambda v: "ligada" if v else "desligada",
	"responsaveis_participam": lambda v: "sim" if v else "não",
	"no_mapa": lambda v: "sim" if v else "não, só o texto",
}


def _sem_mudanca(plano: dict) -> bool:
	return plano["acao"] == "alterar" and not any(
		plano[k]
		for k in (
			"mudancas",
			"secoes_incluidas",
			"secoes_removidas",
			"visitas_incluidas",
			"visitas_removidas",
		)
	)


def _conferir_versao(doc, versao: str | None):
	if versao and cstr(doc.modified) != cstr(versao):
		frappe.throw(
			_("Esta atividade mudou desde que você abriu. Recarregue para ver a versão atual."),
			frappe.TimestampMismatchError,
		)


# O que o coordenador muda pelo formulário da página: tudo, menos o tipo do dia, que continua
# com quem edita o calendário (decisão do usuário em 11/12/2026).
CAMPOS_DA_PAGINA = (
	"titulo",
	"ini",
	"fim",
	"dia_inteiro",
	"hi",
	"hf",
	"nivel",
	"todo_o_grupo",
	"todo_visita",
	"secoes",
	"descricao",
	"publico",
	"ponto_de_encontro",
	"endereco",
	"local",
	"coordenadores",
	"tem_participantes",
	"tem_cobranca",
	"responsaveis_participam",
)


def _so_coordenador(nome: str | None) -> bool:
	"""True quando quem salva só pode pelo vínculo de coordenador (sem papel do calendário)."""
	if pode_editar() and frappe.has_permission("Calendario", "write" if nome else "create"):
		return False
	from gris.api.atividades.permissoes import pode_gerir_atividade

	if nome and frappe.db.exists("Calendario", nome) and pode_gerir_atividade(nome):
		return True
	frappe.throw(_("Você não pode alterar o calendário."), frappe.PermissionError)


def _dados_do_coordenador(doc, dados: dict) -> dict:
	"""Os dados gravados, com os campos da página vindos do formulário (o tipo fica o gravado)."""
	base = serializar(doc)
	base["dia_inteiro"] = 0 if base["hi"] else 1
	base.pop("endereco", None)
	base.pop("coordenadores", None)
	base.update({k: dados[k] for k in CAMPOS_DA_PAGINA if k in dados})
	return base


@frappe.whitelist(methods=["POST"])
def salvar_atividade(dados: str | dict, previa: int | str = 1, versao: str | None = None) -> dict:
	"""Cria (sem ``name``) ou altera uma atividade. Com ``previa=1`` só devolve o plano.

	O coordenador da atividade (sem papel do calendário) altera os campos da página da
	atividade (`CAMPOS_DA_PAGINA`, tudo menos o tipo do dia); o que vier a mais é ignorado.
	"""
	dados = frappe.parse_json(dados) if isinstance(dados, str) else (dados or {})
	nome = cstr(dados.get("name")).strip() or None
	so_coordenador = _so_coordenador(nome)

	if nome:
		doc = frappe.get_doc("Calendario", nome)
		_conferir_versao(doc, versao)
		antes = _foto(doc)
	else:
		doc = frappe.new_doc("Calendario")
		antes = None

	if so_coordenador:
		dados = _dados_do_coordenador(doc, dados)
	_aplicar(doc, dados)
	doc.validate()  # mesmas regras do save, sem gravar: a prévia já recusa o que o save recusaria
	plano = _plano(antes, _foto(doc), doc, nome)

	if cint(previa):
		return {"plano": plano, "sem_mudanca": _sem_mudanca(plano)}

	if _sem_mudanca(plano):
		frappe.throw(_("Nada mudou nesta atividade."))
	if nome:
		# Coordenador sem papel no DocType: o acesso foi conferido em `_so_coordenador`.
		doc.save(ignore_permissions=so_coordenador)
	else:
		doc.insert()

	saida = {"plano": plano, "atividade": serializar(doc)}
	if nome and _mudou_quem_participa(plano):
		from gris.api.atividades.participantes import novos_na_lista

		# A lista já montada não muda sozinha: a página oferece "Atualizar lista".
		saida["novos_na_lista"] = novos_na_lista(nome)
	return saida


def _mudou_quem_participa(plano: dict) -> bool:
	return bool(plano["secoes_incluidas"]) or any(
		m["campo"] in ("publico", "responsaveis_participam") for m in plano["mudancas"]
	)


@frappe.whitelist(methods=["POST"])
def excluir_atividade(name: str, previa: int | str = 1, versao: str | None = None) -> dict:
	"""Exclui uma atividade inteira (todas as seções). Com ``previa=1`` só devolve o resumo."""
	_exigir_editor("delete")
	doc = frappe.get_doc("Calendario", name)
	_conferir_versao(doc, versao)
	foto = _foto(doc)
	plano = {
		"acao": "excluir",
		"resumo": {"tipo": foto["tipo"], "titulo": foto["titulo"], "quando": foto["quando"]},
		"todo_o_grupo": foto["todo_o_grupo"],
		"secoes": foto["secoes"],
	}
	if cint(previa):
		return {"plano": plano}

	frappe.delete_doc("Calendario", name)
	return {"plano": plano, "excluida": name}


@frappe.whitelist()
def buscar_atividades(termo: str, limite: int | str = 20) -> list[dict]:
	"""Atividades pelo nome em qualquer data: as próximas primeiro, depois as passadas.

	A busca da página não filtra o mês na tela (a atividade pode estar em outro mês):
	devolve a lista para a pessoa abrir a que quer.
	"""
	exigir_ver()
	termo = cstr(termo).strip()
	if len(termo) < 2:
		return []
	limite = min(max(cint(limite) or 20, 1), 50)
	filtro = {"atividade": ["like", f"%{termo}%"]}
	inicio_de_hoje = f"{today()} 00:00:00"

	proximas = frappe.get_all(
		"Calendario",
		filters={**filtro, "termino": [">=", inicio_de_hoje]},
		fields=list(CAMPOS_DA_ATIVIDADE),
		order_by="inicio asc",
		limit_page_length=limite,
	)
	passadas = []
	if len(proximas) < limite:
		passadas = frappe.get_all(
			"Calendario",
			filters={**filtro, "termino": ["<", inicio_de_hoje]},
			fields=list(CAMPOS_DA_ATIVIDADE),
			order_by="inicio desc",
			limit_page_length=limite - len(proximas),
		)
	return [serializar(a) for a in anexar_secoes(proximas + passadas)]
