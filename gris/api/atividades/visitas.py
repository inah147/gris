"""Visitas técnicas pelo celular: iniciar, gravar sozinho, fotos e concluir.

- **Rascunho único por local.** "Fazer visita técnica" retoma o rascunho que já existir; senão
  cria um, copiando as respostas da última visita concluída (sem fotos nem comentários).
- **Gravação automática** (`salvar_visita`) só dos campos do checklist, por ``db.set_value``:
  um ``save`` do documento inteiro regravaria a tabela de fotos com a cópia da memória e
  apagaria a foto enviada no meio. Conflito de ``modified`` volta como dado.
- **Fotos privadas.** Chegam pelo ``upload_file`` do design system (``method`` =
  `receber_foto`), viram ``File`` privado anexado à visita e linha em ``fotos`` gravada
  sozinha. O conteúdo sai só pelo proxy `foto`, a quem vê locais.
- **Concluída não muda.** O controller recusa; aqui, cada endpoint de escrita confere antes.

Quem vê e quem grava: `permissoes.pode_ver_locais` / `pode_editar_locais`. O coordenador não
tem papel nos DocTypes: as gravações usam ``ignore_permissions=True`` **depois** do ``exigir_*``.
"""

from __future__ import annotations

import io
import mimetypes

import frappe
from frappe import _
from frappe.utils import cint, cstr, get_datetime, now_datetime, today
from werkzeug.wrappers import Response

from gris.api.atividades import permissoes
from gris.api.atividades import visita_checklist as checklist
from gris.api.atividades.locais import DOCTYPE as DOCTYPE_LOCAL
from gris.api.atividades.locais import data_br, url_do_local

DOCTYPE = "Visita Tecnica"
FOTO = "Foto da Visita"
RASCUNHO, CONCLUIDA = "Rascunho", "Concluída"
LIMITE_FOTOS = 30
LADO_MAXIMO = 1600  # px: foto de celular (4000 px, 5 MB) cai para ~300 KB
CAMPOS_DE_LEITURA = (
	"name",
	"local",
	"data",
	"status",
	"responsavel_nome",
	"feita_por",
	"copiada_de",
	"concluida_em",
	"modified",
	*checklist.CAMPOS,
)


def url_da_visita(local: str, visita: str) -> str:
	return f"{url_do_local(local)}/visita?v={visita}"


def url_da_foto(linha: str) -> str:
	return f"/api/method/gris.api.atividades.visitas.foto?nome={linha}"


# ------------------------------------------------------------------ leitura


def _nomes_de_usuarios(usuarios: set[str]) -> dict[str, str]:
	if not usuarios:
		return {}
	return {
		u.name: u.full_name or u.name
		for u in frappe.get_all(
			"User", filters={"name": ["in", list(usuarios)]}, fields=["name", "full_name"]
		)
	}


def _fotos_por_visita(nomes: list[str]) -> dict[str, list[dict]]:
	if not nomes:
		return {}
	saida: dict[str, list[dict]] = {}
	for f in frappe.get_all(
		FOTO,
		filters={"parenttype": DOCTYPE, "parent": ["in", nomes], "parentfield": "fotos"},
		fields=["name", "parent", "legenda", "item", "idx"],
		order_by="idx asc",
	):
		saida.setdefault(f.parent, []).append(
			{"name": f.name, "legenda": f.legenda or "", "item": f.item or "", "url": url_da_foto(f.name)}
		)
	return saida


def serializar_visita(v: dict, fotos: list[dict], quem: str = "") -> dict:
	"""Visita no formato das páginas: respostas, situação de cada pergunta e fotos."""
	respostas = {campo: v.get(campo) for campo in checklist.CAMPOS}
	for campo, tipo in checklist.CAMPOS.items():
		if tipo == "numero":
			respostas[campo] = cint(respostas[campo])
		elif respostas[campo] is None:
			respostas[campo] = ""
	etapas = []
	for etapa in checklist.etapas_para_a_pagina():
		etapas.append(
			{
				"chave": etapa["chave"],
				"titulo": etapa["titulo"],
				"itens": [
					{
						"campo": p["campo"],
						"tipo": p["tipo"],
						"texto": p["curto"],
						"situacao": checklist.situacao_da_pergunta(p, v),
						"resposta": checklist.resposta_em_texto(p, v),
						"obs": cstr(v.get(p["obs_campo"])).strip() if p["obs_campo"] else "",
					}
					for p in etapa["perguntas"]
				],
			}
		)
	return {
		"name": v.get("name"),
		"local": v.get("local"),
		"data": str(v.get("data") or ""),
		"data_br": data_br(v.get("data")),
		"status": v.get("status") or RASCUNHO,
		"quem": quem,
		"copiada_de": v.get("copiada_de") or "",
		"respostas": respostas,
		"etapas": etapas,
		"pontos": checklist.pontos_de_atencao(v),
		"faltam": checklist.sem_resposta(v),
		"fotos": fotos,
		"modified": cstr(v.get("modified")),
		"url": url_da_visita(v.get("local"), v.get("name")),
	}


def _quem_fez(v: dict, usuarios: dict[str, str]) -> str:
	return cstr(v.get("responsavel_nome")).strip() or usuarios.get(v.get("feita_por") or "", "")


def historico_do_local(local: str) -> list[dict]:
	"""Todas as visitas do local, da mais nova para a mais antiga, com o que mudou."""
	linhas = frappe.get_all(
		DOCTYPE,
		filters={"local": local},
		fields=list(CAMPOS_DE_LEITURA),
		order_by="data desc, creation desc",
	)
	usuarios = _nomes_de_usuarios({v.feita_por for v in linhas if v.feita_por})
	fotos = _fotos_por_visita([v.name for v in linhas])
	concluidas = [v for v in linhas if v.status == CONCLUIDA]
	anterior = {
		v.name: (concluidas[i + 1] if i + 1 < len(concluidas) else None) for i, v in enumerate(concluidas)
	}
	saida = []
	for v in linhas:
		mudancas = checklist.diferencas(anterior.get(v.name), v) if v.status == CONCLUIDA else []
		saida.append(
			{
				"name": v.name,
				"data": str(v.data or ""),
				"data_br": data_br(v.data),
				"status": v.status,
				"quem": _quem_fez(v, usuarios),
				"fotos": len(fotos.get(v.name, [])),
				"pontos": len(checklist.pontos_de_atencao(v)),
				"mudancas": mudancas,
				"resumo_mudancas": checklist.resumo_das_diferencas(mudancas),
				"atual": bool(concluidas) and v.name == concluidas[0].name,
				"url": url_da_visita(local, v.name),
			}
		)
	return saida


ITEM_GERAL = "Geral"


def agrupar_fotos_por_item(fotos: list[dict]) -> list[dict]:
	"""Fotos em grupos pelo item do checklist, na ordem do checklist; sem item vai para Geral (no fim).

	``fotos`` já vem da visita mais nova para a mais antiga, e cada grupo mantém essa ordem.
	"""
	ordem = [i for i in checklist.ITENS_DE_FOTO if i != ITEM_GERAL] + [ITEM_GERAL]
	grupos: dict[str, list[dict]] = {}
	for f in fotos:
		item = f.get("item") if f.get("item") in ordem else ITEM_GERAL
		grupos.setdefault(item, []).append(f)
	return [
		{
			"item": item,
			"chave": f"item-{n}",
			"fotos": grupos[item],
			"da_ultima": sum(1 for f in grupos[item] if f.get("atual")),
		}
		for n, item in enumerate(ordem)
		if item in grupos
	]


def fotos_do_local(local: str) -> dict:
	"""Fotos de todas as visitas concluídas do local, agrupadas por item (aba Fotos)."""
	visitas = frappe.get_all(
		DOCTYPE,
		filters={"local": local, "status": CONCLUIDA},
		fields=["name", "data", "responsavel_nome", "feita_por"],
		order_by="data desc, creation desc",
	)
	if not visitas:
		return {"grupos": [], "total": 0, "da_ultima": 0, "visitas": 0}
	usuarios = _nomes_de_usuarios({v.feita_por for v in visitas if v.feita_por})
	por_visita = _fotos_por_visita([v.name for v in visitas])
	ultima = visitas[0].name
	fotos = []
	for v in visitas:
		for f in por_visita.get(v.name, []):
			fotos.append(
				{
					**f,
					"visita": v.name,
					"data_br": data_br(v.data),
					"quem": _quem_fez(v, usuarios),
					"atual": v.name == ultima,
				}
			)
	grupos = agrupar_fotos_por_item(fotos)
	return {
		"grupos": grupos,
		"total": len(fotos),
		"da_ultima": sum(1 for f in fotos if f["atual"]),
		"visitas": sum(1 for v in visitas if por_visita.get(v.name)),
	}


def ultima_concluida(local: str) -> dict | None:
	linhas = frappe.get_all(
		DOCTYPE,
		filters={"local": local, "status": CONCLUIDA},
		fields=list(CAMPOS_DE_LEITURA),
		order_by="data desc, creation desc",
		limit=1,
	)
	if not linhas:
		return None
	v = linhas[0]
	usuarios = _nomes_de_usuarios({v.feita_por} if v.feita_por else set())
	return serializar_visita(v, _fotos_por_visita([v.name]).get(v.name, []), _quem_fez(v, usuarios))


def _ler(name: str) -> dict:
	linhas = frappe.get_all(DOCTYPE, filters={"name": name}, fields=list(CAMPOS_DE_LEITURA))
	if not linhas:
		frappe.throw(_("Visita técnica não encontrada."), frappe.DoesNotExistError)
	return linhas[0]


def contexto_da_visita(local: str, visita: str) -> dict:
	permissoes.exigir_ver_locais()
	v = _ler(visita)
	if v.local != local:
		frappe.throw(_("Visita técnica não encontrada."), frappe.DoesNotExistError)
	nome_local = frappe.db.get_value(DOCTYPE_LOCAL, local, "nome")
	usuarios = _nomes_de_usuarios({v.feita_por} if v.feita_por else set())
	pode_editar = permissoes.pode_editar_locais() and v.status == RASCUNHO
	return {
		"visita": serializar_visita(v, _fotos_por_visita([v.name]).get(v.name, []), _quem_fez(v, usuarios)),
		"local": {"name": local, "nome": nome_local, "url": url_do_local(local)},
		"etapas": checklist.etapas_para_a_pagina(),
		"sinais": list(checklist.SINAIS),
		"operadoras": [{"campo": c, "nome": n} for c, n in checklist.OPERADORAS],
		"itens_de_foto": list(checklist.ITENS_DE_FOTO),
		"pode_editar": pode_editar,
		"limite_fotos": LIMITE_FOTOS,
	}


# ------------------------------------------------------------------ gravação


def _travar(name: str) -> dict:
	"""Lê a visita travando a linha: fotos, gravação e conclusão não se atropelam."""
	dados = frappe.db.get_value(
		DOCTYPE, name, ["name", "local", "status", "modified"], as_dict=True, for_update=True
	)
	if not dados:
		frappe.throw(_("Visita técnica não encontrada."), frappe.DoesNotExistError)
	return dados


def _concluida() -> dict:
	return {
		"ok": False,
		"codigo": "concluida",
		"mensagem": _("Esta visita já foi concluída e não pode mais ser editada."),
	}


def _conflito() -> dict:
	return {
		"ok": False,
		"conflito": True,
		"mensagem": _(
			"Esta visita foi alterada em outro aparelho. Recarregue para continuar de onde ela está."
		),
	}


def _mesma_versao(gravado, recebido) -> bool:
	return not recebido or get_datetime(gravado) == get_datetime(recebido)


@frappe.whitelist(methods=["POST"])
def iniciar_visita(local: str) -> dict:
	"""Retoma o rascunho do local ou cria uma visita nova com as respostas da última."""
	permissoes.exigir_editar_locais()
	if not frappe.db.exists(DOCTYPE_LOCAL, local):
		frappe.throw(_("Local não encontrado."), frappe.DoesNotExistError)
	# Trava o local: dois toques em "Fazer visita técnica" não criam dois rascunhos.
	frappe.db.get_value(DOCTYPE_LOCAL, local, "name", for_update=True)
	rascunho = frappe.db.get_value(DOCTYPE, {"local": local, "status": RASCUNHO}, "name")
	if rascunho:
		return {"ok": True, "visita": rascunho, "retomada": True, "url": url_da_visita(local, rascunho)}

	anterior = frappe.get_all(
		DOCTYPE,
		filters={"local": local, "status": CONCLUIDA},
		fields=["name", *checklist.CAMPOS_COPIADOS],
		order_by="data desc, creation desc",
		limit=1,
	)
	doc = frappe.new_doc(DOCTYPE)
	doc.update(checklist.copiar_respostas(anterior[0] if anterior else None))
	doc.update(
		{
			"local": local,
			"data": today(),
			"status": RASCUNHO,
			"responsavel": permissoes.associado_coordenador(),
			"feita_por": frappe.session.user,
			"copiada_de": anterior[0].name if anterior else None,
		}
	)
	# Acesso conferido em `exigir_editar_locais` (o coordenador não tem papel no DocType).
	doc.insert(ignore_permissions=True)
	return {"ok": True, "visita": doc.name, "retomada": False, "url": url_da_visita(local, doc.name)}


@frappe.whitelist(methods=["POST"])
def salvar_visita(name: str, campos: str | dict, modified: str | None = None) -> dict:
	"""Gravação automática dos campos do checklist. Campo fora do checklist é ignorado."""
	permissoes.exigir_editar_locais()
	atual = _travar(name)
	if atual.status != RASCUNHO:
		return _concluida()
	if not _mesma_versao(atual.modified, modified):
		return _conflito()
	campos = frappe.parse_json(campos) if isinstance(campos, str) else (campos or {})
	limpos = checklist.limpar_campos(campos if isinstance(campos, dict) else {})
	if limpos:
		# Só os campos: o save do documento regravaria as fotos (ver docstring do módulo).
		frappe.db.set_value(DOCTYPE, name, limpos)
	return {
		"ok": True,
		"modified": cstr(frappe.db.get_value(DOCTYPE, name, "modified")),
		"salvo_em": now_datetime().strftime("%H:%M"),
	}


@frappe.whitelist(methods=["POST"])
def concluir_visita(name: str, modified: str | None = None) -> dict:
	"""Fecha a visita: não muda mais, e a data vai para o local."""
	permissoes.exigir_editar_locais()
	atual = _travar(name)
	if atual.status != RASCUNHO:
		return _concluida()
	if not _mesma_versao(atual.modified, modified):
		return _conflito()
	doc = frappe.get_doc(DOCTYPE, name)
	doc.status = CONCLUIDA
	doc.concluida_em = now_datetime()
	doc.concluida_por = frappe.session.user
	# Acesso conferido em `exigir_editar_locais`. O on_update grava `ultima_visita` no local.
	doc.save(ignore_permissions=True)
	return {"ok": True, "url": f"{url_do_local(doc.local)}?aba=visita"}


def _reduzir(conteudo: bytes, nome: str) -> tuple[bytes, str]:
	"""Foto deitada do celular fica em pé, sai sem EXIF (GPS) e com no máximo 1600 px."""
	from PIL import Image, ImageOps

	try:
		imagem = Image.open(io.BytesIO(conteudo))
		imagem = ImageOps.exif_transpose(imagem)
		imagem.thumbnail((LADO_MAXIMO, LADO_MAXIMO))
		saida = io.BytesIO()
		if imagem.mode in ("RGBA", "LA", "P") and nome.lower().endswith(".png"):
			imagem.save(saida, "PNG", optimize=True)
			extensao = ".png"
		else:
			imagem.convert("RGB").save(saida, "JPEG", quality=82, optimize=True)
			extensao = ".jpg"
	except Exception:
		frappe.throw(_("Não foi possível ler esta imagem. Tire a foto de novo ou escolha outra."))
	base = (nome.rsplit(".", 1)[0] or "foto")[:80]
	return saida.getvalue(), f"{base}{extensao}"


@frappe.whitelist(methods=["POST"])
def receber_foto() -> dict:
	"""Destino do ``upload_file`` (``method``): a foto vira File privado e linha em ``fotos``.

	O ``upload_file`` com ``method`` não cria o File sozinho: o conteúdo chega em
	``frappe.local.uploaded_file``. Campos extras: ``visita``, ``legenda`` e ``item``.
	"""
	permissoes.exigir_editar_locais()
	form = frappe.form_dict
	visita = cstr(form.get("visita")).strip()
	atual = _travar(visita)
	if atual.status != RASCUNHO:
		frappe.throw(_("Esta visita já foi concluída e não recebe mais fotos."))
	conteudo = getattr(frappe.local, "uploaded_file", None)
	nome = cstr(getattr(frappe.local, "uploaded_filename", None) or "foto.jpg")
	tipo = mimetypes.guess_type(nome)[0] or ""
	if not conteudo or not tipo.startswith("image/"):
		frappe.throw(_("Envie uma foto (JPG, PNG ou WebP)."))
	if frappe.db.count(FOTO, {"parenttype": DOCTYPE, "parent": visita}) >= LIMITE_FOTOS:
		frappe.throw(_("Esta visita já tem {0} fotos, o máximo.").format(LIMITE_FOTOS))
	conteudo, nome = _reduzir(conteudo, nome)

	arquivo = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": nome,
			"content": conteudo,
			"is_private": 1,
			"attached_to_doctype": DOCTYPE,
			"attached_to_name": visita,
			"folder": "Home/Attachments",
		}
	)
	# Acesso conferido em `exigir_editar_locais`; o File é privado e só sai pelo proxy `foto`.
	arquivo.insert(ignore_permissions=True)

	item = cstr(form.get("item")).strip()
	doc = frappe.get_doc(DOCTYPE, visita)
	linha = doc.append(
		"fotos",
		{
			"arquivo": arquivo.file_url,
			"legenda": cstr(form.get("legenda")).strip()[:140],
			"item": item if item in checklist.ITENS_DE_FOTO else "",
		},
	)
	# Só a linha: o resto da visita fica como está (sem mexer no `modified` do autosave).
	linha.db_insert()
	return {
		"ok": True,
		"foto": {
			"name": linha.name,
			"legenda": linha.legenda,
			"item": linha.item,
			"url": url_da_foto(linha.name),
		},
	}


def _linha_da_foto(foto: str) -> dict:
	linha = frappe.db.get_value(FOTO, foto, ["name", "parent", "parenttype", "arquivo"], as_dict=True)
	if not linha or linha.parenttype != DOCTYPE:
		frappe.throw(_("Foto não encontrada."), frappe.DoesNotExistError)
	return linha


@frappe.whitelist(methods=["POST"])
def atualizar_foto(foto: str, legenda: str = "", item: str = "") -> dict:
	permissoes.exigir_editar_locais()
	linha = _linha_da_foto(foto)
	if _travar(linha.parent).status != RASCUNHO:
		return _concluida()
	item = cstr(item).strip()
	frappe.db.set_value(
		FOTO,
		foto,
		{"legenda": cstr(legenda).strip()[:140], "item": item if item in checklist.ITENS_DE_FOTO else ""},
		update_modified=False,
	)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def remover_foto(foto: str) -> dict:
	permissoes.exigir_editar_locais()
	linha = _linha_da_foto(foto)
	if _travar(linha.parent).status != RASCUNHO:
		return _concluida()
	frappe.db.delete(FOTO, {"name": foto})
	for arquivo in frappe.get_all(
		"File",
		filters={"file_url": linha.arquivo, "attached_to_doctype": DOCTYPE, "attached_to_name": linha.parent},
		pluck="name",
	):
		# Arquivo da própria visita, sem uso em outro lugar.
		frappe.delete_doc("File", arquivo, ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist(methods=["GET"])
def foto(nome: str) -> Response:
	"""Conteúdo de uma foto de visita (File privado), só para quem vê locais."""
	permissoes.exigir_ver_locais()
	linha = _linha_da_foto(nome)
	arquivo = frappe.get_all(
		"File",
		filters={"file_url": linha.arquivo, "attached_to_doctype": DOCTYPE, "attached_to_name": linha.parent},
		pluck="name",
		limit=1,
	)
	if not arquivo:
		frappe.throw(_("Foto não encontrada."), frappe.DoesNotExistError)
	doc = frappe.get_doc("File", arquivo[0])
	conteudo = doc.get_content()
	tipo = mimetypes.guess_type(doc.file_name or "")[0] or "application/octet-stream"
	if not tipo.startswith("image/"):
		frappe.throw(_("Foto não encontrada."), frappe.DoesNotExistError)
	return Response(
		conteudo,
		mimetype=tipo,
		headers={
			"Cache-Control": "private, max-age=86400",
			"Content-Disposition": "inline",
			"X-Content-Type-Options": "nosniff",
		},
	)
