"""Locais de atividade: lista, detalhe, cadastro e o vínculo com a atividade.

Ver locais: papéis do calendário e quem coordena atividade por vir. Criar e editar: quem
edita o calendário ou coordena atividade por vir (`permissoes.pode_editar_locais`). O
coordenador não tem papel nos DocTypes: as gravações daqui usam ``ignore_permissions=True``
**depois** de ``exigir_editar_locais``.

Tudo o que a página mostra sai em consultas agregadas (contagens por ``group by``).
"""

from __future__ import annotations

import re

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, cstr, flt, get_datetime, getdate, today, validate_email_address

from gris.api.atividades import permissoes
from gris.api.atividades.mapas import links_externos, tem_coordenadas

DOCTYPE = "Local de Atividade"
TIPOS = ("Particular", "Público")
ROTA = "/calendario/locais"
_MESES = ("Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez")
LIMITE_CONTATOS = 20


# ------------------------------------------------------------------ funções puras


def problemas_dos_contatos(contatos: list[dict]) -> list[str]:
	"""Cada contato precisa de telefone ou e-mail; pessoa e função são opcionais."""
	problemas = []
	for numero, c in enumerate(contatos or [], start=1):
		telefone, email = cstr(c.get("telefone")).strip(), cstr(c.get("email")).strip()
		quem = cstr(c.get("pessoa")).strip() or cstr(c.get("funcao")).strip() or f"contato {numero}"
		if not telefone and not email:
			problemas.append(_("O {0} precisa de telefone ou e-mail.").format(quem))
		elif email and not validate_email_address(email):
			problemas.append(_("O e-mail de {0} não parece válido.").format(quem))
		elif telefone and len(re.sub(r"\D", "", telefone)) < 8:
			problemas.append(_("O telefone de {0} está incompleto.").format(quem))
	return problemas


def data_br(data) -> str:
	"""'12/01/2027'."""
	return getdate(data).strftime("%d/%m/%Y") if data else ""


def mes_ano(data) -> str:
	"""'Jan/2027'."""
	if not data:
		return ""
	d = getdate(data)
	return f"{_MESES[d.month - 1]}/{d.year}"


def situacao_da_visita(ultima, hoje=None) -> dict:
	"""Verde até 1 ano, âmbar depois disso, vermelho sem visita (prancheta l-lista)."""
	if not ultima:
		return {"estado": "sem", "texto": "Sem visita"}
	ultima, hoje = getdate(ultima), getdate(hoje or today())
	try:
		um_ano_depois = ultima.replace(year=ultima.year + 1)
	except ValueError:  # 29/02
		um_ano_depois = ultima.replace(year=ultima.year + 1, day=28)
	if hoje > um_ano_depois:
		return {"estado": "vencida", "texto": f"{mes_ano(ultima)} · mais de 1 ano"}
	return {"estado": "ok", "texto": mes_ano(ultima)}


def endereco_do_local(local: dict) -> dict:
	"""Endereço no formato do formulário da atividade (o mesmo de `serializar`)."""
	lat, lng = local.get("latitude"), local.get("longitude")
	com_ponto = tem_coordenadas(lat, lng)
	return {
		"texto": local.get("endereco") or "",
		"cidade": local.get("cidade") or "",
		"uf": local.get("uf") or "",
		"place_id": (local.get("place_id") or "") if com_ponto else "",
		"lat": flt(lat) if com_ponto else None,
		"lng": flt(lng) if com_ponto else None,
	}


def cidade_uf(local: dict) -> str:
	return " - ".join(p for p in (cstr(local.get("cidade")).strip(), cstr(local.get("uf")).strip()) if p)


def url_do_local(name: str) -> str:
	return f"{ROTA}/{name}"


# ------------------------------------------------------------------ leitura


def _contagem_de_atividades(nomes: list[str]) -> dict[str, int]:
	if not nomes:
		return {}
	linhas = frappe.get_all(
		"Calendario",
		filters={"local_atividade": ["in", nomes]},
		fields=["local_atividade", "count(name) as total"],
		group_by="local_atividade",
	)
	return {linha.local_atividade: cint(linha.total) for linha in linhas}


def _rascunhos(nomes: list[str]) -> set[str]:
	if not nomes:
		return set()
	return set(
		frappe.get_all(
			"Visita Tecnica",
			filters={"local": ["in", nomes], "status": "Rascunho"},
			pluck="local",
			distinct=True,
		)
	)


def listar_locais() -> dict:
	"""Todos os locais, com a situação da visita técnica e o número de atividades."""
	locais = frappe.get_all(
		DOCTYPE,
		fields=["name", "nome", "tipo", "cidade", "uf", "endereco", "ultima_visita"],
		order_by="nome asc",
	)
	nomes = [local.name for local in locais]
	atividades = _contagem_de_atividades(nomes)
	rascunhos = _rascunhos(nomes)
	hoje = today()
	itens = [
		{
			"name": local.name,
			"nome": local.nome,
			"tipo": local.tipo or "",
			"cidade": cidade_uf(local),
			"endereco": local.endereco or "",
			"ultima_visita": str(local.ultima_visita) if local.ultima_visita else "",
			"visita": situacao_da_visita(local.ultima_visita, hoje),
			"visita_em_andamento": local.name in rascunhos,
			"atividades": atividades.get(local.name, 0),
			"url": url_do_local(local.name),
		}
		for local in locais
	]
	return {"locais": itens, "pode_editar": permissoes.pode_editar_locais()}


def _contatos(doc) -> list[dict]:
	from gris.api.atividades.pagina import numero_do_whatsapp

	saida = []
	for c in doc.get("contatos") or []:
		telefone = cstr(c.telefone).strip()
		saida.append(
			{
				"pessoa": c.pessoa or "",
				"funcao": c.funcao or "",
				"telefone": telefone,
				"email": c.email or "",
				"tel": re.sub(r"[^\d+]", "", telefone),
				"whatsapp": numero_do_whatsapp(telefone),
			}
		)
	return saida


def serializar_local(doc) -> dict:
	endereco = endereco_do_local(doc.as_dict())
	return {
		"name": doc.name,
		"nome": doc.nome,
		"tipo": doc.tipo or "",
		"cidade": cidade_uf(doc),
		"endereco": endereco,
		"links": links_externos(endereco["lat"], endereco["lng"], endereco["place_id"], endereco["texto"]),
		"rota": {"km": flt(doc.distancia_sede_km), "min": cint(doc.duracao_sede_min)}
		if doc.distancia_sede_km
		else None,
		"informacoes": doc.informacoes or "",
		"contatos": _contatos(doc),
		"ultima_visita": str(doc.ultima_visita) if doc.ultima_visita else "",
		"ultima_visita_br": data_br(doc.ultima_visita),
		"visita": situacao_da_visita(doc.ultima_visita),
		"versao": cstr(doc.modified),
		"url": url_do_local(doc.name),
	}


def _atividades_do_local(name: str) -> list[dict]:
	"""Atividades que usaram o local, da mais recente para a mais antiga."""
	from gris.api.calendario.atividades import quando

	linhas = frappe.get_all(
		"Calendario",
		filters={"local_atividade": name},
		fields=["name", "atividade", "inicio", "termino"],
		order_by="inicio desc",
	)
	ve_todas = bool(permissoes.papeis_do_usuario() & permissoes.PAPEIS_QUE_VEEM)
	minhas = set() if ve_todas else set(permissoes.atividades_que_coordena())
	hoje = getdate(today())
	return [
		{
			"name": a.name,
			"titulo": a.atividade or "",
			"quando": quando(a.inicio, a.termino or a.inicio),
			"ja_aconteceu": getdate(a.termino or a.inicio) < hoje,
			"url": f"/calendario/atividades/{a.name}" if ve_todas or a.name in minhas else "",
		}
		for a in linhas
	]


def contexto_do_local(name: str) -> dict:
	from gris.api.atividades import visitas
	from gris.api.atividades.mapas import origem_da_sede
	from gris.api.atividades.pagina import mapa_embutido, texto_da_rota
	from gris.utils import google_maps

	permissoes.exigir_ver_locais()
	if not frappe.db.exists(DOCTYPE, name):
		frappe.throw(_("Local não encontrado."), frappe.DoesNotExistError)
	doc = frappe.get_doc(DOCTYPE, name)
	local = serializar_local(doc)
	pode_editar = permissoes.pode_editar_locais()
	historico = visitas.historico_do_local(name)
	return {
		"local": local,
		"pode_editar": pode_editar,
		"mapa": mapa_embutido(local["endereco"], google_maps.chave_do_navegador(), origem_da_sede()),
		"mapa_sem_chave": not google_maps.chave_do_navegador(),
		"busca_de_endereco": google_maps.disponivel() if pode_editar else False,
		"rota_texto": texto_da_rota(local["rota"]),
		"visitas": historico,
		"ultima": visitas.ultima_concluida(name),
		"rascunho": next((v for v in historico if v["status"] == "Rascunho"), None),
		"fotos": visitas.fotos_do_local(name),
		"atividades": _atividades_do_local(name),
	}


# ------------------------------------------------------------------ gravação


def _falha(mensagem: str, **extra) -> dict:
	return {"ok": False, "mensagem": mensagem, **extra}


def _aplicar_endereco(doc, endereco) -> None:
	from gris.utils.google_maps import place_id_valido

	endereco = endereco if isinstance(endereco, dict) else {"texto": endereco}
	doc.endereco = cstr(endereco.get("texto")).strip()[:500]
	doc.cidade = cstr(endereco.get("cidade")).strip()[:140]
	doc.uf = cstr(endereco.get("uf")).strip()[:2].upper()
	lat, lng, place_id = endereco.get("lat"), endereco.get("lng"), cstr(endereco.get("place_id")).strip()
	if doc.endereco and place_id_valido(place_id) and tem_coordenadas(lat, lng):
		doc.place_id, doc.latitude, doc.longitude = place_id, flt(lat), flt(lng)
	else:
		doc.place_id, doc.latitude, doc.longitude = "", None, None


def _aplicar(doc, dados: dict) -> None:
	doc.nome = " ".join(cstr(dados.get("nome")).split())[:140]
	tipo = cstr(dados.get("tipo")).strip()
	doc.tipo = tipo if tipo in TIPOS else ""
	if "endereco" in dados:
		_aplicar_endereco(doc, dados.get("endereco"))
	doc.informacoes = cstr(dados.get("informacoes")).strip()[:4000]
	contatos = dados.get("contatos") or []
	if not isinstance(contatos, list):
		contatos = []
	doc.set("contatos", [])
	for c in contatos[:LIMITE_CONTATOS]:
		if not isinstance(c, dict):
			continue
		doc.append(
			"contatos",
			{campo: cstr(c.get(campo)).strip()[:140] for campo in ("pessoa", "funcao", "telefone", "email")},
		)


def _conferir_dados(doc) -> dict | None:
	if not doc.nome:
		return _falha(_("Dê um nome ao local."), campo="nome")
	repetido = frappe.db.get_value(DOCTYPE, {"nome": doc.nome, "name": ["!=", doc.name or ""]}, "name")
	if repetido:
		return _falha(_("Já existe um local chamado {0}.").format(doc.nome), campo="nome", existente=repetido)
	problemas = problemas_dos_contatos(
		[c.as_dict() for c in doc.get("contatos") or [] if any((c.pessoa, c.funcao, c.telefone, c.email))]
	)
	if problemas:
		return _falha(problemas[0], campo="contatos")
	return None


@frappe.whitelist(methods=["POST"])
def salvar_local(dados: str | dict, versao: str | None = None) -> dict:
	"""Cria (sem ``name``) ou altera um local. Erros previstos voltam como dado."""
	permissoes.exigir_editar_locais()
	dados = frappe.parse_json(dados) if isinstance(dados, str) else (dados or {})
	if not isinstance(dados, dict):
		frappe.throw(_("Dados inválidos."))
	nome = cstr(dados.get("name")).strip()
	if nome:
		if not frappe.db.exists(DOCTYPE, nome):
			frappe.throw(_("Local não encontrado."), frappe.DoesNotExistError)
		doc = frappe.get_doc(DOCTYPE, nome)
		if versao and get_datetime(versao) != get_datetime(doc.modified):
			return _falha(
				_("Este local mudou desde que você abriu. Recarregue para ver a versão atual."),
				conflito=True,
			)
	else:
		doc = frappe.new_doc(DOCTYPE)
	_aplicar(doc, dados)
	falha = _conferir_dados(doc)
	if falha:
		return falha
	# Coordenador sem papel no DocType: o acesso foi conferido em `exigir_editar_locais`.
	if nome:
		doc.save(ignore_permissions=True)
	else:
		doc.insert(ignore_permissions=True)
	return {"ok": True, "name": doc.name, "url": url_do_local(doc.name), "local": serializar_local(doc)}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60)
def buscar_locais(texto: str = "", limite: int | str = 6) -> dict:
	"""Locais salvos para o campo Endereço da atividade (por nome, cidade ou endereço)."""
	permissoes.exigir_ver_locais()
	texto = " ".join(cstr(texto).split())
	if len(texto) < 2:
		return {"ok": True, "locais": []}
	termo = f"%{texto}%"
	linhas = frappe.get_all(
		DOCTYPE,
		or_filters={"nome": ["like", termo], "cidade": ["like", termo], "endereco": ["like", termo]},
		fields=[
			"name",
			"nome",
			"cidade",
			"uf",
			"endereco",
			"place_id",
			"latitude",
			"longitude",
			"ultima_visita",
		],
		order_by="nome asc",
		limit=max(1, min(cint(limite) or 6, 10)),
	)
	return {
		"ok": True,
		"locais": [
			{
				"name": local.name,
				"nome": local.nome,
				"cidade": cidade_uf(local),
				"endereco": endereco_do_local(local),
				"visita": situacao_da_visita(local.ultima_visita),
			}
			for local in linhas
		],
	}


@frappe.whitelist(methods=["POST"])
def salvar_como_local(atividade: str, nome: str, tipo: str = "") -> dict:
	"""Cria um Local com o endereço da atividade e liga a atividade a ele."""
	permissoes.exigir_gerir(atividade)
	permissoes.exigir_editar_locais()
	dados = frappe.db.get_value(
		"Calendario",
		atividade,
		["endereco", "cidade", "uf", "place_id", "latitude", "longitude", "local_atividade"],
		as_dict=True,
	)
	if dados.local_atividade:
		return _falha(_("Esta atividade já está ligada a um local salvo."))
	if not cstr(dados.endereco).strip():
		return _falha(_("A atividade ainda não tem endereço."))
	doc = frappe.new_doc(DOCTYPE)
	_aplicar(doc, {"nome": nome, "tipo": tipo, "endereco": endereco_do_local(dados)})
	falha = _conferir_dados(doc)
	if falha:
		return falha
	# Acesso conferido acima (gere a atividade e pode editar locais).
	doc.insert(ignore_permissions=True)
	# Vínculo sem passar pelo save da atividade: o endereço é o mesmo, só ganha o local.
	frappe.db.set_value("Calendario", atividade, "local_atividade", doc.name)
	return {"ok": True, "name": doc.name, "url": url_do_local(doc.name)}
