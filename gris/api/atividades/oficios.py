"""Ofícios da atividade (RF-24 a RF-26): modelos, valores automáticos, prévia, PDF e Google Docs.

- **Modelo.** `Modelo de Oficio.corpo` é markdown restrito com ``{variáveis}`` de um
  dicionário fechado (`VARIAVEIS`). A troca é a dos textos das assembleias: nada de Jinja
  nem ``str.format``, texto da gestão nunca vira código. O cabeçalho da UEL e a assinatura
  vêm do layout (PDF) ou do papel timbrado (Google Docs), não do corpo.
- **Valores.** `valores_automaticos` lê a atividade, a UEL e quem preside. Quem preenche
  pode trocar qualquer valor automático: o campo fica "alterado" e guarda o automático para
  "voltar ao automático". A troca nunca mexe nos participantes.
- **Contagem.** Crianças e adultos saem dos participantes não removidos, pela idade na data
  de início (menor de 18 é criança), numa consulta agregada. Sem participantes, saem das
  seções (os mesmos associados que a geração da lista poria).
- **Número.** `NNN/AAAA`, sequencial por ano, atribuído na primeira exportação e nunca
  mais trocado (`reservar_numero`). O contador do ano fica em ``tabSeries`` e é lido com
  ``FOR UPDATE``: duas exportações simultâneas esperam uma pela outra no banco.
- **Prévia = PDF.** A prévia da tela e o PDF usam a mesma folha
  (`templates/includes/atividades/oficio_folha.html`) e o mesmo conversor de markdown.

Quem gere: `permissoes.exigir_gerir` da atividade (papel do calendário ou coordenação). O
coordenador não tem papel nos DocTypes: as gravações usam ``ignore_permissions=True``
**depois** dessa checagem.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import (
	cint,
	cstr,
	escape_html,
	format_datetime,
	get_datetime,
	getdate,
	now_datetime,
	today,
)

from gris.api.associados_vencimento_modelos import substituir
from gris.api.atividades import permissoes

DOCTYPE = "Oficio"
DOCTYPE_MODELO = "Modelo de Oficio"
ROTA = "/calendario/oficios"
_TEMPLATE_PDF = "templates/pages/oficio_pdf.html"
_TEMPLATE_FOLHA = "templates/includes/atividades/oficio_folha.html"

FIXO = "fixo"  # vem do sistema e não se edita (número e dados da UEL)
AUTOMATICO = "automatico"  # vem da atividade ou do sistema e pode ser alterado
LIVRE = "livre"  # destinatário e texto adicional: campos do próprio ofício

VARIAVEIS: dict[str, dict] = {
	"numero": {"rotulo": "Número", "tipo": FIXO},
	"cidade_data": {
		"rotulo": "Cidade e data",
		"tipo": AUTOMATICO,
		"origem": "automático",
		"largura": "inteira",
	},
	"destinatario_nome": {"rotulo": "Nome", "tipo": LIVRE},
	"destinatario_cargo": {"rotulo": "Cargo", "tipo": LIVRE},
	"destinatario_orgao": {"rotulo": "Órgão", "tipo": LIVRE},
	"nome_uel": {"rotulo": "Nome da UEL", "tipo": FIXO},
	"numeral_uel": {"rotulo": "Numeral da UEL", "tipo": FIXO},
	"cnpj_uel": {"rotulo": "CNPJ da UEL", "tipo": FIXO},
	"atividade": {"rotulo": "Atividade", "tipo": AUTOMATICO, "largura": "inteira"},
	"periodo": {"rotulo": "Período", "tipo": AUTOMATICO},
	"data_inicio": {"rotulo": "Data de início", "tipo": AUTOMATICO},
	"data_fim": {"rotulo": "Data de término", "tipo": AUTOMATICO},
	"horario_inicio": {"rotulo": "Horário de início", "tipo": AUTOMATICO},
	"horario_fim": {"rotulo": "Horário de término", "tipo": AUTOMATICO},
	"local": {"rotulo": "Local", "tipo": AUTOMATICO, "largura": "inteira"},
	"endereco": {"rotulo": "Endereço", "tipo": AUTOMATICO, "largura": "inteira"},
	"qtd_criancas": {"rotulo": "Crianças e jovens", "tipo": AUTOMATICO, "largura": "terco", "numero": True},
	"qtd_adultos": {"rotulo": "Adultos", "tipo": AUTOMATICO, "largura": "terco", "numero": True},
	"qtd_total": {"rotulo": "Total", "tipo": AUTOMATICO, "largura": "terco", "numero": True},
	"secoes": {"rotulo": "Seções", "tipo": AUTOMATICO, "largura": "inteira"},
	"responsavel_nome": {"rotulo": "Responsável pela atividade", "tipo": AUTOMATICO},
	"responsavel_telefone": {"rotulo": "Telefone do responsável", "tipo": AUTOMATICO},
	"assinante_nome": {"rotulo": "Quem assina", "tipo": AUTOMATICO, "origem": "da diretoria"},
	"assinante_cargo": {"rotulo": "Cargo de quem assina", "tipo": AUTOMATICO, "origem": "da diretoria"},
	"texto_adicional": {"rotulo": "Texto adicional", "tipo": LIVRE},
}
AUTOMATICAS = tuple(k for k, v in VARIAVEIS.items() if v["tipo"] == AUTOMATICO)
LIVRES = tuple(k for k, v in VARIAVEIS.items() if v["tipo"] == LIVRE)
# Sempre no formulário, mesmo fora do corpo: a data vai no topo e a assinatura no layout.
SEMPRE_NO_FORMULARIO = ("cidade_data", "assinante_nome", "assinante_cargo")
LIMITE_VALOR = 300
LIMITE_TEXTO_ADICIONAL = 2000

MESES = (
	"janeiro",
	"fevereiro",
	"março",
	"abril",
	"maio",
	"junho",
	"julho",
	"agosto",
	"setembro",
	"outubro",
	"novembro",
	"dezembro",
)

_VARIAVEL = re.compile(r"\{(\w+)\}")
_CODIGO_DE_TEMPLATE = re.compile(r"\{\{|\}\}|\{%|%\}")
# Mesmo inline de `gris.utils.docs_conteudo` (o Google Docs entende o mesmo markdown).
_INLINE = re.compile(
	r"\*\*(?P<negrito>.+?)\*\*"
	r"|(?<![\w_])_(?P<italico>[^_\n]+?)_(?![\w_])"
	r"|\[(?P<texto>[^\]\n]+)\]\((?P<url>[^)\s]+)\)"
)
_TRAVESSAO_SOLTO_NO_INICIO = re.compile(r"^(\s*)—\s*")
_TRAVESSAO_SOLTO_NO_FIM = re.compile(r"\s*—\s*$")
# Marcas do valor alterado na prévia (área de uso privado do Unicode: ninguém digita).
MARCA_INICIO, MARCA_FIM = "", ""


# ------------------------------------------------------------------ funções puras


def variaveis_usadas(corpo: str | None) -> list[str]:
	"""Variáveis do corpo, na ordem em que aparecem, sem repetir."""
	return list(dict.fromkeys(_VARIAVEL.findall(corpo or "")))


def variaveis_desconhecidas(corpo: str | None) -> list[str]:
	return [nome for nome in variaveis_usadas(corpo) if nome not in VARIAVEIS]


def validar_corpo(corpo: str | None) -> None:
	"""Recusa no save o modelo que sairia com `{variavel}` crua ou com código de template."""
	if not cstr(corpo).strip():
		frappe.throw(_("Escreva o corpo do modelo."))
	if _CODIGO_DE_TEMPLATE.search(corpo):
		frappe.throw(
			_(
				"O corpo só aceita variáveis no formato {{variavel}}. Remova os trechos com {{{{ }}}} ou {{% %}}."
			)
		)
	desconhecidas = variaveis_desconhecidas(corpo)
	if desconhecidas:
		frappe.throw(
			_("O corpo usa {0}, que não existe. As variáveis aceitas são: {1}.").format(
				", ".join(f"{{{nome}}}" for nome in desconhecidas),
				", ".join(f"{{{nome}}}" for nome in VARIAVEIS),
			)
		)


def data_por_extenso(data) -> str:
	"""'5 de fevereiro de 2027'."""
	if not data:
		return ""
	data = getdate(data)
	return f"{data.day} de {MESES[data.month - 1]} de {data.year}"


def periodo_por_extenso(inicio, fim) -> str:
	"""'13 a 15 de março de 2027', '30 de março a 2 de abril de 2027' ou um dia só."""
	if not inicio:
		return ""
	inicio = getdate(inicio)
	fim = getdate(fim) if fim else inicio
	if fim <= inicio:
		return data_por_extenso(inicio)
	if inicio.year != fim.year:
		return f"{data_por_extenso(inicio)} a {data_por_extenso(fim)}"
	if inicio.month != fim.month:
		return f"{inicio.day} de {MESES[inicio.month - 1]} a {data_por_extenso(fim)}"
	return f"{inicio.day} a {data_por_extenso(fim)}"


def horario(instante) -> str:
	"""'7h30', '16h'."""
	if not instante:
		return ""
	instante = get_datetime(instante)
	return f"{instante.hour}h{instante.minute:02d}" if instante.minute else f"{instante.hour}h"


def juntar(itens) -> str:
	"""'A', 'A e B', 'A, B e C'."""
	itens = [cstr(i).strip() for i in itens or [] if cstr(i).strip()]
	if len(itens) <= 1:
		return "".join(itens)
	return f"{', '.join(itens[:-1])} e {itens[-1]}"


def formatar_numero(sequencia: int, ano: int) -> str:
	return f"{cint(sequencia):03d}/{cint(ano)}"


def _limpo(chave: str, valor) -> str:
	texto = cstr(valor).replace(MARCA_INICIO, "").replace(MARCA_FIM, "").strip()
	if chave == "texto_adicional":
		return texto[:LIMITE_TEXTO_ADICIONAL]
	# Uma linha só: quebra no meio de um valor abriria outro parágrafo no ofício.
	return " ".join(texto.split())[:LIMITE_VALOR]


def mesclar(automaticos: dict, enviados: dict | None) -> tuple[dict, list[str]]:
	"""Valores finais e as variáveis alteradas (as que diferem do automático).

	O total acompanha a soma quando só crianças ou adultos foram mudados, como na tela.
	"""
	enviados = enviados or {}
	valores = dict(automaticos)
	for chave in AUTOMATICAS:
		if chave in enviados and enviados[chave] is not None:
			valores[chave] = _limpo(chave, enviados[chave])
	for chave in AUTOMATICAS:
		if VARIAVEIS[chave].get("numero") and valores.get(chave) and not cstr(valores[chave]).isdigit():
			frappe.throw(_("“{0}” aceita só números.").format(VARIAVEIS[chave]["rotulo"]))
	partes_mudaram = any(
		cstr(valores.get(k)) != cstr(automaticos.get(k)) for k in ("qtd_criancas", "qtd_adultos")
	)
	criancas, adultos = cstr(valores.get("qtd_criancas")), cstr(valores.get("qtd_adultos"))
	if (
		partes_mudaram
		and cstr(valores.get("qtd_total")) == cstr(automaticos.get("qtd_total"))
		and criancas.isdigit()
		and adultos.isdigit()
	):
		valores["qtd_total"] = str(int(criancas) + int(adultos))
	alterados = [k for k in AUTOMATICAS if cstr(valores.get(k)) != cstr(automaticos.get(k))]
	return valores, alterados


def _sem_travessao_solto(texto: str) -> str:
	"""'Cargo — ' sem órgão (ou ' — Órgão' sem cargo) perde o travessão."""
	linhas = []
	for linha in texto.split("\n"):
		linha = _TRAVESSAO_SOLTO_NO_FIM.sub("", _TRAVESSAO_SOLTO_NO_INICIO.sub(r"\1", linha))
		linhas.append(linha)
	return "\n".join(linhas)


def renderizar(corpo: str, valores: dict, destacar=()) -> str:
	"""Corpo do modelo com as variáveis trocadas, em markdown.

	``destacar``: variáveis cujo valor sai entre as marcas de "alterado" (só a prévia usa).
	"""
	trocas = {}
	for chave in VARIAVEIS:
		valor = _limpo(chave, valores.get(chave, ""))
		if valor and chave in destacar and chave != "texto_adicional":
			valor = f"{MARCA_INICIO}{valor}{MARCA_FIM}"
		trocas[chave] = valor
	return substituir(_sem_travessao_solto(substituir(corpo or "", trocas)), {})


def _texto_html(texto: str) -> str:
	"""Escapa o texto; `<br>` e quebra de linha viram <br>."""
	partes = re.split(r"<br\s*/?>|\n", texto)
	return "<br>".join(escape_html(p) for p in partes)


def inline_html(texto: str) -> str:
	"""`**negrito**`, `_itálico_` e `[texto](https://…)` em HTML, com todo o resto escapado."""
	saida, posicao = [], 0
	for m in _INLINE.finditer(texto):
		saida.append(_texto_html(texto[posicao : m.start()]))
		if m.group("negrito") is not None:
			saida.append(f"<strong>{inline_html(m.group('negrito'))}</strong>")
		elif m.group("italico") is not None:
			saida.append(f"<em>{inline_html(m.group('italico'))}</em>")
		else:
			url = m.group("url")
			rotulo = _texto_html(m.group("texto"))
			if url.startswith(("https://", "http://")):
				saida.append(f'<a href="{escape_html(url)}">{rotulo}</a>')
			else:
				saida.append(rotulo)
		posicao = m.end()
	saida.append(_texto_html(texto[posicao:]))
	return "".join(saida)


def markdown_para_html(markdown: str) -> str:
	"""O mesmo markdown restrito do Google Docs (`docs_conteudo.blocos`) em HTML seguro.

	O valor alterado (entre as marcas) vira <mark>: a prévia destaca o que mudou.
	"""
	from gris.utils.docs_conteudo import LINHA_DE_ASSINATURA, blocos

	html: list[str] = []
	for bloco in blocos(markdown):
		if bloco["tipo"] == "tabela":
			linhas = bloco["linhas"]
			corpo = []
			for i, linha in enumerate(linhas):
				celula = "th" if i == 0 else "td"
				corpo.append(
					"<tr>" + "".join(f"<{celula}>{inline_html(c)}</{celula}>" for c in linha) + "</tr>"
				)
			html.append(f'<table class="ofc-tabela">{"".join(corpo)}</table>')
			continue
		if bloco["tipo"] == "assinaturas":
			for p in bloco["pessoas"]:
				html.append(
					f'<p class="ofc-assinatura">{LINHA_DE_ASSINATURA}<br>{escape_html(p["nome"])}'
					f"<br>{escape_html(p['cargo'])}</p>"
				)
			continue
		lista_aberta = None
		for paragrafo in bloco["paragrafos"]:
			lista = paragrafo.get("lista")
			if lista != lista_aberta:
				if lista_aberta:
					html.append("</ol>" if lista_aberta == "numerada" else "</ul>")
				if lista:
					html.append("<ol>" if lista == "numerada" else "<ul>")
				lista_aberta = lista
			conteudo = inline_html(paragrafo["texto"])
			if lista:
				html.append(f"<li>{conteudo}</li>")
			elif paragrafo["estilo"] == "titulo1":
				html.append(f'<p class="ofc-titulo">{conteudo}</p>')
			elif paragrafo["estilo"] == "titulo2":
				html.append(f'<p class="ofc-subtitulo">{conteudo}</p>')
			else:
				html.append(f"<p>{conteudo}</p>")
		if lista_aberta:
			html.append("</ol>" if lista_aberta == "numerada" else "</ul>")
	return "\n".join(html).replace(MARCA_INICIO, '<mark class="ofc-mudou">').replace(MARCA_FIM, "</mark>")


def _celula(texto) -> str:
	return " ".join(cstr(texto).replace("|", "/").split())


def markdown_do_documento(corpo: str, valores: dict) -> str:
	"""Corpo + bloco de assinatura, para o Google Docs (o timbrado já tem o cabeçalho)."""
	texto = renderizar(corpo, valores)
	assinatura = (
		f"@@assinaturas: {_celula(valores.get('assinante_nome'))}|{_celula(valores.get('assinante_cargo'))}"
	)
	return f"{texto}\n\n{assinatura}"


# ------------------------------------------------------------------ leitura


def dados_da_uel() -> dict:
	"""Nome, numeral, CNPJ e endereço da UEL para o cabeçalho e as variáveis."""
	uel = frappe.db.get_singles_dict("Definicao da UEL")
	regiao = cstr(uel.get("regiao") or uel.get("uf")).strip()
	numeral = cstr(uel.get("numeral")).strip()
	if numeral and numeral != "0" and regiao:
		numeral = f"{numeral}/{regiao}"
	endereco = ", ".join(p for p in (cstr(uel.get("rua")).strip(), cstr(uel.get("numero")).strip()) if p)
	if cstr(uel.get("bairro")).strip():
		endereco = f"{endereco} \u2013 {uel.bairro.strip()}" if endereco else uel.bairro.strip()
	cidade = cstr(uel.get("cidade")).strip()
	cidade_uf = f"{cidade} \u2013 {cstr(uel.get('uf')).strip()}" if cidade and uel.get("uf") else cidade
	return {
		"nome": cstr(uel.get("nome_da_uel")).strip(),
		"numeral": numeral if numeral != "0" else "",
		"cnpj": cstr(uel.get("cnpj")).strip(),
		"endereco": endereco,
		"cidade": cidade,
		"cidade_uf": cidade_uf,
	}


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
			"publico",
			"todo_o_grupo",
			"abertura_geral",
			"sem_atividade",
			"tem_participantes",
		],
		as_dict=True,
	)
	if not dados:
		frappe.throw(_("Atividade não encontrada."), frappe.DoesNotExistError)
	return dados


def contar_pela_lista(nome: str, referencia) -> dict:
	"""Crianças (menores de 18 na data de início) e total dos participantes não removidos.

	Uma consulta agregada. Associado sem data de nascimento e Responsável seguem a marca
	`adulto` da lista.
	"""
	linha = frappe.db.sql(
		"""
		SELECT
			COUNT(*) AS total,
			COALESCE(SUM(
				CASE
					WHEN p.tipo_pessoa = 'Associado' AND a.data_de_nascimento IS NOT NULL
						THEN TIMESTAMPDIFF(YEAR, a.data_de_nascimento, %(referencia)s) < 18
					ELSE p.adulto = 0
				END
			), 0) AS criancas
		FROM `tabParticipante da Atividade` p
		LEFT JOIN `tabAssociado` a ON p.tipo_pessoa = 'Associado' AND a.name = p.pessoa
		WHERE p.atividade = %(atividade)s AND p.removido = 0
		""",
		{"atividade": nome, "referencia": getdate(referencia)},
		as_dict=True,
	)[0]
	total, criancas = cint(linha.total), cint(linha.criancas)
	return {"criancas": criancas, "adultos": total - criancas, "total": total}


def contar_pelas_secoes(atividade: frappe._dict) -> dict:
	"""Os associados que a geração da lista poria, sem gravar nada (idade na data de início)."""
	from gris.api.atividades.participantes import _esperados

	_secoes, esperados = _esperados(atividade)
	adultos = sum(1 for p in esperados if cint(p.get("adulto")))
	return {"criancas": len(esperados) - adultos, "adultos": adultos, "total": len(esperados)}


def contagem(atividade: frappe._dict) -> dict:
	"""Pela lista de participantes, se houver alguém nela; senão, pelas seções."""
	from gris.api.atividades.seguranca import usa_lista

	referencia = atividade.inicio or today()
	if usa_lista(atividade):
		pela_lista = contar_pela_lista(atividade.name, referencia)
		if pela_lista["total"]:
			return {**pela_lista, "fonte": "participantes"}
	return {**contar_pelas_secoes(atividade), "fonte": "secoes"}


def _secoes_por_extenso(nome: str, todo_o_grupo) -> str:
	from gris.api.atividades.participantes import DIRETORIA, secoes_elegiveis
	from gris.api.calendario.atividades import catalogo_de_secoes

	if cint(todo_o_grupo):
		return juntar(s["secao"] for s in catalogo_de_secoes() if s["secao"] != DIRETORIA)
	return juntar(secoes_elegiveis(nome))


def _responsavel(nome: str) -> dict:
	"""Primeiro coordenador da atividade, com o telefone do cadastro."""
	from gris.api.atividades.seguranca import telefone_legivel

	coordenador = frappe.get_all(
		"Calendario Coordenador",
		filters={"parenttype": "Calendario", "parent": nome},
		fields=["associado", "nome"],
		order_by="idx asc",
		limit=1,
	)
	if not coordenador:
		return {"nome": "", "telefone": ""}
	c = coordenador[0]
	a = (
		frappe.db.get_value("Associado", c.associado, ["nome_completo", "telefone"], as_dict=True)
		if c.associado
		else None
	)
	return {
		"nome": cstr((a and a.nome_completo) or c.nome).strip(),
		"telefone": telefone_legivel(a.telefone) if a else "",
	}


def _assinante() -> dict:
	"""Diretor(a) presidente em exercício hoje, como no edital das assembleias."""
	from gris.api.assembleias.pessoas import ocupante_atual
	from gris.utils.diretoria import funcao_do_presidente

	funcao = funcao_do_presidente()
	return {"nome": ocupante_atual(funcao), "cargo": funcao}


def valores_automaticos(nome: str) -> dict:
	"""Valor automático de cada variável (menos o número, que só existe ao exportar)."""
	return _automaticos(nome)[0]


def _automaticos(nome: str) -> tuple[dict, dict]:
	atv = _atividade(nome)
	uel = dados_da_uel()
	conta = contagem(atv)
	responsavel = _responsavel(nome)
	assinante = _assinante()
	inicio, termino = get_datetime(atv.inicio), get_datetime(atv.termino or atv.inicio)
	dia_inteiro = inicio.strftime("%H:%M") == "00:00" and termino.strftime("%H:%M") in ("00:00", "23:59")
	cidade_data = data_por_extenso(today())
	if uel["cidade"]:
		cidade_data = f"{uel['cidade']}, {cidade_data}"
	valores = {
		"cidade_data": cidade_data,
		"nome_uel": uel["nome"],
		"numeral_uel": uel["numeral"],
		"cnpj_uel": uel["cnpj"],
		"atividade": cstr(atv.atividade).strip(),
		"periodo": periodo_por_extenso(inicio, termino),
		"data_inicio": data_por_extenso(inicio),
		"data_fim": data_por_extenso(termino),
		"horario_inicio": "" if dia_inteiro else horario(inicio),
		"horario_fim": "" if dia_inteiro else horario(termino),
		"local": cstr(atv.local).strip(),
		"endereco": " ".join(cstr(atv.endereco).split()),
		"qtd_criancas": str(conta["criancas"]),
		"qtd_adultos": str(conta["adultos"]),
		"qtd_total": str(conta["total"]),
		"secoes": _secoes_por_extenso(nome, atv.todo_o_grupo or atv.abertura_geral),
		"responsavel_nome": responsavel["nome"],
		"responsavel_telefone": responsavel["telefone"],
		"assinante_nome": assinante["nome"],
		"assinante_cargo": assinante["cargo"],
	}
	return valores, conta


def texto_da_contagem(conta: dict) -> str:
	if conta.get("fonte") == "participantes":
		return "Crianças e adultos contados pela lista de participantes, pela idade na data de início."
	return "Sem lista de participantes: contados pelos associados ativos das seções da atividade."


# ------------------------------------------------------------------ número


def _chave_da_serie(ano: int) -> str:
	return f"OFICIO-{cint(ano)}"


def proximo_numero(ano: int | None = None) -> str:
	"""O número que a próxima exportação deve receber (só para mostrar; não reserva)."""
	ano = cint(ano) or getdate().year
	atual = frappe.db.sql("SELECT `current` FROM `tabSeries` WHERE `name` = %s", (_chave_da_serie(ano),))
	return formatar_numero(cint(atual[0][0] if atual else 0) + 1, ano)


def reservar_numero(oficio: str, ano: int | None = None) -> str:
	"""Dá ao ofício o próximo número do ano, uma vez só. Devolve o número.

	Dois bloqueios no banco, na ordem: a linha do ofício (exportar duas vezes o mesmo ofício
	não gasta dois números) e o contador do ano em ``tabSeries``. O contador é criado com
	``ON DUPLICATE KEY UPDATE``, que espera com bloqueio exclusivo; um ``SELECT MAX ... FOR
	UPDATE`` no ofício travaria só o intervalo do índice e, no primeiro ofício do ano, duas
	exportações juntas entrariam em deadlock. Quem chama faz o commit, que solta o bloqueio.
	"""
	linha = frappe.db.sql(
		"SELECT `numero` FROM `tabOficio` WHERE `name` = %s FOR UPDATE", (oficio,), as_dict=True
	)
	if not linha:
		frappe.throw(_("Ofício não encontrado."), frappe.DoesNotExistError)
	if linha[0].numero:
		return linha[0].numero
	ano = cint(ano) or getdate().year
	chave = _chave_da_serie(ano)
	frappe.db.sql(
		"INSERT INTO `tabSeries` (`name`, `current`) VALUES (%s, 0) "
		"ON DUPLICATE KEY UPDATE `current` = `current`",
		(chave,),
	)
	atual = cint(
		frappe.db.sql("SELECT `current` FROM `tabSeries` WHERE `name` = %s FOR UPDATE", (chave,))[0][0]
	)
	sequencia = atual + 1
	frappe.db.sql("UPDATE `tabSeries` SET `current` = %s WHERE `name` = %s", (sequencia, chave))
	numero = formatar_numero(sequencia, ano)
	frappe.db.set_value(
		DOCTYPE, oficio, {"numero": numero, "ano": ano, "sequencia": sequencia}, update_modified=False
	)
	return numero


# ------------------------------------------------------------------ formulário


def _json(valor, padrao):
	if not valor:
		return padrao
	if isinstance(valor, str):
		try:
			return json.loads(valor)
		except ValueError:
			return padrao
	return valor


def _modelo(nome: str, exigir_ativo: bool = True) -> frappe._dict:
	modelo = frappe.db.get_value(
		DOCTYPE_MODELO,
		nome,
		["name", "titulo", "corpo", "destinatario_padrao", "ativo", "icone"],
		as_dict=True,
	)
	if not modelo or (exigir_ativo and not cint(modelo.ativo)):
		frappe.throw(_("Escolha um modelo de ofício."), frappe.ValidationError)
	return modelo


def campos_do_formulario(corpo: str, valores: dict, automaticos: dict, alterados: list[str]) -> list[dict]:
	"""Os campos automáticos que o modelo usa, mais data e assinatura, na ordem de `VARIAVEIS`."""
	usadas = set(variaveis_usadas(corpo)) | set(SEMPRE_NO_FORMULARIO)
	campos = []
	for chave in AUTOMATICAS:
		if chave not in usadas:
			continue
		info = VARIAVEIS[chave]
		campos.append(
			{
				"chave": chave,
				"rotulo": info["rotulo"],
				"origem": info.get("origem", "da atividade"),
				"largura": info.get("largura", "meia"),
				"numero": bool(info.get("numero")),
				"valor": cstr(valores.get(chave)),
				"automatico": cstr(automaticos.get(chave)),
				"alterado": chave in alterados,
			}
		)
	return campos


def _livres(dados: dict, modelo=None, doc=None) -> dict:
	base = {k: cstr((doc or {}).get(k)) for k in LIVRES} if doc else {k: "" for k in LIVRES}
	if not doc and modelo:
		base["destinatario_orgao"] = cstr(modelo.destinatario_padrao)
	for chave in LIVRES:
		if chave in (dados or {}) and dados[chave] is not None:
			base[chave] = _limpo(chave, dados[chave])
	return base


def _logo_da_tela() -> str:
	"""URL do logo da UEL para a prévia (o PDF embute a imagem: `_logo_data_uri`)."""
	logo = cstr(frappe.db.get_single_value("Definicao da UEL", "logo")).strip()
	return quote(logo, safe="/:") if logo.startswith("/files/") else ""


def html_da_folha(
	corpo: str,
	valores: dict,
	alterados=(),
	numero: str = "",
	provisorio: bool = False,
	para_pdf: bool = False,
) -> str:
	"""A folha do ofício (cabeçalho da UEL, corpo e assinatura): prévia e PDF."""
	valores = {**valores, "numero": numero}
	# Template fixo do app; o texto do usuário entra só como valor, já escapado.
	return frappe.render_template(  # nosemgrep
		_TEMPLATE_FOLHA,
		{
			"uel": dados_da_uel(),
			"logo": _logo_data_uri() if para_pdf else _logo_da_tela(),
			"corpo_html": markdown_para_html(renderizar(corpo, valores, destacar=alterados)),
			"assinante": {
				"nome": cstr(valores.get("assinante_nome")),
				"cargo": cstr(valores.get("assinante_cargo")),
				"mudou": bool({"assinante_nome", "assinante_cargo"} & set(alterados or ())),
			},
			"provisorio": provisorio,
		},
	)


def montar_estado(dados: dict, user: str | None = None) -> dict:
	"""Estado completo do formulário: campos, valores, alterados, número e prévia.

	``dados``: ``oficio`` (existente) ou ``modelo`` + ``atividade``; ``valores`` (variáveis
	automáticas mudadas na tela) e os campos livres. Sem ``valores``, um ofício existente usa
	os valores que ele guardou para as variáveis alteradas.
	"""
	dados = dados or {}
	doc = None
	if dados.get("oficio"):
		doc = frappe.get_doc(DOCTYPE, dados["oficio"])
		permissoes.exigir_gerir(doc.atividade)
		modelo, atividade = _modelo(doc.modelo, exigir_ativo=False), doc.atividade
	else:
		atividade = cstr(dados.get("atividade")).strip()
		if not atividade:
			frappe.throw(_("Escolha a atividade do ofício."))
		permissoes.exigir_gerir(atividade)
		modelo = _modelo(cstr(dados.get("modelo")).strip())
	automaticos, conta = _automaticos(atividade)
	enviados = dados.get("valores")
	if enviados is None and doc:
		guardados = _json(doc.valores, {})
		enviados = {k: guardados.get(k) for k in _json(doc.alterados, []) if k in AUTOMATICAS}
	valores, alterados = mesclar(automaticos, _json(enviados, {}))
	livres = _livres(dados, modelo, doc)
	valores.update(livres)
	numero = (doc.numero if doc else "") or ""
	provisorio = not numero
	if provisorio:
		numero = proximo_numero()
	return {
		"oficio": doc.name if doc else None,
		"modelo": {"name": modelo.name, "titulo": modelo.titulo, "corpo": modelo.corpo or ""},
		"atividade": atividade,
		"titulo_atividade": automaticos["atividade"],
		"numero": numero,
		"numero_provisorio": provisorio,
		"campos": campos_do_formulario(modelo.corpo, valores, automaticos, alterados),
		"livres": livres,
		"alterados": alterados,
		"valores": valores,
		"contagem": {**conta, "texto": texto_da_contagem(conta)},
		"previa": html_da_folha(modelo.corpo, valores, alterados, numero, provisorio),
		"google_doc_url": (doc.google_doc_url if doc else "") or "",
		"tem_pdf": bool(doc and doc.pdf),
		"url": f"{ROTA}/{doc.name}" if doc else "",
	}


# ------------------------------------------------------------------ exportação


def _logo_data_uri() -> str:
	"""Logo da UEL em data-URI (o PDF não busca nada fora). Sem logo, vazio."""
	from gris.festas.utils.convite_qr import _carregar_logo

	try:
		logo = _carregar_logo()
	except Exception:
		frappe.log_error(message=frappe.get_traceback(), title="Logo do ofício")
		return ""
	if logo is None:
		return ""
	buf = io.BytesIO()
	logo.save(buf, format="PNG")
	return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _gravar(dados: dict) -> tuple:
	"""Cria ou atualiza o ofício com os valores da tela e reserva o número. Devolve (doc, estado)."""
	estado = montar_estado(dados)
	# Guarda todas as variáveis (também as que o modelo não mostra), com as alteradas por cima.
	guardar = {k: v for k, v in estado["valores"].items() if k != "numero"}
	if estado["oficio"]:
		doc = frappe.get_doc(DOCTYPE, estado["oficio"])
	else:
		doc = frappe.new_doc(DOCTYPE)
		doc.modelo = estado["modelo"]["name"]
		doc.atividade = estado["atividade"]
	doc.update(estado["livres"])
	doc.valores = json.dumps(guardar, ensure_ascii=False)
	doc.alterados = json.dumps(estado["alterados"])
	doc.gerado_por = frappe.session.user
	doc.exportado_em = now_datetime()
	# Coordenador sem papel no DocType: `montar_estado` já passou por `exigir_gerir`.
	doc.save(ignore_permissions=True)
	reservar_numero(doc.name)
	# Commit explícito: solta o bloqueio do contador antes do PDF ou do Google, que demoram.
	# O número fica com o ofício mesmo se a exportação falhar depois (gerar de novo o mantém).
	frappe.db.commit()  # nosemgrep
	doc.reload()
	return doc, estado


def _valores_guardados(doc) -> dict:
	return {**_json(doc.valores, {}), **{k: cstr(doc.get(k)) for k in LIVRES}}


def _render_pdf_html(doc) -> str:
	modelo = _modelo(doc.modelo, exigir_ativo=False)
	folha = html_da_folha(modelo.corpo, _valores_guardados(doc), numero=doc.numero, para_pdf=True)
	caminho = os.path.join(frappe.get_app_path("gris"), _TEMPLATE_PDF)
	# Caminho fixo do módulo (constante acima), nunca vem de entrada do usuário.
	with open(caminho, encoding="utf-8") as fh:  # nosemgrep
		return frappe.render_template(  # nosemgrep
			fh.read(), {"folha": folha, "numero": doc.numero, "titulo": _titulo_do_arquivo(doc)}
		)


def gerar_pdf(doc) -> bytes:
	from weasyprint import HTML

	from gris.api.atividades.seguranca import _url_fetcher

	base_url = frappe.get_app_path("gris", "public") + os.sep
	return HTML(string=_render_pdf_html(doc), base_url=base_url, url_fetcher=_url_fetcher).write_pdf()


def _titulo_do_arquivo(doc) -> str:
	titulo = frappe.db.get_value(DOCTYPE_MODELO, doc.modelo, "titulo") or doc.modelo
	atividade = frappe.db.get_value("Calendario", doc.atividade, "atividade") or doc.atividade
	numero = cstr(doc.numero).replace("/", "-")
	return f"Ofício {numero} - {titulo} - {atividade}"


def _nome_do_pdf(doc) -> str:
	return f"oficio-{cstr(doc.numero).replace('/', '-')}-{frappe.scrub(_titulo_do_arquivo(doc))[:60]}.pdf"


def _guardar_pdf(doc, conteudo: bytes) -> None:
	"""Um PDF por ofício, privado: a exportação nova substitui o anterior."""
	antigos = frappe.get_all(
		"File", filters={"attached_to_doctype": DOCTYPE, "attached_to_name": doc.name}, pluck="name"
	)
	arquivo = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": _nome_do_pdf(doc),
			"attached_to_doctype": DOCTYPE,
			"attached_to_name": doc.name,
			"attached_to_field": "pdf",
			"is_private": 1,
			"content": conteudo,
		}
	)
	# O acesso ao arquivo é conferido em `baixar_pdf`, não pelo DocType File.
	arquivo.save(ignore_permissions=True)
	for antigo in antigos:
		frappe.delete_doc("File", antigo, ignore_permissions=True, force=True)
	frappe.db.set_value(DOCTYPE, doc.name, "pdf", arquivo.file_url, update_modified=False)


def _resposta(doc, **extra) -> dict:
	return {
		"ok": True,
		"oficio": doc.name,
		"numero": doc.numero,
		"url": f"{ROTA}/{doc.name}",
		"baixar": f"/api/method/gris.api.atividades.oficios.baixar_pdf?oficio={doc.name}",
		**extra,
	}


# ------------------------------------------------------------------ endpoints


def _dados(dados) -> dict:
	dados = _json(dados, {})
	if not isinstance(dados, dict):
		frappe.throw(_("Dados do ofício inválidos."))
	if dados.get("valores") is not None and not isinstance(dados.get("valores"), dict):
		frappe.throw(_("Dados do ofício inválidos."))
	return dados


@frappe.whitelist(methods=["POST"])
def montar(dados: str | dict) -> dict:
	"""Campos e prévia para o que está na tela (troca de modelo, de atividade ou de valor)."""
	return montar_estado(_dados(dados))


@frappe.whitelist(methods=["POST"])
def exportar_pdf(dados: str | dict) -> dict:
	"""Grava o ofício (com número na primeira vez) e gera o PDF. O download vem de `baixar_pdf`."""
	doc, _estado = _gravar(_dados(dados))
	_guardar_pdf(doc, gerar_pdf(doc))
	return _resposta(doc)


@frappe.whitelist(methods=["GET"])
def baixar_pdf(oficio: str) -> None:
	"""O PDF guardado do ofício; sem PDF guardado, gera a partir dos valores guardados."""
	doc = frappe.get_doc(DOCTYPE, oficio)
	permissoes.exigir_gerir(doc.atividade)
	if not doc.numero:
		frappe.throw(_("Este ofício ainda não foi exportado."), frappe.DoesNotExistError)
	conteudo = None
	if doc.pdf:
		arquivo = frappe.db.get_value(
			"File", {"file_url": doc.pdf, "attached_to_doctype": DOCTYPE, "attached_to_name": doc.name}
		)
		if arquivo:
			conteudo = frappe.get_doc("File", arquivo).get_content()
	frappe.local.response.filename = _nome_do_pdf(doc)
	frappe.local.response.filecontent = conteudo or gerar_pdf(doc)
	frappe.local.response.type = "pdf"


@frappe.whitelist(methods=["POST"])
def exportar_google_docs(dados: str | dict) -> dict:
	"""Grava o ofício (com número) e cria a cópia editável no Google Docs, na pasta configurada.

	Sem mudança desde o último Doc, devolve o mesmo. Falha do Google volta como dado (RNF-03).
	"""
	from gris.api.google_workspace import oficio_drive

	doc, estado = _gravar(_dados(dados))
	markdown = markdown_do_documento(
		estado["modelo"]["corpo"], {**_valores_guardados(doc), "numero": doc.numero}
	)
	assinatura = hashlib.sha256(markdown.encode()).hexdigest()
	if doc.google_doc_url and doc.google_doc_hash == assinatura:
		return _resposta(doc, google_doc_url=doc.google_doc_url, reaproveitado=True)
	try:
		url = oficio_drive.gerar_documento(_titulo_do_arquivo(doc), markdown)
	except oficio_drive.ErroDoGoogle as erro:
		return _resposta(doc, ok=False, erro=str(erro))
	except Exception:
		frappe.log_error(frappe.get_traceback(), f"Ofício {doc.name} no Google Docs")
		return _resposta(
			doc, ok=False, erro=_("Não foi possível criar o documento no Google agora. Tente de novo.")
		)
	frappe.db.set_value(
		DOCTYPE, doc.name, {"google_doc_url": url, "google_doc_hash": assinatura}, update_modified=False
	)
	return _resposta(doc, google_doc_url=url, reaproveitado=False)


# ------------------------------------------------------------------ páginas


def pode_usar_oficios(user: str | None = None) -> bool:
	"""Quem edita o calendário ou coordena alguma atividade."""
	return permissoes.eh_gestor_do_calendario(user) or bool(permissoes.atividades_que_coordena(user))


def exigir_oficios() -> None:
	if (frappe.session.user or "Guest") == "Guest":
		frappe.throw(_("Entre no Gris para continuar."), frappe.PermissionError)
	if not pode_usar_oficios():
		frappe.throw(
			_("Ofícios são da coordenação das atividades e de quem edita o calendário."),
			frappe.PermissionError,
		)


def quantos_da_atividade(nome: str) -> int:
	return frappe.db.count(DOCTYPE, {"atividade": nome, "numero": ["is", "set"]})


def situacao_para_preparacao(gerados: int) -> dict:
	"""Item "Ofícios" do cartão Preparação."""
	if not gerados:
		return {"estado": "pendente", "texto": "Nenhum gerado"}
	return {"estado": "ok", "texto": "1 gerado" if gerados == 1 else f"{gerados} gerados"}


def modelos_ativos() -> list[dict]:
	return frappe.get_all(
		DOCTYPE_MODELO,
		filters={"ativo": 1},
		fields=["name", "titulo", "descricao", "icone"],
		order_by="ordem asc, titulo asc",
	)


def _quando_curto(valor) -> str:
	return format_datetime(get_datetime(valor), "dd/MM") if valor else ""


def listar(atividade: str | None = None, user: str | None = None) -> dict:
	"""Modelos ativos e ofícios gerados que a pessoa pode abrir. Três consultas."""
	gestor = permissoes.eh_gestor_do_calendario(user)
	filtros: dict = {"numero": ["is", "set"]}
	if not gestor:
		filtros["atividade"] = ["in", permissoes.atividades_que_coordena(user) or [""]]
	if atividade:
		if not permissoes.pode_gerir_atividade(atividade, user):
			atividade = None
		else:
			filtros["atividade"] = atividade
	linhas = frappe.get_all(
		DOCTYPE,
		filters=filtros,
		fields=[
			"name",
			"numero",
			"modelo",
			"atividade",
			"destinatario_nome",
			"destinatario_orgao",
			"exportado_em",
			"gerado_por",
			"pdf",
			"google_doc_url",
		],
		order_by="ano desc, sequencia desc",
		limit=500,
	)
	titulos = {
		c.name: c.atividade
		for c in frappe.get_all(
			"Calendario",
			filters={"name": ["in", sorted({x.atividade for x in linhas}) or [""]]},
			fields=["name", "atividade"],
		)
	}
	nomes = {
		u.name: (u.first_name or u.full_name or "")
		for u in frappe.get_all(
			"User",
			filters={"name": ["in", sorted({x.gerado_por for x in linhas if x.gerado_por}) or [""]]},
			fields=["name", "first_name", "full_name"],
		)
	}
	modelos = {m.name: m.titulo for m in frappe.get_all(DOCTYPE_MODELO, fields=["name", "titulo"])}
	oficios = [
		{
			"name": x.name,
			"numero": x.numero,
			"modelo": modelos.get(x.modelo, x.modelo),
			"atividade": titulos.get(x.atividade, x.atividade),
			"destinatario": x.destinatario_orgao or x.destinatario_nome or "",
			"gerado": " · ".join(
				p for p in (_quando_curto(x.exportado_em), nomes.get(x.gerado_por, "")) if p
			),
			"url": f"{ROTA}/{x.name}",
			"tem_pdf": bool(x.pdf),
			"baixar": f"/api/method/gris.api.atividades.oficios.baixar_pdf?oficio={x.name}",
			"google_doc_url": x.google_doc_url or "",
			"duplicar": f"{ROTA}/novo?de={x.name}",
		}
		for x in linhas
	]
	return {
		"modelos": modelos_ativos(),
		"oficios": oficios,
		"atividade": atividade,
		"titulo_atividade": frappe.db.get_value("Calendario", atividade, "atividade") if atividade else "",
	}


def atividades_para_oficio(incluir: str | None = None, user: str | None = None) -> list[dict]:
	"""Atividades por vir que a pessoa gere (as de ``incluir`` entram mesmo já passadas)."""
	filtros = [
		["termino", ">=", f"{today()} 00:00:00"],
		["sem_atividade", "=", 0],
		["abertura_geral", "=", 0],
	]
	if not permissoes.eh_gestor_do_calendario(user):
		filtros.append(["name", "in", permissoes.atividades_que_coordena(user) or [""]])
	linhas = frappe.get_all(
		"Calendario", filters=filtros, fields=["name", "atividade", "inicio"], order_by="inicio asc"
	)
	if incluir and incluir not in {x.name for x in linhas} and permissoes.pode_gerir_atividade(incluir, user):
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


def contexto_do_formulario(oficio: str | None, params: dict | None = None) -> dict:
	"""Página /calendario/oficios/<oficio> (ou /novo?modelo=&atividade=&de=)."""
	params = params or {}
	exigir_oficios()
	modelos = modelos_ativos()
	if oficio and oficio != "novo":
		if not frappe.db.exists(DOCTYPE, oficio):
			frappe.throw(_("Ofício não encontrado."), frappe.DoesNotExistError)
		estado = montar_estado({"oficio": oficio})
		return {
			"estado": estado,
			"modelos": modelos,
			"atividades": atividades_para_oficio(estado["atividade"]),
		}

	base = {}
	de = cstr(params.get("de")).strip()
	if de and frappe.db.exists(DOCTYPE, de):
		origem = frappe.get_doc(DOCTYPE, de)
		permissoes.exigir_gerir(origem.atividade)
		guardados = _json(origem.valores, {})
		base = {
			"modelo": origem.modelo,
			"atividade": origem.atividade,
			"valores": {k: guardados.get(k) for k in _json(origem.alterados, []) if k in AUTOMATICAS},
			**{k: origem.get(k) for k in LIVRES},
		}
	atividades = atividades_para_oficio(
		base.get("atividade") or cstr(params.get("atividade")).strip() or None
	)
	pedidos = [a["value"] for a in atividades]
	atividade = base.get("atividade") or cstr(params.get("atividade")).strip()
	if atividade not in pedidos:
		atividade = ""
	modelo = base.get("modelo") or cstr(params.get("modelo")).strip()
	if modelo not in {m.name for m in modelos}:
		modelo = modelos[0].name if modelos else ""
	estado = None
	if atividade and modelo:
		estado = montar_estado({**base, "modelo": modelo, "atividade": atividade})
	return {
		"estado": estado,
		"modelo": modelo,
		"atividade": atividade,
		"modelos": modelos,
		"atividades": atividades,
	}
