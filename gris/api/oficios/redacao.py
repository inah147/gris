"""Português do ofício: datas, períodos, artigos, listas e acabamento das frases.

Tudo aqui é puro (sem banco), para os modelos montarem frases que se adaptam ao que foi
preenchido: valor vazio derruba a oração inteira, nunca deixa "no período de ," nem
variável à mostra.

Gênero aqui é sempre o **gramatical** de substantivos comuns ("Prefeitura", "Sítio",
"Acampamento"), para escolher artigo e contração. Gênero de pessoa nunca é deduzido: vem
só do pronome de tratamento escolhido (`destinatario`).
"""

from __future__ import annotations

import re
import unicodedata

from frappe.utils import cstr, get_datetime, getdate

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


# ------------------------------------------------------------------ datas e horários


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


def hora_de_texto(valor) -> str:
	"""'08:30' ou '08:30:00' → '8h30'; vazio ou inválido → ''."""
	m = re.match(r"^\s*(\d{1,2}):(\d{2})", cstr(valor))
	if not m:
		return ""
	hora, minuto = int(m.group(1)), int(m.group(2))
	if hora > 23 or minuto > 59:
		return ""
	return f"{hora}h{minuto:02d}" if minuto else f"{hora}h"


def dia_inteiro(inicio, termino) -> bool:
	"""Atividade sem horário (00:00 → 00:00 ou 23:59)."""
	inicio, termino = get_datetime(inicio), get_datetime(termino or inicio)
	return inicio.strftime("%H:%M") == "00:00" and termino.strftime("%H:%M") in ("00:00", "23:59")


def quando(inicio, termino=None, com_horario: bool = True) -> str:
	"""Adjunto de tempo pronto para entrar na frase.

	- um dia: 'no dia 5 de abril de 2027, das 8h às 17h'
	- vários: 'de 16 a 18 de abril de 2027, com início às 8h e término às 16h'
	"""
	if not inicio:
		return ""
	inicio = get_datetime(inicio)
	termino = get_datetime(termino) if termino else inicio
	horas = com_horario and not dia_inteiro(inicio, termino)
	if getdate(termino) <= getdate(inicio):
		texto = f"no dia {data_por_extenso(inicio)}"
		if horas:
			if termino > inicio:
				texto += f", das {horario(inicio)} às {horario(termino)}"
			else:
				texto += f", às {horario(inicio)}"
		return texto
	texto = f"de {periodo_por_extenso(inicio, termino)}"
	if horas:
		texto += f", com início às {horario(inicio)} e término às {horario(termino)}"
	return texto


def data_com_hora(data, hora="") -> str:
	"""'no dia 5 de abril de 2027, às 19h' (sem hora: só o dia)."""
	if not data:
		return ""
	texto = f"no dia {data_por_extenso(data)}"
	hora = hora_de_texto(hora)
	return f"{texto}, às {hora}" if hora else texto


# ------------------------------------------------------------------ listas e números


def juntar(itens, conjuncao: str = "e") -> str:
	"""'A', 'A e B', 'A, B e C'."""
	itens = [cstr(i).strip() for i in itens or [] if cstr(i).strip()]
	if len(itens) <= 1:
		return "".join(itens)
	return f"{', '.join(itens[:-1])} {conjuncao} {itens[-1]}"


def inteiro(valor) -> int:
	"""Número digitado ('32', ' 32 ', '32 jovens') → 32; sem número → 0."""
	m = re.search(r"\d+", cstr(valor))
	return int(m.group()) if m else 0


# ------------------------------------------------------------------ gênero gramatical


def _sem_acento(texto: str) -> str:
	return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


# Substantivos comuns que abrem nomes de lugar, órgão e atividade. A lista resolve os
# casos frequentes; o que não está aqui nem termina de forma clara fica sem artigo
# ("em Paranapiacaba", "realizará “Jamboree”"), que é sempre correto.
_FEMININOS = {
	"acao",
	"agencia",
	"area",
	"assembleia",
	"assessoria",
	"associacao",
	"atividade",
	"avenida",
	"base",
	"biblioteca",
	"cachoeira",
	"camara",
	"caminhada",
	"campanha",
	"capela",
	"casa",
	"catedral",
	"celebracao",
	"cerimonia",
	"chacara",
	"comissao",
	"companhia",
	"comunidade",
	"confraternizacao",
	"coordenacao",
	"coordenadoria",
	"corporacao",
	"defensoria",
	"delegacia",
	"diretoria",
	"divisao",
	"empresa",
	"entidade",
	"equipe",
	"escola",
	"estacao",
	"estrada",
	"excursao",
	"exposicao",
	"faculdade",
	"fazenda",
	"feira",
	"festa",
	"fundacao",
	"gerencia",
	"gincana",
	"guarda",
	"igreja",
	"ilha",
	"instituicao",
	"jornada",
	"lagoa",
	"livraria",
	"loja",
	"oficina",
	"organizacao",
	"ouvidoria",
	"palestra",
	"paroquia",
	"policia",
	"pousada",
	"praca",
	"praia",
	"prefeitura",
	"procuradoria",
	"promotoria",
	"quadra",
	"reserva",
	"represa",
	"reuniao",
	"rodovia",
	"rua",
	"secao",
	"secretaria",
	"sede",
	"serra",
	"sociedade",
	"subprefeitura",
	"superintendencia",
	"supervisao",
	"travessa",
	"trilha",
	"unidade",
	"universidade",
	"vara",
	"viagem",
	"visita",
}
_MASCULINOS = {
	"acampamento",
	"acantonamento",
	"auditorio",
	"bairro",
	"batalhao",
	"bazar",
	"bosque",
	"cartorio",
	"centro",
	"clube",
	"colegio",
	"comando",
	"conselho",
	"curso",
	"departamento",
	"destacamento",
	"encontro",
	"estadio",
	"evento",
	"forum",
	"gabinete",
	"ginasio",
	"grupamento",
	"grupo",
	"hospital",
	"hotel",
	"instituto",
	"jamboree",
	"largo",
	"mercado",
	"ministerio",
	"municipio",
	"museu",
	"mutirao",
	"nucleo",
	"parque",
	"passeio",
	"posto",
	"pronto-socorro",
	"quartel",
	"restaurante",
	"salao",
	"seminario",
	"servico",
	"setor",
	"sitio",
	"supermercado",
	"teatro",
	"tribunal",
	"zoologico",
}


def genero(nome: str) -> str | None:
	"""'m', 'f' ou None, pelo primeiro substantivo do nome (gênero gramatical)."""
	palavra = _sem_acento(cstr(nome).strip().split(" ")[0] if cstr(nome).strip() else "").lower()
	palavra = palavra.strip(".,;:“”\"'()")
	if not palavra:
		return None
	if palavra in _FEMININOS:
		return "f"
	if palavra in _MASCULINOS:
		return "m"
	return None


def com_artigo(nome: str) -> str:
	"""'o Acampamento de Outono', 'a Prefeitura de X'; sem gênero claro, o nome puro."""
	nome = cstr(nome).strip()
	g = genero(nome)
	if not nome or not g:
		return nome
	return f"{'o' if g == 'm' else 'a'} {nome}"


_CONTRACOES = {
	("de", "m"): "do",
	("de", "f"): "da",
	("em", "m"): "no",
	("em", "f"): "na",
	("a", "m"): "ao",
	("a", "f"): "à",
	("por", "m"): "pelo",
	("por", "f"): "pela",
}


def com_preposicao(preposicao: str, nome: str) -> str:
	"""'de' + 'Prefeitura de X' → 'da Prefeitura de X'; sem gênero claro, 'de Paranapiacaba'.

	Com "a" e sem gênero claro, vira "a" pura ('a Fulano'), aceitável em nome próprio.
	"""
	nome = cstr(nome).strip()
	if not nome:
		return ""
	g = genero(nome)
	if g:
		return f"{_CONTRACOES[(preposicao, g)]} {nome}"
	return f"{preposicao} {nome}"


# ------------------------------------------------------------------ acabamento


def trecho(texto) -> str:
	"""Texto digitado pronto para entrar no meio da frase: uma linha, sem ponto final e
	com a inicial minúscula (a não ser em sigla ou nome próprio de duas maiúsculas)."""
	texto = " ".join(cstr(texto).split()).strip()
	texto = texto.rstrip(" .;:")
	if len(texto) > 1 and texto[0].isupper() and texto[1].islower() and not _parece_nome_proprio(texto):
		texto = texto[0].lower() + texto[1:]
	return texto


# Palavras que abrem um trecho e são nome próprio: a inicial maiúscula fica.
_NOMES_PROPRIOS_COMUNS = {"Santo", "São", "Santa", "Brasil", "Rua", "Avenida", "Praça", "Estrada"}


def _parece_nome_proprio(texto: str) -> bool:
	primeira = texto.split(" ")[0]
	return primeira in _NOMES_PROPRIOS_COMUNS


def paragrafo(texto) -> str:
	"""Texto digitado como parágrafo: inicial maiúscula e pontuação final."""
	texto = cstr(texto).strip()
	if not texto:
		return ""
	texto = texto[0].upper() + texto[1:]
	if texto[-1] not in ".!?:)":
		texto += "."
	return texto


def frase(*partes) -> str:
	"""Junta os pedaços (ignorando os vazios), limpa e fecha com ponto.

	Use para orações opcionais: ``frase("Comunicamos", quando and f", {quando}", ...)``.
	"""
	texto = "".join(cstr(p) for p in partes if p)
	return paragrafo(limpar(texto))


_ESPACOS = re.compile(r"[ \t]{2,}")
_ESPACO_ANTES = re.compile(r"\s+([,.;:!?])")
_VIRGULAS = re.compile(r",\s*,+")
_PONTOS = re.compile(r"(?<!\.)\.\s*\.(?!\.)")
_VIRGULA_PONTO = re.compile(r",\s*\.")


def limpar(texto: str) -> str:
	"""Espaços duplos, espaço antes de pontuação, vírgula dobrada, ', .' e '..'."""
	texto = cstr(texto)
	texto = _ESPACOS.sub(" ", texto)
	texto = _ESPACO_ANTES.sub(r"\1", texto)
	texto = _VIRGULAS.sub(",", texto)
	texto = _VIRGULA_PONTO.sub(".", texto)
	texto = _PONTOS.sub(".", texto)
	return texto.strip()


def linha(texto) -> str:
	"""Uma linha só (quebra no meio de um valor abriria outro parágrafo)."""
	return " ".join(cstr(texto).split())


_ARTIGO_NO_INICIO = re.compile(r"^(o|a|os|as)\s+(.*)$", re.IGNORECASE | re.DOTALL)
_CONTRACOES_DO_ARTIGO = {
	"de": {"o": "do", "a": "da", "os": "dos", "as": "das"},
	"em": {"o": "no", "a": "na", "os": "nos", "as": "nas"},
	"a": {"o": "ao", "a": "à", "os": "aos", "as": "às"},
	"por": {"o": "pelo", "a": "pela", "os": "pelos", "as": "pelas"},
}


def apos(preposicao: str, texto: str) -> str:
	"""Preposição + texto digitado, contraindo o artigo que ele já traz.

	'de' + 'a doação de lonas' → 'da doação de lonas'; 'a' + 'os horários' → 'aos horários';
	'de' + 'materiais' → 'de materiais'.
	"""
	texto = cstr(texto).strip()
	if not texto:
		return ""
	m = _ARTIGO_NO_INICIO.match(texto)
	if m:
		artigo = m.group(1).lower()
		return f"{_CONTRACOES_DO_ARTIGO[preposicao][artigo]} {m.group(2)}"
	return f"{preposicao} {texto}"


def nome(texto) -> str:
	"""Nome digitado (lugar, atividade, instituição): uma linha, sem ponto final, caixa intacta."""
	return linha(texto).rstrip(" .;:")
