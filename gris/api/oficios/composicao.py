"""Composição do ofício: do rascunho ao documento (todas as partes, já em texto final).

O rascunho é o que a tela manda e o que o `Oficio` guarda: modelo, atividade, destinatário,
campos do modelo (só o que a pessoa digitou; o resto vem da atividade), apresentação,
assunto/endereçamento/saudação/encerramento personalizados, informações adicionais, modo
e corpo editado.

O corpo é um texto corrido, sem títulos: apresentação institucional, corpo do modelo (com
a contextualização da atividade no meio), informações adicionais e o fecho. Sai em
markdown restrito (`gris.utils.docs_conteudo.blocos`), o mesmo da prévia, do PDF e do
Google Docs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from frappe.utils import cstr, getdate

from gris.api.oficios import publico, redacao
from gris.api.oficios.destinatario import Destinatario
from gris.api.oficios.modelos import APRESENTACOES, COMPLETA, SEM, Campo, Modelo, obter

ORIENTADO, LIVRE = "Orientado", "Livre"
MODOS = (ORIENTADO, LIVRE)
LIMITE_LINHA = 300
LIMITE_TEXTO = 6000
# Marcas que não podem sair num ofício emitido: variável crua ou lembrete de completar.
_PENDENCIA = re.compile(r"\[completar[^\]]*\]|\{[a-z_]+\}", re.IGNORECASE)
_BLOCOS = re.compile(r"\n\s*\n")
_ITEM_DE_LISTA = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
LIMITE_CORPO = 20000
# Markdown que o editor da folha (Quill + turndown) devolve e a folha não entende.
_NEGRITO_ITALICO = re.compile(r"(?<![\\*])\*\*\*(?=\S)(.+?)(?<=\S)\*\*\*(?!\*)")
_ITALICO_COM_ASTERISCO = re.compile(r"(?<![\\*\w])\*(?=[^\s*])(.+?)(?<=[^\s*\\])\*(?![*\w])")
_ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!>~|])")
_ESPACOS = re.compile(r"\s+")


def paragrafos_de(texto, pontuar: bool = True) -> list[str]:
	"""Texto digitado → parágrafos em markdown.

	Linha em branco separa parágrafos. Num bloco, linhas que começam com "-" ou "1." ficam
	como lista; as outras viram um parágrafo só.
	"""
	saida = []
	for bloco in _BLOCOS.split(cstr(texto).replace("\r\n", "\n").strip()):
		linhas = [x.strip() for x in bloco.split("\n") if x.strip()]
		if not linhas:
			continue
		if any(_ITEM_DE_LISTA.match(x) for x in linhas):
			saida.append(
				"\n".join(f"- {_ITEM_DE_LISTA.sub('', x)}" if _ITEM_DE_LISTA.match(x) else x for x in linhas)
			)
			continue
		texto_do_bloco = " ".join(linhas)
		saida.append(redacao.paragrafo(texto_do_bloco) if pontuar else texto_do_bloco)
	return saida


def markdown_do_editor(texto) -> str:
	"""Corpo vindo do editor da folha → o markdown restrito da folha, do PDF e do Docs.

	O turndown do `gris.editor` marca itálico com ``*…*`` (a folha só entende ``_…_``) e
	escapa com barra o que viraria formatação (``\\_``, ``\\-``, ``1\\.``): a barra sairia
	impressa. Espaço duro vira espaço comum e sobra de linhas em branco some.
	"""
	md = cstr(texto).replace("\r\n", "\n").replace("\u00a0", " ").replace("\ufeff", "")
	md = _NEGRITO_ITALICO.sub(r"**_\1_**", md)
	md = _ITALICO_COM_ASTERISCO.sub(r"_\1_", md)
	md = _ESCAPE.sub(r"\1", md)
	linhas = [linha.rstrip() for linha in md.split("\n")]
	return re.sub(r"\n{3,}", "\n\n", "\n".join(linhas)).strip()[:LIMITE_CORPO]


def _como_a_folha_mostra(markdown: str) -> str:
	from gris.api.oficios.documento import markdown_para_html

	html = markdown_para_html(markdown or "").replace("<br>", " ")
	html = re.sub(r">\s+<", "><", html)
	return _ESPACOS.sub(" ", html).strip()


def mesmo_texto(a, b) -> bool:
	"""Os dois corpos saem iguais na folha? Linha em branco antes de lista, quebra suave
	ou espaço a mais não contam: o editor reescreve o markdown assim sem a pessoa mexer."""
	if cstr(a).strip() == cstr(b).strip():
		return True
	return _como_a_folha_mostra(cstr(a)) == _como_a_folha_mostra(cstr(b))


@dataclass
class Contexto:
	"""O que os modelos enxergam: valores efetivos dos campos, destinatário e UEL.

	Valores efetivos: o que a pessoa digitou ou, sem isso, o fato da atividade. `usar`
	marca o fato como já dito, para o parágrafo de contexto não repetir.
	"""

	valores: dict
	dest: Destinatario
	uel_nome: str = ""
	usados: set = field(default_factory=set)
	rotulos: dict = field(default_factory=dict)

	# ------------------------------------------------------------ leitura

	def v(self, chave: str) -> str:
		return cstr(self.valores.get(chave)).strip()

	def t(self, chave: str) -> str:
		return redacao.trecho(self.v(chave))

	def n(self, chave: str) -> str:
		return redacao.nome(self.v(chave))

	def marca(self, chave: str) -> str:
		"""'[completar: Materiais ou recursos]': aparece na prévia e impede a emissão."""
		return f"[completar: {self.rotulos.get(chave, chave).lower()}]"

	def exigir(self, chave: str) -> str:
		"""Trecho de um campo sem o qual a frase principal fica manca."""
		return self.t(chave) or self.marca(chave)

	def sim(self, chave: str) -> bool:
		return self.v(chave) in ("1", "true", "True", "sim")

	def num(self, chave: str) -> int:
		return redacao.inteiro(self.v(chave))

	def data(self, chave: str) -> str:
		valor = self.v(chave)
		if not valor:
			return ""
		try:
			return redacao.data_por_extenso(getdate(valor))
		except Exception:
			return ""

	def hora(self, chave: str) -> str:
		return redacao.hora_de_texto(self.v(chave))

	def paragrafos(self, chave: str, pontuar: bool = True) -> list[str]:
		self.usar(chave)
		return paragrafos_de(self.v(chave), pontuar=pontuar)

	def usar(self, *chaves: str) -> None:
		self.usados.update(chaves)

	@staticmethod
	def virgula(texto: str) -> str:
		return f", {texto}" if texto else ""

	# ------------------------------------------------------------ fatos em frase

	@property
	def o_grupo(self) -> str:
		return redacao.com_artigo(self.uel_nome) if self.uel_nome else "nosso grupo"

	def evento(self) -> str:
		"""'o Acampamento de Outono'; sem gênero claro, 'a atividade “teste”'; vazio, ''."""
		nome = self.n("evento")
		if not nome:
			return ""
		com = redacao.com_artigo(nome)
		return com if com != nome else f"a atividade “{nome}”"

	def evento_exigido(self) -> str:
		return self.evento() or self.marca("evento")

	def evento_feminino(self) -> bool:
		return self.evento().startswith("a ")

	def quando(self) -> str:
		return self.t("quando")

	def local(self) -> str:
		nome = self.n("local")
		return redacao.com_preposicao("em", nome) if nome else ""

	def jovens(self) -> str:
		quantidade, descricao = self.num("qtd_jovens"), self.t("publico")
		if not quantidade and not descricao:
			return ""
		return publico.jovens_com_quantidade(quantidade, descricao)

	def adultos(self) -> str:
		quantidade = self.num("qtd_adultos")
		return publico.adultos_com_quantidade(quantidade) if quantidade else ""

	def participantes(self) -> str:
		"""'aproximadamente 32 crianças e jovens de 6,5 a 14 anos, acompanhados por 9 adultos
		voluntários responsáveis'. A vírgula separa as faixas etárias dos adultos."""
		jovens, adultos = self.jovens(), self.adultos()
		aprox = (
			"aproximadamente " if self.num("qtd_jovens") or (not jovens and self.num("qtd_adultos")) else ""
		)
		if jovens and adultos:
			return f"{aprox}{jovens}, {publico.acompanhados(jovens)} por {adultos}"
		texto = jovens or adultos
		return f"{aprox}{texto}" if texto else ""

	def paragrafo_de_contexto(self, substantivo: str) -> str:
		"""Os fatos da atividade que o corpo ainda não disse, num parágrafo só.

		'Esta solicitação se relaciona ao Acampamento de Outono, que será realizado de 16 a
		18 de abril de 2027, no Sítio…, com a participação de aproximadamente 32 …'.
		"""
		evento = "" if "evento" in self.usados else self.evento()
		quando = "" if "quando" in self.usados else self.quando()
		local = "" if "local" in self.usados else self.local()
		participantes = "" if self.usados & {"qtd_jovens", "qtd_adultos", "publico"} else self.participantes()
		if not (evento or quando or local or participantes):
			return ""
		feminino = self.evento_feminino() if self.evento() else True
		realizado = "realizada" if feminino else "realizado"
		detalhes = "".join(
			(
				quando and f" {quando}",
				local and (f", {local}" if quando else f" {local}"),
				participantes and f", com a participação de {participantes}",
			)
		)
		if evento:
			inicio = f"Esta {substantivo} se relaciona {redacao.apos('a', evento)}"
			if quando or local:
				return redacao.frase(inicio, f", que será {realizado}{detalhes}")
			if participantes:
				return redacao.frase(inicio, f", que contará com a participação de {participantes}")
			return redacao.frase(inicio)
		sujeito = self.evento() or "A iniciativa"
		sujeito = sujeito[0].upper() + sujeito[1:]
		if quando or local:
			return redacao.frase(f"{sujeito} será {realizado}{detalhes}")
		return redacao.frase(f"{sujeito} contará com a participação de {participantes}")


# ------------------------------------------------------------------ campos


def _sugestao(campo: Campo, fatos: dict | None, uel: dict) -> str:
	if not fatos or not campo.fato:
		return ""
	if campo.fato == "sede":
		return "nossa sede"
	return cstr(fatos.get(campo.fato))


def _limpo(campo: Campo, valor) -> str:
	texto = cstr(valor).replace("\r\n", "\n").strip()
	if campo.tipo == "texto":
		return texto[:LIMITE_TEXTO]
	if campo.tipo == "sim":
		return "1" if texto in ("1", "true", "True", "sim", "on") else "0"
	if campo.tipo == "numero":
		return str(redacao.inteiro(texto)) if redacao.inteiro(texto) else ""
	return redacao.linha(texto)[:LIMITE_LINHA]


def resolver_campos(
	modelo: Modelo, digitados: dict, fatos: dict | None, uel: dict
) -> tuple[dict, list[dict]]:
	"""Valores efetivos e os campos para a tela (valor, sugestão e se foi alterado)."""
	efetivos, tela = {}, []
	for campo in modelo.campos:
		sugerido = _sugestao(campo, fatos, uel)
		alterado = campo.chave in digitados and digitados[campo.chave] is not None
		valor = _limpo(campo, digitados[campo.chave]) if alterado else sugerido
		if alterado and valor == sugerido:
			alterado = False
		efetivos[campo.chave] = valor
		tela.append(
			{
				**campo.para_tela(),
				"valor": valor,
				"sugerido": sugerido,
				"alterado": bool(alterado and campo.fato and fatos),
			}
		)
	return efetivos, tela


def limpar_digitados(modelo_atual: Modelo, digitados: dict) -> dict:
	"""Os valores digitados que valem guardar (de todos os modelos, para a troca de modelo).

	Campos do modelo atual passam pela limpeza do tipo; os de outros modelos ficam como
	vieram (já foram limpos quando eram do modelo atual).
	"""
	campos = {c.chave: c for c in modelo_atual.campos}
	saida = {}
	for chave, valor in (digitados or {}).items():
		if not isinstance(chave, str) or not re.fullmatch(r"[a-z_]{1,40}", chave) or valor is None:
			continue
		saida[chave] = _limpo(campos[chave], valor) if chave in campos else cstr(valor)[:LIMITE_TEXTO]
	return saida


# ------------------------------------------------------------------ documento


def texto_da_apresentacao(opcao: str, config: dict) -> str:
	if opcao == COMPLETA:
		return cstr(config.get("apresentacao_completa")).strip()
	if opcao == SEM:
		return ""
	return cstr(config.get("apresentacao_resumida")).strip()


def _sem_vazios(paragrafos) -> list[str]:
	return [redacao.limpar(p) if "\n" not in p else p for p in paragrafos if cstr(p).strip()]


def compor_corpo(modelo: Modelo, ctx: Contexto, apresentacao: str, adicionais: str) -> str:
	"""Corpo sugerido pelo modelo, em markdown."""
	partes = modelo.compor(ctx)
	corpo = _sem_vazios(partes.get("corpo") or [])
	if modelo.contexto:
		contexto = ctx.paragrafo_de_contexto(modelo.contexto)
		if contexto:
			corpo.insert(1 if corpo else 0, contexto)
	paragrafos = [
		*([apresentacao] if apresentacao else []),
		*corpo,
		*paragrafos_de(adicionais),
		*_sem_vazios(partes.get("fecho") or []),
	]
	return "\n\n".join(paragrafos)


def local_e_data(uel: dict, data=None) -> str:
	dia = redacao.data_por_extenso(getdate(data) if data else getdate())
	return f"{uel['cidade']}, {dia}." if uel.get("cidade") else f"{dia[0].upper()}{dia[1:]}."


def compor(rascunho: dict, fatos: dict | None, uel: dict, config: dict, data=None) -> dict:
	"""O documento inteiro a partir do rascunho já normalizado (`normalizar`)."""
	modelo = obter(rascunho.get("modelo"))
	dest = Destinatario.de(rascunho.get("destinatario"))
	efetivos, campos = resolver_campos(modelo, rascunho.get("campos") or {}, fatos, uel)
	ctx = Contexto(
		efetivos, dest, uel_nome=uel.get("nome") or "", rotulos={c.chave: c.rotulo for c in modelo.campos}
	)
	apresentacao = texto_da_apresentacao(rascunho.get("apresentacao") or modelo.apresentacao, config)
	corpo_sugerido = compor_corpo(modelo, ctx, apresentacao, rascunho.get("informacoes_adicionais") or "")
	sugeridos = {
		"assunto": modelo.assunto(ctx),
		"enderecamento": dest.enderecamento(),
		"saudacao": dest.saudacao(),
		"encerramento": cstr(config.get("encerramento_padrao")).strip() or "Atenciosamente,",
	}
	finais = {}
	for parte, sugerido in sugeridos.items():
		personalizado = rascunho.get(f"{parte}_personalizado")
		finais[parte] = cstr(rascunho.get(parte)).strip() if personalizado else sugerido
	livre = rascunho.get("modo") == LIVRE
	corpo = cstr(rascunho.get("corpo")).strip() if livre else corpo_sugerido
	return {
		"modelo": modelo,
		"campos": campos,
		"destinatario": dest,
		"sugeridos": sugeridos,
		**finais,
		"apresentacao": rascunho.get("apresentacao") or modelo.apresentacao,
		"corpo": corpo,
		"corpo_sugerido": corpo_sugerido,
		"corpo_editado": livre and not mesmo_texto(corpo, corpo_sugerido),
		"local_data": local_e_data(uel, data),
		"signatarios": [s for s in rascunho.get("signatarios") or [] if s.get("nome")],
	}


def pendencias(documento: dict) -> list[str]:
	"""O que impede a emissão, em frases para a pessoa."""
	faltas = []
	if not documento["destinatario"].preenchido:
		faltas.append("Preencha o nome da pessoa ou a entidade do destinatário.")
	if not cstr(documento["assunto"]).strip():
		faltas.append("Escreva o assunto.")
	if not cstr(documento["corpo"]).strip():
		faltas.append("O ofício está sem texto.")
	if not documento["signatarios"]:
		faltas.append("Escolha ao menos um signatário.")
	textos = " ".join(
		cstr(documento.get(k)) for k in ("assunto", "enderecamento", "saudacao", "corpo", "encerramento")
	)
	marcas = sorted(set(_PENDENCIA.findall(textos)))
	if marcas:
		faltas.append(f"Complete os trechos marcados: {', '.join(marcas)}.")
	return faltas


def apresentacao_valida(valor) -> str:
	return valor if valor in APRESENTACOES else ""
