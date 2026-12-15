"""Rascunho, estado da tela e ciclo de vida do ofício.

Situações: Rascunho → (Em revisão, se a configuração exigir) → Emitido → Enviado;
Cancelado a partir de qualquer uma. Só Rascunho e Em revisão mudam de texto.

Emitir: confere as pendências (destinatário, assunto, texto, signatário, nada de
``[completar…]``), reserva o número, congela o documento final em ``documento_emitido``
(textos, dados da UEL e signatários da época) e gera o PDF. Daí em diante a folha e o PDF
saem só do congelado: mudar o modelo, a atividade ou as configurações não muda o emitido.
Para mudar, duplica-se (novo rascunho, sem número).
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import cint, cstr, escape_html, format_datetime, get_datetime, getdate, now_datetime, today

from gris.api.oficios import atividade as fatos_da_atividade
from gris.api.oficios import composicao, documento, numeracao, permissoes, redacao
from gris.api.oficios.destinatario import OPCOES_DE_TRATAMENTO
from gris.api.oficios.modelos import APRESENTACOES, GENERICO, POR_CHAVE, catalogo, obter

DOCTYPE = "Oficio"
CONFIG = "Configuracoes de Oficios"
ROTA = "/administracao/oficios"

RASCUNHO, REVISAO, EMITIDO, ENVIADO, CANCELADO = "Rascunho", "Em revisão", "Emitido", "Enviado", "Cancelado"
SITUACOES = (RASCUNHO, REVISAO, EMITIDO, ENVIADO, CANCELADO)
EDITAVEIS = (RASCUNHO, REVISAO)
CONGELADOS = (EMITIDO, ENVIADO, CANCELADO)

PARTES_PERSONALIZAVEIS = ("assunto", "enderecamento", "saudacao", "encerramento")
CAMPOS_DO_DESTINATARIO = {
	"nome": "destinatario_nome",
	"entidade": "destinatario_entidade",
	"cargo": "destinatario_cargo",
	"setor": "destinatario_setor",
	"tratamento": "tratamento",
	"email": "destinatario_email",
	"endereco": "destinatario_endereco",
}
# Ações da folha sobre o texto (`aplicar_acao_no_texto`).
EDITAR, RESTAURAR, GERAR_DE_NOVO = "editar", "restaurar", "gerar_de_novo"
ACOES_NO_TEXTO = (EDITAR, RESTAURAR, GERAR_DE_NOVO)
LIMITE_SIGNATARIOS = 6
LIMITE_ANEXO = 10 * 1024 * 1024
EXTENSOES_DE_ANEXO = frozenset(
	{"pdf", "png", "jpg", "jpeg", "webp", "doc", "docx", "odt", "xls", "xlsx", "ods", "txt"}
)


# ------------------------------------------------------------------ leitura


def configuracao() -> dict:
	return frappe.db.get_singles_dict(CONFIG) or {}


def _json(valor, padrao):
	if not valor:
		return padrao
	if isinstance(valor, str):
		try:
			return json.loads(valor)
		except ValueError:
			return padrao
	return valor


def _titulo_da_atividade(nome: str | None) -> str:
	return cstr(frappe.db.get_value("Calendario", nome, "atividade")) if nome else ""


# ------------------------------------------------------------------ signatários


def cargos_dos_associados(associados: list[str]) -> dict[str, str]:
	"""Função em vigor de cada associado, preferindo a de diretoria. Uma consulta por tabela."""
	from gris.utils.diretoria import funcoes_da_diretoria

	if not associados:
		return {}
	hoje = getdate()
	linhas = frappe.get_all(
		"Funcao do Associado",
		filters={
			"parenttype": "Associado",
			"parentfield": "funcoes_internas",
			"parent": ["in", associados],
		},
		fields=["parent", "funcao", "data_inicio", "data_fim"],
	)
	diretoria = funcoes_da_diretoria()
	melhor: dict[str, tuple] = {}
	for linha in linhas:
		if linha.data_inicio and getdate(linha.data_inicio) > hoje:
			continue
		if linha.data_fim and getdate(linha.data_fim) < hoje:
			continue
		chave = (
			linha.funcao in diretoria,
			getdate(linha.data_inicio) if linha.data_inicio else getdate("1900-01-01"),
		)
		if linha.parent not in melhor or chave > melhor[linha.parent][0]:
			melhor[linha.parent] = (chave, linha.funcao)
	return {k: v[1] for k, v in melhor.items()}


def opcoes_de_signatarios() -> list[dict]:
	"""Associados ativos que não são beneficiários, com o cargo em vigor."""
	from gris.api.atividades.participantes import CATEGORIA_BENEFICIARIO

	associados = frappe.get_all(
		"Associado",
		filters={"status_no_grupo": "Ativo", "categoria": ["!=", CATEGORIA_BENEFICIARIO]},
		fields=["name", "nome_completo"],
		order_by="nome_completo asc",
	)
	cargos = cargos_dos_associados([a.name for a in associados])
	return [
		{"associado": a.name, "nome": cstr(a.nome_completo).strip(), "cargo": cargos.get(a.name, "")}
		for a in associados
		if cstr(a.nome_completo).strip()
	]


def signatarios_padrao() -> list[dict]:
	linhas = frappe.get_all(
		"Signatario do Oficio",
		filters={"parenttype": CONFIG, "parent": CONFIG, "parentfield": "signatarios_padrao"},
		fields=["associado", "nome", "cargo"],
		order_by="idx asc",
	)
	if linhas:
		return [{"associado": x.associado or "", "nome": x.nome, "cargo": x.cargo or ""} for x in linhas]
	from gris.api.assembleias.pessoas import ocupante_atual
	from gris.utils.diretoria import funcao_do_presidente

	funcao = funcao_do_presidente()
	nome = ocupante_atual(funcao)
	return [{"associado": "", "nome": nome, "cargo": funcao}] if nome else []


def _normalizar_signatarios(lista) -> list[dict]:
	if not isinstance(lista, list):
		return []
	saida = []
	associados = [cstr(s.get("associado")) for s in lista if isinstance(s, dict) and s.get("associado")]
	existentes = set(frappe.get_all("Associado", filters={"name": ["in", associados or [""]]}, pluck="name"))
	for s in lista[:LIMITE_SIGNATARIOS]:
		if not isinstance(s, dict):
			continue
		associado = cstr(s.get("associado")).strip()
		nome = redacao.linha(s.get("nome"))[:140]
		if not nome:
			continue
		saida.append(
			{
				"associado": associado if associado in existentes else "",
				"nome": nome,
				"cargo": redacao.linha(s.get("cargo"))[:140],
			}
		)
	return saida


# ------------------------------------------------------------------ rascunho


def rascunho_vazio(modelo: str | None = None) -> dict:
	m = obter(modelo)
	return {
		"modelo": m.chave,
		"modo": composicao.ORIENTADO,
		"atividade": "",
		"apresentacao": m.apresentacao,
		"destinatario": {k: "" for k in CAMPOS_DO_DESTINATARIO},
		**{p: "" for p in PARTES_PERSONALIZAVEIS},
		**{f"{p}_personalizado": 0 for p in PARTES_PERSONALIZAVEIS},
		"campos": {},
		"informacoes_adicionais": "",
		"corpo": "",
		"signatarios": signatarios_padrao(),
	}


def rascunho_do_doc(doc) -> dict:
	return {
		"modelo": obter(doc.modelo).chave,
		"modo": doc.modo or composicao.ORIENTADO,
		"atividade": doc.atividade or "",
		"apresentacao": doc.apresentacao or obter(doc.modelo).apresentacao,
		"destinatario": {k: cstr(doc.get(campo)) for k, campo in CAMPOS_DO_DESTINATARIO.items()},
		**{p: cstr(doc.get(p)) for p in PARTES_PERSONALIZAVEIS},
		**{f"{p}_personalizado": cint(doc.get(f"{p}_personalizado")) for p in PARTES_PERSONALIZAVEIS},
		"campos": _json(doc.campos, {}),
		"informacoes_adicionais": cstr(doc.informacoes_adicionais),
		"corpo": cstr(doc.corpo),
		"signatarios": [
			{"associado": s.associado or "", "nome": s.nome, "cargo": s.cargo or ""} for s in doc.signatarios
		],
	}


def normalizar(dados: dict, base: dict) -> dict:
	"""O rascunho da tela por cima do `base`, com cada valor limpo e validado."""
	r = {**base, "destinatario": dict(base.get("destinatario") or {})}
	if "modelo" in dados:
		chave = cstr(dados.get("modelo")).strip()
		if chave not in POR_CHAVE:
			frappe.throw(_("Escolha um modelo de ofício."))
		r["modelo"] = chave
	if "modo" in dados:
		r["modo"] = composicao.LIVRE if dados.get("modo") == composicao.LIVRE else composicao.ORIENTADO
	if "atividade" in dados:
		r["atividade"] = cstr(dados.get("atividade")).strip()
	if "apresentacao" in dados:
		r["apresentacao"] = (
			dados.get("apresentacao")
			if dados.get("apresentacao") in APRESENTACOES
			else obter(r["modelo"]).apresentacao
		)
	if isinstance(dados.get("destinatario"), dict):
		for chave in CAMPOS_DO_DESTINATARIO:
			if chave in dados["destinatario"]:
				valor = dados["destinatario"][chave]
				r["destinatario"][chave] = (
					cstr(valor).strip()[:500] if chave == "endereco" else redacao.linha(valor)[:140]
				)
		if r["destinatario"].get("tratamento") not in OPCOES_DE_TRATAMENTO:
			r["destinatario"]["tratamento"] = ""
	for parte in PARTES_PERSONALIZAVEIS:
		if f"{parte}_personalizado" in dados:
			r[f"{parte}_personalizado"] = 1 if dados.get(f"{parte}_personalizado") else 0
		if parte in dados:
			valor = cstr(dados.get(parte)).replace("\r\n", "\n").strip()
			r[parte] = valor[:1000] if parte == "enderecamento" else redacao.linha(valor)[:300]
	if isinstance(dados.get("campos"), dict):
		r["campos"] = composicao.limpar_digitados(obter(r["modelo"]), dados["campos"])
	if "informacoes_adicionais" in dados:
		r["informacoes_adicionais"] = cstr(dados.get("informacoes_adicionais")).strip()[
			: composicao.LIMITE_TEXTO
		]
	if "corpo" in dados:
		r["corpo"] = composicao.markdown_do_editor(dados.get("corpo"))
	if "signatarios" in dados:
		r["signatarios"] = _normalizar_signatarios(dados.get("signatarios"))
	return r


def _exigir_atividade_valida(nome: str) -> None:
	if not nome:
		return
	linha = frappe.db.get_value("Calendario", nome, ["name", "sem_atividade"], as_dict=True)
	if not linha or cint(linha.sem_atividade):
		frappe.throw(_("Escolha uma atividade do calendário."), frappe.ValidationError)


def compor(rascunho: dict, data=None) -> dict:
	"""O documento (todas as partes finais) para o rascunho."""
	uel = documento.dados_da_uel()
	fatos = fatos_da_atividade.fatos(rascunho["atividade"], uel) if rascunho.get("atividade") else None
	doc = composicao.compor(rascunho, fatos, uel, configuracao(), data=data)
	doc["uel"] = uel
	doc["fatos"] = fatos
	return doc


# ------------------------------------------------------------------ estado da tela


def _anexos(oficio: str | None) -> list[dict]:
	if not oficio:
		return []
	return [
		{
			"name": f.name,
			"nome": f.file_name,
			"baixar": f"/api/method/gris.api.oficios.api.baixar_anexo?oficio={oficio}&arquivo={f.name}",
		}
		for f in frappe.get_all(
			"File",
			filters={
				"attached_to_doctype": DOCTYPE,
				"attached_to_name": oficio,
				"attached_to_field": ["!=", "pdf"],
			},
			fields=["name", "file_name"],
			order_by="creation asc",
		)
	]


def _folha_do_documento(doc: dict, numero: str = "", anexos=None) -> str:
	return documento.html_da_folha(
		{
			"numero": numero,
			"local_data": doc["local_data"],
			"enderecamento": doc["enderecamento"],
			"assunto": doc["assunto"],
			"saudacao": doc["saudacao"],
			"corpo": doc["corpo"],
			"encerramento": doc["encerramento"],
			"signatarios": doc["signatarios"],
			"anexos": [a["nome"] for a in anexos or []],
		},
		uel=doc["uel"],
	)


def _acoes(doc, status: str) -> dict:
	revisao = cint(configuracao().get("exigir_revisao"))
	user = frappe.session.user
	return {
		"salvar": status in EDITAVEIS,
		"pedir_revisao": revisao and status == RASCUNHO,
		"voltar_ao_rascunho": status == REVISAO,
		"emitir": status in EDITAVEIS
		and (not revisao or (status == REVISAO and (not doc or doc.elaborado_por != user))),
		"marcar_enviado": status == EMITIDO,
		"cancelar": bool(doc) and status != CANCELADO,
		"excluir": bool(doc) and status == RASCUNHO and not doc.numero,
		"duplicar": bool(doc),
		"pdf": status in CONGELADOS and bool(doc and doc.numero),
		"anexar": bool(doc) and status in EDITAVEIS,
	}


def estado(doc, rascunho: dict | None = None) -> dict:
	"""Tudo o que a tela precisa: campos, partes, pendências, folha e ações."""
	status = doc.status if doc else RASCUNHO
	anexos = _anexos(doc.name if doc else None)
	base = {
		"oficio": doc.name if doc else None,
		"status": status,
		"url": f"{ROTA}/{doc.name}" if doc else "",
		"anexos": anexos,
		"acoes": _acoes(doc, status),
		"google_doc_url": (doc.google_doc_url if doc else "") or "",
		"baixar": f"/api/method/gris.api.oficios.api.baixar_pdf?oficio={doc.name}" if doc else "",
	}
	if doc and status in CONGELADOS and doc.documento_emitido:
		congelado = _json(doc.documento_emitido, {})
		return {
			**base,
			"congelado": True,
			"numero": doc.numero,
			"titulo": f"Ofício nº {doc.numero}",
			"assunto": congelado.get("assunto", ""),
			"modelo": {"titulo": congelado.get("modelo", "")},
			"atividade": {"name": doc.atividade or "", "titulo": _titulo_da_atividade(doc.atividade)},
			"destinatario": {
				"nome": cstr(doc.destinatario_nome),
				"detalhe": " · ".join(
					x for x in (cstr(doc.destinatario_cargo), cstr(doc.destinatario_entidade)) if x
				),
			},
			"emitido": {
				"elaborado_em": format_datetime(doc.creation, "dd/MM/yyyy 'às' HH:mm"),
				"elaborado_por": _nome_do_usuario(doc.elaborado_por),
				"em": format_datetime(doc.emitido_em, "dd/MM/yyyy 'às' HH:mm") if doc.emitido_em else "",
				"por": _nome_do_usuario(doc.emitido_por),
				"enviado_em": format_datetime(doc.enviado_em, "dd/MM/yyyy") if doc.enviado_em else "",
				"cancelado_em": format_datetime(doc.cancelado_em, "dd/MM/yyyy") if doc.cancelado_em else "",
				"motivo": cstr(doc.motivo_cancelamento),
			},
			"folha": documento.html_da_folha(congelado),
		}
	rascunho = rascunho or (rascunho_do_doc(doc) if doc else rascunho_vazio())
	montado = compor(rascunho)
	modelo = montado["modelo"]
	fatos = montado["fatos"]
	return {
		**base,
		"congelado": False,
		"numero": doc.numero if doc and doc.numero else "",
		"proximo_numero": numeracao.proximo_numero(),
		"titulo": "Novo ofício" if not doc else (montado["assunto"] or "Ofício sem assunto"),
		"rascunho": rascunho,
		"modelo": modelo.para_tela(),
		"generico": modelo.chave == GENERICO,
		"campos": montado["campos"],
		"destinatario": {
			"tipo": montado["destinatario"].tipo if montado["destinatario"].preenchido else "",
			"descricao": montado["destinatario"].descricao,
		},
		"sugeridos": montado["sugeridos"],
		"partes": {p: montado[p] for p in PARTES_PERSONALIZAVEIS},
		"corpo": montado["corpo"],
		"corpo_sugerido": montado["corpo_sugerido"],
		"corpo_editado": montado["corpo_editado"],
		"apresentacao": montado["apresentacao"],
		"atividade": {
			"name": rascunho.get("atividade") or "",
			"titulo": fatos["atividade"] if fatos else "",
			"contagem": fatos_da_atividade.texto_da_contagem(fatos["fonte_da_contagem"]) if fatos else "",
		},
		"pendencias": composicao.pendencias(montado),
		"folha": _folha_do_documento(montado, doc.numero if doc else "", anexos),
	}


def _nome_do_usuario(user: str | None) -> str:
	if not user:
		return ""
	return cstr(frappe.db.get_value("User", user, "full_name") or user)


# ------------------------------------------------------------------ gravação


def carregar(oficio: str, para_atualizar: bool = False):
	if not oficio or not frappe.db.exists(DOCTYPE, oficio):
		frappe.throw(_("Ofício não encontrado."), frappe.DoesNotExistError)
	doc = frappe.get_doc(DOCTYPE, oficio, for_update=para_atualizar)
	permissoes.exigir_mexer(doc.atividade)
	return doc


def _sem_encerramento_proprio(rascunho: dict) -> dict:
	return {**rascunho, "encerramento": "", "encerramento_personalizado": 0}


def aplicar_acao_no_texto(acao: str | None, rascunho: dict, base: dict) -> dict:
	"""As ações da folha sobre o texto. Valem no servidor, não só na tela:

	- ``editar``: passa para o modo Livre com o texto que o modelo sugere agora (um ofício
	  que já está livre fica como está);
	- ``restaurar``: continua livre, mas o corpo e o encerramento voltam ao sugerido;
	- ``gerar_de_novo``: volta ao modo Orientado, em que o corpo acompanha o formulário.

	Sem ação, um rascunho que chega livre e sem corpo recebe o sugerido: nunca fica em branco
	por ter mudado de modo.
	"""
	if acao and acao not in ACOES_NO_TEXTO:
		frappe.throw(_("Ação desconhecida no texto do ofício."))
	if acao == GERAR_DE_NOVO:
		return _sem_encerramento_proprio({**rascunho, "modo": composicao.ORIENTADO, "corpo": ""})
	if acao == EDITAR and base.get("modo") == composicao.LIVRE and rascunho["corpo"]:
		return {**rascunho, "modo": composicao.LIVRE}
	if acao in (EDITAR, RESTAURAR) or (rascunho["modo"] == composicao.LIVRE and not rascunho["corpo"]):
		sugerido = compor({**rascunho, "modo": composicao.ORIENTADO})["corpo_sugerido"]
		rascunho = {**rascunho, "modo": composicao.LIVRE, "corpo": sugerido}
		return _sem_encerramento_proprio(rascunho) if acao == RESTAURAR else rascunho
	return rascunho


def preparar(dados: dict, doc=None) -> tuple:
	"""(doc ou None, rascunho) com permissão conferida para o que está e o que vai ficar.

	Quem grava passa o `doc` já travado (`for_update`): o rascunho sai por cima do que está
	no banco naquele instante, não de uma leitura anterior à trava.
	"""
	if doc is None and dados.get("oficio"):
		doc = carregar(dados["oficio"], para_atualizar=False)
	base = rascunho_do_doc(doc) if doc else rascunho_vazio(dados.get("modelo"))
	rascunho = normalizar(dados, base)
	_exigir_atividade_valida(rascunho["atividade"])
	permissoes.exigir_mexer(rascunho["atividade"] or None)
	rascunho = aplicar_acao_no_texto(cstr(dados.get("acao")).strip() or None, rascunho, base)
	return doc, rascunho


def _aplicar(doc, rascunho: dict, montado: dict) -> None:
	doc.modelo = rascunho["modelo"]
	doc.modo = rascunho["modo"]
	doc.atividade = rascunho["atividade"] or None
	doc.apresentacao = montado["apresentacao"]
	for chave, campo in CAMPOS_DO_DESTINATARIO.items():
		doc.set(campo, rascunho["destinatario"].get(chave) or "")
	for parte in PARTES_PERSONALIZAVEIS:
		doc.set(f"{parte}_personalizado", rascunho[f"{parte}_personalizado"])
		doc.set(parte, montado[parte])
	doc.campos = json.dumps(rascunho["campos"], ensure_ascii=False)
	doc.informacoes_adicionais = rascunho["informacoes_adicionais"]
	doc.corpo = montado["corpo"]
	doc.corpo_sugerido = montado["corpo_sugerido"]
	doc.set("signatarios", [])
	for s in rascunho["signatarios"]:
		doc.append(
			"signatarios", {"associado": s["associado"] or None, "nome": s["nome"], "cargo": s["cargo"]}
		)


def salvar(dados: dict):
	"""Cria ou atualiza o rascunho. Devolve o doc gravado."""
	travado = carregar(dados["oficio"], para_atualizar=True) if dados.get("oficio") else None
	if travado and travado.status not in EDITAVEIS:
		frappe.throw(_("Ofício {0} não muda mais: duplique para criar outro.").format(travado.status.lower()))
	doc, rascunho = preparar(dados, doc=travado)
	if not doc:
		doc = frappe.new_doc(DOCTYPE)
		doc.status = RASCUNHO
		doc.elaborado_por = frappe.session.user
	_aplicar(doc, rascunho, compor(rascunho))
	# Coordenador sem papel no DocType: `preparar` já passou por `permissoes.exigir_mexer`.
	doc.save(ignore_permissions=True)
	return doc


def _mudar(doc, **valores) -> None:
	doc.update(valores)
	doc.flags.transicao = True
	doc.save(ignore_permissions=True)


def pedir_revisao(dados: dict):
	doc = salvar(dados)
	if doc.status == RASCUNHO:
		_mudar(doc, status=REVISAO, revisao_pedida_por=frappe.session.user)
	return doc


def voltar_ao_rascunho(oficio: str):
	doc = carregar(oficio, para_atualizar=True)
	if doc.status != REVISAO:
		frappe.throw(_("Só um ofício em revisão volta para rascunho."))
	_mudar(doc, status=RASCUNHO)
	return doc


def emitir(dados: dict):
	"""Grava, confere, numera, congela e gera o PDF."""
	doc = salvar(dados)
	revisao = cint(configuracao().get("exigir_revisao"))
	if revisao and doc.status != REVISAO:
		frappe.throw(_("Peça a revisão antes de emitir: a configuração dos ofícios exige."))
	if revisao and doc.elaborado_por == frappe.session.user:
		frappe.throw(_("Com revisão exigida, quem elaborou o ofício não o emite. Peça a outra pessoa."))
	rascunho = rascunho_do_doc(doc)
	hoje = today()
	montado = compor(rascunho, data=hoje)
	faltas = composicao.pendencias(montado)
	if faltas:
		frappe.throw("<br>".join(escape_html(f) for f in faltas), title=_("Falta pouco para emitir"))
	numero = numeracao.reservar_numero(doc.name)
	anexos = [a["nome"] for a in _anexos(doc.name)]
	congelado = {
		"numero": numero,
		"local_data": montado["local_data"],
		"enderecamento": montado["enderecamento"],
		"assunto": montado["assunto"],
		"saudacao": montado["saudacao"],
		"corpo": montado["corpo"],
		"encerramento": montado["encerramento"],
		"signatarios": [{"nome": s["nome"], "cargo": s["cargo"]} for s in montado["signatarios"]],
		"anexos": anexos,
		"uel": montado["uel"],
		"modelo": montado["modelo"].titulo,
		"apresentacao": montado["apresentacao"],
	}
	doc.reload()
	_mudar(
		doc,
		status=EMITIDO,
		emitido_por=frappe.session.user,
		emitido_em=now_datetime(),
		documento_emitido=json.dumps(congelado, ensure_ascii=False),
	)
	# Commit explícito: solta o bloqueio do contador antes do PDF, que demora. O número
	# fica com o ofício mesmo se o PDF falhar (o download gera de novo do congelado).
	frappe.db.commit()  # nosemgrep
	try:
		documento.guardar_pdf(doc.name, congelado, documento.gerar_pdf(congelado))
	except Exception:
		frappe.log_error(frappe.get_traceback(), f"PDF do ofício {doc.name}")
	doc.reload()
	return doc


def marcar_enviado(oficio: str):
	doc = carregar(oficio, para_atualizar=True)
	if doc.status != EMITIDO:
		frappe.throw(_("Só um ofício emitido pode ser marcado como enviado."))
	_mudar(doc, status=ENVIADO, enviado_em=now_datetime())
	return doc


def cancelar(oficio: str, motivo: str = ""):
	doc = carregar(oficio, para_atualizar=True)
	if doc.status == CANCELADO:
		return doc
	motivo = cstr(motivo).strip()[:500]
	if doc.numero and not motivo:
		frappe.throw(_("Escreva o motivo do cancelamento: o ofício já tem número."))
	_mudar(
		doc,
		status=CANCELADO,
		cancelado_por=frappe.session.user,
		cancelado_em=now_datetime(),
		motivo_cancelamento=motivo,
	)
	return doc


def excluir(oficio: str) -> None:
	doc = carregar(oficio, para_atualizar=True)
	if doc.status != RASCUNHO or doc.numero:
		frappe.throw(_("Só rascunho sem número é excluído. Os outros são cancelados."))
	for arquivo in frappe.get_all(
		"File", filters={"attached_to_doctype": DOCTYPE, "attached_to_name": doc.name}, pluck="name"
	):
		frappe.delete_doc("File", arquivo, ignore_permissions=True, force=True)
	frappe.delete_doc(DOCTYPE, doc.name, ignore_permissions=True, force=True)


def duplicar(oficio: str):
	"""Novo rascunho com o mesmo conteúdo, sem número, situação, PDF nem congelado."""
	origem = carregar(oficio)
	rascunho = rascunho_do_doc(origem)
	if rascunho["atividade"] and not frappe.db.exists("Calendario", rascunho["atividade"]):
		rascunho["atividade"] = ""
	permissoes.exigir_mexer(rascunho["atividade"] or None)
	doc = frappe.new_doc(DOCTYPE)
	doc.status = RASCUNHO
	doc.elaborado_por = frappe.session.user
	_aplicar(doc, rascunho, compor(rascunho))
	doc.save(ignore_permissions=True)
	return doc


# ------------------------------------------------------------------ anexos


def anexar(oficio: str, nome: str, conteudo: bytes):
	doc = carregar(oficio, para_atualizar=True)
	if doc.status not in EDITAVEIS:
		frappe.throw(_("Anexos entram até a emissão."))
	nome = cstr(nome).strip().replace("/", "-")[:140]
	extensao = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
	if extensao not in EXTENSOES_DE_ANEXO:
		frappe.throw(_("Anexe PDF, imagem, documento de texto ou planilha."))
	if not conteudo or len(conteudo) > LIMITE_ANEXO:
		frappe.throw(_("O anexo precisa ter até 10 MB."))
	arquivo = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": nome,
			"attached_to_doctype": DOCTYPE,
			"attached_to_name": doc.name,
			"attached_to_field": "anexos",
			"is_private": 1,
			"content": conteudo,
		}
	)
	# O acesso é conferido em `carregar` (permissões dos ofícios), não pelo DocType File.
	arquivo.save(ignore_permissions=True)
	return doc


def _arquivo_do_oficio(oficio: str, arquivo: str):
	linha = frappe.db.get_value(
		"File",
		{"name": arquivo, "attached_to_doctype": DOCTYPE, "attached_to_name": oficio},
		["name", "attached_to_field"],
		as_dict=True,
	)
	if not linha:
		frappe.throw(_("Anexo não encontrado."), frappe.DoesNotExistError)
	return linha


def remover_anexo(oficio: str, arquivo: str):
	doc = carregar(oficio, para_atualizar=True)
	if doc.status not in EDITAVEIS:
		frappe.throw(_("Os anexos de um ofício emitido não mudam."))
	linha = _arquivo_do_oficio(oficio, arquivo)
	if linha.attached_to_field == "pdf":
		frappe.throw(_("Anexo não encontrado."), frappe.DoesNotExistError)
	frappe.delete_doc("File", linha.name, ignore_permissions=True, force=True)
	return doc


def conteudo_do_anexo(oficio: str, arquivo: str) -> tuple[str, bytes]:
	carregar(oficio)
	linha = _arquivo_do_oficio(oficio, arquivo)
	arquivo_doc = frappe.get_doc("File", linha.name)
	return arquivo_doc.file_name, arquivo_doc.get_content()


def pdf_do_oficio(oficio: str) -> tuple[str, bytes]:
	doc = carregar(oficio)
	if doc.status not in CONGELADOS or not doc.numero or not doc.documento_emitido:
		frappe.throw(_("O PDF existe depois da emissão."), frappe.DoesNotExistError)
	congelado = _json(doc.documento_emitido, {})
	conteudo = None
	if doc.pdf:
		arquivo = frappe.db.get_value(
			"File", {"file_url": doc.pdf, "attached_to_doctype": DOCTYPE, "attached_to_name": doc.name}
		)
		if arquivo:
			conteudo = frappe.get_doc("File", arquivo).get_content()
	return documento.nome_do_pdf(congelado), conteudo or documento.gerar_pdf(congelado)


# ------------------------------------------------------------------ listas


def _quando_curto(valor) -> str:
	return format_datetime(get_datetime(valor), "dd/MM/yyyy") if valor else ""


def listar(atividade: str | None = None, status: str | None = None, user: str | None = None) -> dict:
	"""Ofícios que a pessoa pode abrir (até 500), com contagem por situação. Três consultas."""
	filtros = permissoes.filtro_da_lista(user)
	if atividade:
		if permissoes.pode_mexer(atividade, user):
			filtros["atividade"] = atividade
		else:
			atividade = None
	linhas = frappe.get_all(
		DOCTYPE,
		filters=filtros,
		fields=[
			"name",
			"status",
			"numero",
			"assunto",
			"modelo",
			"atividade",
			"destinatario_nome",
			"destinatario_entidade",
			"modified",
			"emitido_em",
			"pdf",
		],
		order_by="modified desc",
		limit=500,
	)
	contagem = {s: 0 for s in SITUACOES}
	for x in linhas:
		contagem[x.status or RASCUNHO] = contagem.get(x.status or RASCUNHO, 0) + 1
	if status in SITUACOES:
		linhas = [x for x in linhas if (x.status or RASCUNHO) == status]
	titulos = {
		c.name: c.atividade
		for c in frappe.get_all(
			"Calendario",
			filters={"name": ["in", sorted({x.atividade for x in linhas if x.atividade}) or [""]]},
			fields=["name", "atividade"],
		)
	}
	oficios = [
		{
			"name": x.name,
			"status": x.status or RASCUNHO,
			"numero": x.numero or "",
			"assunto": x.assunto or "Ofício sem assunto",
			"modelo": obter(x.modelo).titulo,
			"destinatario": " · ".join(p for p in (x.destinatario_nome, x.destinatario_entidade) if p),
			"atividade": titulos.get(x.atividade, "") if x.atividade else "",
			"atualizado": _quando_curto(x.modified),
			"url": f"{ROTA}/{x.name}",
			"tem_pdf": bool(x.pdf),
			"baixar": f"/api/method/gris.api.oficios.api.baixar_pdf?oficio={x.name}",
		}
		for x in linhas
	]
	return {
		"oficios": oficios,
		"contagem": contagem,
		"total": sum(contagem.values()),
		"atividade": atividade,
		"titulo_atividade": _titulo_da_atividade(atividade),
		"status": status if status in SITUACOES else "",
	}


def quantos_da_atividade(nome: str) -> dict:
	"""Emitidos e rascunhos da atividade (para o cartão Preparação)."""
	linhas = frappe.get_all(
		DOCTYPE,
		filters={"atividade": nome, "status": ["!=", CANCELADO]},
		fields=["status", "count(name) as n"],
		group_by="status",
	)
	por = {x.status: cint(x.n) for x in linhas}
	return {
		"emitidos": por.get(EMITIDO, 0) + por.get(ENVIADO, 0),
		"rascunhos": por.get(RASCUNHO, 0) + por.get(REVISAO, 0),
	}


def situacao_para_preparacao(quantos: dict | int) -> dict:
	if isinstance(quantos, int):
		quantos = {"emitidos": quantos, "rascunhos": 0}
	emitidos, rascunhos = quantos.get("emitidos", 0), quantos.get("rascunhos", 0)
	if emitidos:
		texto = "1 emitido" if emitidos == 1 else f"{emitidos} emitidos"
		if rascunhos:
			texto += f" · {rascunhos} em rascunho"
		return {"estado": "ok", "texto": texto}
	if rascunhos:
		return {"estado": "pendente", "texto": "1 rascunho" if rascunhos == 1 else f"{rascunhos} rascunhos"}
	return {"estado": "pendente", "texto": "Nenhum emitido"}


def atividades_para_oficio(incluir: str | None = None, user: str | None = None) -> list[dict]:
	"""Atividades do último ano e as por vir que a pessoa pode vincular (as mais próximas primeiro)."""
	from frappe.utils import add_days

	filtros = [
		["inicio", ">=", f"{add_days(today(), -365)} 00:00:00"],
		["sem_atividade", "=", 0],
		["abertura_geral", "=", 0],
	]
	if not permissoes.eh_dos_oficios(user):
		from gris.api.atividades import permissoes as atividades

		if not atividades.eh_gestor_do_calendario(user):
			filtros.append(["name", "in", atividades.atividades_que_coordena(user) or [""]])
	linhas = frappe.get_all(
		"Calendario",
		filters=filtros,
		fields=["name", "atividade", "inicio"],
		order_by="inicio desc",
		limit=300,
	)
	if incluir and incluir not in {x.name for x in linhas} and permissoes.pode_mexer(incluir, user):
		extra = frappe.db.get_value("Calendario", incluir, ["name", "atividade", "inicio"], as_dict=True)
		if extra:
			linhas.insert(0, extra)
	return [
		{
			"value": x.name,
			"label": f"{x.atividade or 'Atividade'} · {format_datetime(get_datetime(x.inicio), 'dd/MM/yyyy')}",
		}
		for x in linhas
	]


def catalogo_de_modelos() -> list[dict]:
	return catalogo()
