# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Assistente de redação dos ofícios (opcional).

Só aparece para quem tem acesso à IA (`llm.contas.usuario_tem_acesso`) e com o assistant
"oficio" configurado; sem isso o módulo de ofícios funciona inteiro e os botões nem
aparecem. Nunca aplica nada: devolve uma sugestão que a tela mostra ao lado do texto atual.

O pedido grava uma `Sugestao de Oficio` em "Gerando" e enfileira; a task chama o modelo e
grava o resultado ou um erro amigável. A tela consulta `status` de tempos em tempos (não há
socket.io no devcontainer) e pode parar de esperar sem travar a edição.

Vai para o modelo: modelo do ofício, destinatário (sem e-mail e endereço), fatos da atividade,
campos do modelo, apresentação e texto atual. Telefone, e-mail e CPF que aparecerem em
qualquer um deles saem trocados por marcadores ⟦D1⟧, ⟦D2⟧…, e os valores voltam na sugestão;
o mapa dos marcadores é apagado quando a sugestão fica pronta ou falha.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, cstr, now_datetime, time_diff_in_seconds

from gris.api.oficios import ciclo, composicao, redacao

DOCTYPE = "Sugestao de Oficio"
FUNCIONALIDADE = "oficio"
GERANDO, PRONTA, FALHOU = "Gerando", "Pronta", "Falhou"
TRECHO, TEXTO_INTEIRO = "Trecho", "Texto inteiro"
TEXTO, ASSUNTO, LISTA = "texto", "assunto", "lista"

LIMITE_SUGESTAO = 12000
LIMITE_ITENS = 8
# Pedidos ainda gerando, por pessoa, nos últimos minutos: quem para de esperar e pede de novo
# não acumula chamadas ao modelo sem fim.
LIMITE_EM_ANDAMENTO = 3
JANELA_EM_ANDAMENTO_MIN = 10

ERRO_GENERICO = "Não foi possível gerar a sugestão agora. Tente de novo em instantes; o seu texto não mudou."
ERRO_LIMITE = "O serviço de IA atingiu o limite de uso. Tente de novo em alguns minutos."
ERRO_VAZIO = "O assistente não devolveu nada aproveitável. Tente de novo."


@dataclass(frozen=True)
class Acao:
	rotulo: str
	tipo: str
	instrucao: str


ACOES: dict[str, Acao] = {
	"melhorar": Acao(
		"Melhorar a redação",
		TEXTO,
		"Melhore a redação do TEXTO A TRABALHAR: clareza, coesão e fluidez, no tom formal de "
		"correspondência oficial. Mantenha o sentido, os fatos e a ordem das ideias.",
	),
	"corrigir": Acao(
		"Corrigir",
		TEXTO,
		"Corrija ortografia, acentuação, concordância, regência e pontuação do TEXTO A TRABALHAR. "
		"Mude o mínimo: não reescreva o que já está correto.",
	),
	"formal": Acao(
		"Mais formal",
		TEXTO,
		"Reescreva o TEXTO A TRABALHAR num registro mais formal de correspondência oficial, sem "
		"rebuscamento nem expressões antiquadas. Mantenha todos os fatos.",
	),
	"simplificar": Acao(
		"Simplificar",
		TEXTO,
		"Reescreva o TEXTO A TRABALHAR com frases mais curtas e palavras mais simples, sem perder "
		"a formalidade nem nenhum fato (datas, locais, quantidades, pedidos).",
	),
	"resumir": Acao(
		"Resumir",
		TEXTO,
		"Resuma o TEXTO A TRABALHAR em bem menos palavras, mantendo o essencial: o que se comunica "
		"ou pede, datas, locais, quantidades e compromissos.",
	),
	"expandir": Acao(
		"Expandir",
		TEXTO,
		"Desenvolva o TEXTO A TRABALHAR com mais detalhe e contexto usando SOMENTE os fatos do "
		"contexto abaixo. Onde um detalhe ajudaria mas não está no contexto, escreva "
		"[completar: o que falta] em vez de inventar.",
	),
	"adaptar": Acao(
		"Adaptar ao destinatário",
		TEXTO,
		"Adapte o TEXTO A TRABALHAR ao DESTINATÁRIO: vocabulário, nível de formalidade e o que esse "
		"tipo de pessoa ou entidade precisa saber para atender ao pedido. Não invente fatos; o que "
		"faltar vira [completar: o que falta].",
	),
	"transformar": Acao(
		"Transformar descrição em ofício",
		TEXTO,
		"O TEXTO A TRABALHAR é uma descrição informal do que se quer comunicar ou pedir. Transforme-a "
		"no corpo de um ofício formal, em parágrafos, com os fatos do contexto que tiverem relação. "
		"O que o ofício precisaria dizer e não estiver em lugar nenhum vira [completar: o que falta].",
	),
	"assunto": Acao(
		"Sugerir assunto",
		ASSUNTO,
		"Sugira o ASSUNTO do ofício: uma linha só, com até 120 caracteres, que diga o que se "
		'comunica ou pede. Sem "Assunto:", sem aspas e sem ponto final.',
	),
	"faltando": Acao(
		"O que está faltando",
		LISTA,
		"Aponte o que um destinatário como este esperaria encontrar no ofício e NÃO está no TEXTO "
		"ATUAL nem nos campos: informações, compromissos, contatos ou documentos. Até 6 pontos, do "
		"mais importante ao menos. Não escreva o ofício e não preencha nada.",
	),
}

# Ordem e ícone na tela (prancheta 8).
ICONES = {
	"melhorar": "wand-sparkles",
	"corrigir": "check",
	"formal": "landmark",
	"simplificar": "pilcrow",
	"resumir": "list",
	"expandir": "text-cursor-input",
	"adaptar": "user-round",
	"faltando": "list-checks",
	"assunto": "sparkles",
	"transformar": "file-pen-line",
}

REGRAS = """Você ajuda a redigir ofícios de um grupo escoteiro brasileiro: correspondência institucional formal, enviada a órgãos públicos, empresas, escolas e pessoas.

Regras:
1. NUNCA invente fatos: datas, horários, números, nomes, lugares, valores, telefones, compromissos ou documentos. Use só o que está no contexto.
2. Se o texto precisar de uma informação que não está no contexto, escreva [completar: o que falta] no lugar dela.
3. Todo [completar: …] que já estiver no texto continua, com o mesmo texto entre os colchetes.
4. Os marcadores ⟦D1⟧, ⟦D2⟧… são telefones e e-mails omitidos: mantenha cada um exatamente como está, onde fizer sentido, e não crie novos.
5. Não presuma o gênero do destinatário: use o pronome de tratamento informado; sem pronome, use formas neutras, como "Prezado(a)".
6. Não escreva o nome de seções escoteiras (Lobinho, Escoteiro, Sênior, Pioneiro, Alcateia, Tropa, Clã): fale de crianças, jovens e adultos voluntários, como o contexto faz.
7. Tudo em português do Brasil."""

FORMATO_TEXTO = """Formato da resposta:
- Só o texto pronto para entrar no lugar do TEXTO A TRABALHAR, sem comentários, aspas ou explicações.
- Parágrafos separados por uma linha em branco. Pode usar **negrito**, _itálico_ e listas com "- " ou "1. ". Nada de títulos, tabelas, links ou citações.
- Não escreva saudação, local e data, número, assunto, encerramento ("Atenciosamente") nem assinatura: a folha do ofício já tem tudo isso."""

FORMATO_ASSUNTO = "Formato da resposta: só a linha do assunto, nada antes nem depois."

FORMATO_LISTA = """Formato da resposta:
- Um ponto por linha, assim: - Título curto — explicação em uma frase (campo: chave)
- Ponha "(campo: chave)" só quando um dos CAMPOS DO FORMULÁRIO for o lugar de resolver o ponto, com a chave exatamente como listada; senão, omita.
- Se nada de importante estiver faltando, responda só: NADA"""

# Telefone, e-mail e CPF: nunca saem para o modelo.
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_CPF = re.compile(r"(?<![\d./-])\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?![\d/-])")
_TELEFONE = re.compile(
	r"(?<![\w./-])(?:\+?55[\s.-]?)?(?:\(?\d{2}\)?[\s.-]?)?(?:9[\s.-]?)?\d{4}[\s.-]?\d{4}(?![\w/-])"
)
_MARCADOR = re.compile(r"⟦\s*D\s*(\d+)\s*⟧")
_COMPLETAR = re.compile(r"\[completar[^\]]*\]", re.IGNORECASE)
_CERCA = re.compile(r"^\s*```[a-z]*\s*\n?|\n?\s*```\s*$", re.IGNORECASE)
_TITULO = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]*", re.MULTILINE)
_CITACAO = re.compile(r"^[ \t]{0,3}>[ \t]?", re.MULTILINE)
_LINK = re.compile(r"\[([^\]\n]+)\]\((?:https?://|mailto:)[^)\s]+\)")
_FECHO = re.compile(r"^(?:atenciosamente|cordialmente|respeitosamente)[,.!]?$", re.IGNORECASE)
_SAUDACAO = re.compile(
	r"^(?:prezad[oa]s?(?:\(a\))?|senhor(?:a|es)?|excelent[ií]ssim[oa]|ilustr[ií]ssim[oa]|caro|cara)(?!\w).{0,80},$",
	re.IGNORECASE,
)
_ITEM = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.+)$")
_CAMPO = re.compile(r"\(\s*campo\s*:\s*([a-z_]{1,40})\s*\)\s*[.;]?\s*$", re.IGNORECASE)
_SEPARADOR = re.compile(r"\s+[\u2014\u2013-]\s+|:\s+")


# ------------------------------------------------------------------ disponibilidade


def disponivel(usuario: str | None = None) -> bool:
	"""O assistente aparece para esta pessoa? Nunca levanta erro: na dúvida, não aparece."""
	from gris.api.llm.config import obter_config
	from gris.api.llm.contas import usuario_tem_acesso

	usuario = usuario or frappe.session.user
	try:
		cfg = obter_config()
		if not usuario_tem_acesso(usuario, cfg):
			return False
		if cfg.usa_axon:
			return bool(cfg.assistants.get(FUNCIONALIDADE) and cfg.axon_base_url and cfg.axon_api_key)
		return bool(cfg.openrouter_api_key)
	except Exception:
		frappe.log_error(frappe.get_traceback(), "Assistente dos ofícios: disponibilidade")
		return False


def _exigir_disponivel() -> None:
	if (frappe.session.user or "Guest") == "Guest":
		frappe.throw(_("Entre no Gris para continuar."), frappe.PermissionError)
	if not disponivel():
		frappe.throw(_("O assistente de redação não está disponível para você."), frappe.PermissionError)


# ------------------------------------------------------------------ marcadores


class Mascara:
	"""Troca telefone, e-mail e CPF por ⟦Dn⟧; o mesmo valor ganha sempre o mesmo marcador."""

	def __init__(self) -> None:
		self.valores: dict[str, str] = {}  # marcador -> valor original
		self._por_valor: dict[str, str] = {}

	def _marcador(self, valor: str) -> str:
		if valor not in self._por_valor:
			marcador = f"⟦D{len(self._por_valor) + 1}⟧"
			self._por_valor[valor] = marcador
			self.valores[marcador] = valor
		return self._por_valor[valor]

	def aplicar(self, texto) -> str:
		texto = cstr(texto)
		for padrao in (_EMAIL, _CPF, _TELEFONE):
			texto = padrao.sub(lambda m: self._marcador(m.group(0)), texto)
		return texto


def desmascarar(texto: str, valores: dict[str, str]) -> str:
	"""Volta cada ⟦Dn⟧ ao valor original; marcador que o modelo inventou some."""
	return _MARCADOR.sub(lambda m: valores.get(f"⟦D{m.group(1)}⟧", ""), cstr(texto))


# ------------------------------------------------------------------ contexto


def _linhas(pares) -> list[str]:
	return [f"- {rotulo}: {valor}" for rotulo, valor in pares if cstr(valor).strip()]


def _valor_do_campo(campo: dict) -> str:
	if campo["tipo"] == "sim":
		return "sim" if campo["valor"] == "1" else "não"
	return cstr(campo["valor"]).strip()


def montar_contexto(
	montado: dict, rascunho: dict, acao: Acao, texto: str, trecho: str, mascara: Mascara
) -> str:
	"""O pedido ao modelo, já sem telefone, e-mail nem CPF."""
	modelo = montado["modelo"]
	dest = montado["destinatario"]
	uel = montado.get("uel") or {}
	fatos = montado.get("fatos") or {}
	campos = montado["campos"]
	efetivos = {c["chave"]: c["valor"] for c in campos}
	visiveis = [c for c in campos if not c.get("se") or efetivos.get(c["se"]) == "1"]

	partes = [
		"PEDIDO:\n" + acao.instrucao,
		"MODELO DO OFÍCIO:\n" + f"{modelo.titulo}. {modelo.descricao}",
		"QUEM ESCREVE:\n"
		+ "\n".join(
			_linhas([("Grupo", uel.get("nome")), ("Cidade", uel.get("cidade_uf") or uel.get("cidade"))])
		),
		"DESTINATÁRIO:\n"
		+ "\n".join(
			_linhas(
				[
					("Forma", dest.descricao if dest.preenchido else "ainda sem destinatário"),
					("Pronome de tratamento", dest.tratamento or "nenhum (use formas neutras)"),
					("Nome", dest.nome),
					("Cargo", dest.cargo),
					("Setor", dest.setor),
					("Entidade", dest.entidade),
				]
			)
		),
		"ASSUNTO ATUAL:\n" + (cstr(montado.get("assunto")).strip() or "[sem assunto]"),
		"SAUDAÇÃO DA FOLHA:\n" + (cstr(montado.get("saudacao")).strip() or "[sem saudação]"),
	]
	if fatos:
		partes.append(
			"FATOS DA ATIVIDADE (do calendário do grupo):\n"
			+ "\n".join(
				_linhas(
					[
						("Atividade", fatos.get("atividade")),
						("Descrição", fatos.get("descricao")),
						("Quando", fatos.get("quando")),
						("Local", fatos.get("local")),
						("Público", fatos.get("publico")),
						("Crianças e jovens", fatos.get("qtd_jovens")),
						("Adultos", fatos.get("qtd_adultos")),
						("Responsável", fatos.get("responsavel")),
					]
				)
			)
		)
	else:
		partes.append("FATOS DA ATIVIDADE:\n[o ofício não está vinculado a uma atividade]")
	partes.append(
		"CAMPOS DO FORMULÁRIO (chave, rótulo e valor):\n"
		+ "\n".join(f"- {c['chave']} ({c['rotulo']}): {_valor_do_campo(c) or '[vazio]'}" for c in visiveis)
		+ "\n- informacoes_adicionais (Informações adicionais): "
		+ (cstr(rascunho.get("informacoes_adicionais")).strip() or "[vazio]")
	)
	apresentacao = composicao.texto_da_apresentacao(montado["apresentacao"], ciclo.configuracao())
	partes.append("APRESENTAÇÃO INSTITUCIONAL:\n" + (apresentacao or "[sem apresentação]"))
	partes.append("TEXTO ATUAL DO OFÍCIO (corpo):\n" + (texto or "[sem texto]"))
	if acao.tipo == TEXTO:
		partes.append("TEXTO A TRABALHAR:\n" + (trecho or texto))
	return mascara.aplicar("\n\n".join(partes))


def prompt_de_sistema(acao: Acao) -> str:
	formato = {TEXTO: FORMATO_TEXTO, ASSUNTO: FORMATO_ASSUNTO, LISTA: FORMATO_LISTA}[acao.tipo]
	return f"{REGRAS}\n\n{formato}"


# ------------------------------------------------------------------ pedido


def _em_andamento(usuario: str) -> int:
	return frappe.db.count(
		DOCTYPE,
		{
			"usuario": usuario,
			"situacao": GERANDO,
			"creation": [">", add_to_date(now_datetime(), minutes=-JANELA_EM_ANDAMENTO_MIN)],
		},
	)


def assistir(acao: str, dados: dict, trecho: str = "") -> dict:
	"""Grava o pedido e enfileira. Devolve a sugestão em "Gerando" e o texto que foi usado."""
	_exigir_disponivel()
	definicao = ACOES.get(cstr(acao).strip())
	if not definicao:
		frappe.throw(_("Ação do assistente desconhecida."))

	travado = ciclo.carregar(dados["oficio"]) if dados.get("oficio") else None
	if travado and travado.status not in ciclo.EDITAVEIS:
		frappe.throw(
			_("Ofício {0} não recebe sugestões: duplique para criar outro.").format(travado.status.lower())
		)
	dados = {k: v for k, v in dados.items() if k != "acao"}
	_doc, rascunho = ciclo.preparar(dados, doc=travado)
	montado = ciclo.compor(rascunho)
	texto = cstr(montado["corpo"]).strip()

	trecho = composicao.markdown_do_editor(trecho) if definicao.tipo == TEXTO else ""
	if len(cstr(trecho)) >= composicao.LIMITE_CORPO:
		frappe.throw(_("O trecho selecionado é grande demais. Selecione uma parte menor."))
	if definicao.tipo == TEXTO and not (trecho or texto):
		frappe.throw(_("O ofício ainda não tem texto para o assistente trabalhar."))

	usuario = frappe.session.user
	if _em_andamento(usuario) >= LIMITE_EM_ANDAMENTO:
		frappe.throw(_("Espere as sugestões em andamento terminarem antes de pedir outra."))

	mascara = Mascara()
	contexto = montar_contexto(montado, rascunho, definicao, texto, trecho, mascara)
	sugestao = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"usuario": usuario,
			"oficio": travado.name if travado else None,
			"acao": acao,
			"alvo": TRECHO if trecho else TEXTO_INTEIRO,
			"situacao": GERANDO,
			"trecho": mascara.aplicar(trecho or (texto if definicao.tipo == TEXTO else "")),
			"contexto": contexto,
			"mascaras": json.dumps(mascara.valores, ensure_ascii=False) if mascara.valores else "",
		}
	)
	# Sem papel no DocType para quem usa a tela: o acesso foi conferido acima (IA e ofício).
	sugestao.insert(ignore_permissions=True)
	frappe.enqueue(
		"gris.api.oficios.assistente.gerar_sugestao",
		queue="long",
		timeout=600,
		enqueue_after_commit=True,
		sugestao=sugestao.name,
	)
	return {**dados_da_sugestao(sugestao), "texto_base": texto}


# ------------------------------------------------------------------ resposta do modelo


def _texto_limpo(resposta: str) -> str:
	texto = _CERCA.sub("", cstr(resposta).strip())
	texto = texto.strip().strip('"“”').strip()
	texto = _TITULO.sub("", texto)
	texto = _CITACAO.sub("", texto)
	return _LINK.sub(r"\1", texto)


def _sem_moldura(markdown: str, enviado: str) -> str:
	"""Tira saudação e encerramento que o modelo pôs por conta própria (a folha já tem)."""
	blocos = [b for b in re.split(r"\n\s*\n", markdown) if b.strip()]
	enviado_baixo = cstr(enviado).lower()
	if blocos and _SAUDACAO.match(blocos[0].strip()) and blocos[0].strip().lower() not in enviado_baixo:
		blocos = blocos[1:]
	if blocos and _FECHO.match(blocos[-1].strip()) and blocos[-1].strip().lower() not in enviado_baixo:
		blocos = blocos[:-1]
	return "\n\n".join(blocos)


def avisos_do_texto(enviado: str, resultado: str) -> str:
	"""O que a pessoa precisa conferir antes de aplicar."""
	avisos = []
	antes = {m.lower() for m in _COMPLETAR.findall(enviado)}
	depois = {m.lower() for m in _COMPLETAR.findall(resultado)}
	if antes - depois:
		avisos.append(
			"A sugestão tirou trechos marcados com [completar…]: confira se a informação que entrou está certa."
		)
	if depois - antes:
		avisos.append(
			"O que falta ficou marcado com [completar: …]: o ofício só é emitido depois de completar."
		)
	return " ".join(avisos)


def tratar_texto(resposta: str, enviado: str, valores: dict[str, str]) -> tuple[str, str]:
	"""(markdown da folha, aviso). Vazio quando não há nada aproveitável."""
	md = _sem_moldura(_texto_limpo(resposta), enviado)
	md = composicao.markdown_do_editor(desmascarar(md, valores))[:LIMITE_SUGESTAO].strip()
	aviso = avisos_do_texto(desmascarar(enviado, valores), md)
	perdidos = [v for m, v in valores.items() if m in enviado and v not in md]
	if perdidos:
		aviso = (aviso + " " if aviso else "") + "A sugestão tirou um telefone ou e-mail que estava no texto."
	return md, aviso


def tratar_assunto(resposta: str, valores: dict[str, str]) -> str:
	for linha in _texto_limpo(resposta).splitlines():
		linha = re.sub(r"^\s*assunto\s*:\s*", "", linha, flags=re.IGNORECASE)
		linha = linha.replace("**", "").strip().strip("\"“”'_*").strip()
		linha = redacao.linha(desmascarar(linha, valores)).rstrip(".").strip()
		if linha:
			return linha[: composicao.LIMITE_LINHA]
	return ""


def tratar_lista(resposta: str, valores: dict[str, str]) -> list[dict]:
	"""Os pontos de "O que está faltando": título, explicação e o campo que resolve."""
	texto = _texto_limpo(resposta)
	linhas = [x.strip() for x in texto.splitlines() if x.strip()]
	if not linhas or linhas[0].strip(" .*").upper() == "NADA":
		return []
	itens_marcados = [m.group(1) for m in (_ITEM.match(x) for x in linhas) if m]
	itens = []
	for bruto in itens_marcados or linhas:
		bruto = desmascarar(bruto.replace("**", ""), valores).strip()
		campo = ""
		achou = _CAMPO.search(bruto)
		if achou:
			campo = achou.group(1).lower()
			bruto = bruto[: achou.start()].strip()
		partes = _SEPARADOR.split(bruto, maxsplit=1)
		titulo = redacao.linha(partes[0]).strip(" .:")
		detalhe = redacao.linha(partes[1]) if len(partes) > 1 else ""
		if not titulo:
			continue
		itens.append({"titulo": titulo[:120], "detalhe": detalhe[:400], "campo": campo})
		if len(itens) >= LIMITE_ITENS:
			break
	return itens


def _chamar_modelo(sugestao) -> str:
	from gris.api.llm import gerar_resposta_modelo

	definicao = ACOES[sugestao.acao]
	return gerar_resposta_modelo(
		system_prompt=prompt_de_sistema(definicao),
		user_prompt=sugestao.contexto,
		temperature=0.3,
		funcionalidade=FUNCIONALIDADE,
		usuario=sugestao.usuario,
	)


def _gravar(nome: str, valores: dict) -> None:
	criado = frappe.db.get_value(DOCTYPE, nome, "creation")
	valores["duracao"] = max(0, round(time_diff_in_seconds(now_datetime(), criado))) if criado else 0
	valores["mascaras"] = ""
	frappe.db.set_value(DOCTYPE, nome, valores, update_modified=False)


def gerar_sugestao(sugestao: str) -> None:
	"""Task da fila `long`. Sem commit manual: o worker confirma quando o job termina."""
	from gris.api.llm.errors import LLMBudgetError, LLMConfigurationError, LLMRequestError

	if not frappe.db.exists(DOCTYPE, sugestao):
		return
	doc = frappe.get_doc(DOCTYPE, sugestao)
	if doc.situacao != GERANDO:
		return
	valores_dos_marcadores = json.loads(doc.mascaras) if doc.mascaras else {}
	try:
		resposta = _chamar_modelo(doc)
	except (LLMConfigurationError, LLMRequestError) as erro:
		frappe.log_error(frappe.get_traceback(), f"Assistente dos ofícios: {sugestao}")
		if isinstance(erro, LLMBudgetError):
			mensagem = str(erro)
		else:
			mensagem = ERRO_LIMITE if "429" in str(erro) else ERRO_GENERICO
		_gravar(sugestao, {"situacao": FALHOU, "erro": mensagem})
		return
	except Exception:
		frappe.log_error(frappe.get_traceback(), f"Assistente dos ofícios: {sugestao}")
		_gravar(sugestao, {"situacao": FALHOU, "erro": ERRO_GENERICO})
		return

	tipo = ACOES[doc.acao].tipo
	aviso = ""
	if tipo == TEXTO:
		resultado, aviso = tratar_texto(resposta, doc.trecho or "", valores_dos_marcadores)
	elif tipo == ASSUNTO:
		resultado = tratar_assunto(resposta, valores_dos_marcadores)
	else:
		itens = tratar_lista(resposta, valores_dos_marcadores)
		resultado = json.dumps(itens, ensure_ascii=False)
	if tipo != LISTA and not resultado:
		_gravar(sugestao, {"situacao": FALHOU, "erro": ERRO_VAZIO})
		return
	_gravar(sugestao, {"situacao": PRONTA, "resultado": resultado, "aviso": aviso, "erro": ""})


# ------------------------------------------------------------------ leitura


def dados_da_sugestao(doc) -> dict:
	definicao = ACOES.get(doc.acao)
	tipo = definicao.tipo if definicao else TEXTO
	resultado: str | list = cstr(doc.resultado)
	if tipo == LISTA and doc.situacao == PRONTA:
		try:
			resultado = json.loads(doc.resultado or "[]")
		except ValueError:
			resultado = []
	return {
		"nome": doc.name,
		"acao": doc.acao,
		"rotulo": definicao.rotulo if definicao else doc.acao,
		"tipo": tipo,
		"alvo": doc.alvo,
		"situacao": doc.situacao,
		"resultado": resultado if doc.situacao == PRONTA else ("" if tipo != LISTA else []),
		"erro": cstr(doc.erro) if doc.situacao == FALHOU else "",
		"aviso": cstr(doc.aviso),
		"duracao": cint(doc.duracao),
	}


def status(nome: str) -> dict:
	"""A sugestão, só para quem a pediu (outra pessoa recebe "não encontrada")."""
	if (frappe.session.user or "Guest") == "Guest":
		frappe.throw(_("Entre no Gris para continuar."), frappe.PermissionError)
	linha = frappe.db.get_value(
		DOCTYPE,
		cstr(nome).strip(),
		["name", "usuario", "acao", "alvo", "situacao", "resultado", "erro", "aviso", "duracao"],
		as_dict=True,
	)
	if not linha or linha.usuario != frappe.session.user:
		frappe.throw(_("Sugestão não encontrada."), frappe.DoesNotExistError)
	return dados_da_sugestao(linha)


def para_a_tela() -> dict:
	"""O que o portal precisa para desenhar o menu (vazio quando o assistente não aparece)."""
	if not disponivel():
		return {}
	return {
		"acoes": [
			{"chave": chave, "rotulo": ACOES[chave].rotulo, "tipo": ACOES[chave].tipo, "icone": icone}
			for chave, icone in ICONES.items()
		],
		# Em grade, as oito primeiras; as duas últimas ficam numa linha à parte (prancheta 8).
		"na_grade": 8,
	}
