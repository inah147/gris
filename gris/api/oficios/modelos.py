"""Modelos de ofício, em código.

Cada modelo diz: categoria, título, a apresentação institucional sugerida, os campos que o
formulário mostra (os do grupo "atividade" são preenchidos pela atividade vinculada e
podem ser trocados), o assunto sugerido e como compor o corpo. Não há tela de
configuração de modelos (pedido §8): mudar um texto é mudar este arquivo.

Regras que valem para todos (ver `composicao.Contexto`):

- valor vazio derruba a oração inteira; nunca sobra "no período de ," nem variável;
- os fatos da atividade aparecem uma vez só (o parágrafo de contexto usa o que sobrou);
- quantidades, prazos, contrapartidas e documentos só entram quando informados;
- "Informações adicionais" entram como parágrafo corrido antes do fecho (composição).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from gris.api.oficios import publico
from gris.api.oficios.redacao import apos, com_artigo, com_preposicao, frase

if TYPE_CHECKING:
	from gris.api.oficios.composicao import Contexto

COMPLETA, RESUMIDA, SEM = "Completa", "Resumida", "Sem"
APRESENTACOES = (COMPLETA, RESUMIDA, SEM)

CATEGORIAS = (
	("comunicacoes", "Comunicações institucionais"),
	("espacos", "Espaços e autorizações"),
	("apoio", "Apoio e recursos"),
	("relacionamento", "Relacionamento institucional"),
	("personalizado", "Personalizado"),
)

GENERICO = "generico"


@dataclass(frozen=True)
class Campo:
	chave: str
	rotulo: str
	tipo: str = "linha"  # linha, texto, data, hora, numero, sim
	ajuda: str = ""
	fato: str | None = None  # fato da atividade que sugere o valor
	grupo: str = "modelo"  # "atividade" fica no bloco da atividade
	largura: str = "inteira"  # inteira, meia, terco
	se: str | None = None  # só aparece com este campo "sim" ligado

	def para_tela(self) -> dict:
		return {
			"chave": self.chave,
			"rotulo": self.rotulo,
			"tipo": self.tipo,
			"ajuda": self.ajuda,
			"grupo": self.grupo,
			"largura": self.largura,
			"se": self.se,
			"da_atividade": bool(self.fato),
		}


@dataclass(frozen=True)
class Modelo:
	chave: str
	titulo: str
	categoria: str
	descricao: str
	icone: str
	compor: Callable[[Contexto], dict]
	assunto: Callable[[Contexto], str]
	campos: tuple[Campo, ...] = field(default_factory=tuple)
	apresentacao: str = COMPLETA
	permite_apoio: bool = False
	contexto: str | None = None  # substantivo do parágrafo de contexto ("Esta solicitação…")

	def para_tela(self) -> dict:
		return {
			"chave": self.chave,
			"titulo": self.titulo,
			"categoria": self.categoria,
			"descricao": self.descricao,
			"icone": self.icone,
			"apresentacao": self.apresentacao,
			"permite_apoio": self.permite_apoio,
		}


# ------------------------------------------------------------------ campos comuns


def _c(*args, **kwargs) -> Campo:
	return Campo(*args, **kwargs)


EVENTO = _c(
	"evento",
	"Atividade ou iniciativa",
	fato="atividade",
	grupo="atividade",
	ajuda="Ex.: Acampamento de Outono",
)
QUANDO = _c("quando", "Quando", fato="quando", grupo="atividade", ajuda="Ex.: de 16 a 18 de abril de 2027")
LOCAL = _c(
	"local",
	"Local",
	fato="local",
	grupo="atividade",
	ajuda="Ex.: Sítio Recanto das Araucárias, Estrada do Cafezal, km 4, Ribeirão Pires \u2013 SP",
)
JOVENS = _c(
	"qtd_jovens", "Crianças e jovens", "numero", fato="qtd_jovens", grupo="atividade", largura="terco"
)
ADULTOS = _c("qtd_adultos", "Adultos", "numero", fato="qtd_adultos", grupo="atividade", largura="terco")
PUBLICO = _c(
	"publico",
	"Faixa etária",
	fato="publico",
	grupo="atividade",
	ajuda="Sai das seções da atividade. Ex.: crianças e jovens de 6,5 a 14 anos",
)
OBJETIVO = _c(
	"objetivo",
	"Objetivo",
	grupo="atividade",
	ajuda="Complete a frase “terá como objetivo…”. Ex.: proporcionar vivência em contato com a natureza",
)
RESPONSAVEL = _c(
	"responsavel",
	"Contato durante a atividade",
	fato="responsavel",
	grupo="atividade",
	ajuda="Ex.: Marina Lopes, telefone (11) 99999-0000",
)
SOLICITAR_APOIO = _c("solicitar_apoio", "Solicitar apoio ou acompanhamento", "sim")
APOIO = _c(
	"apoio",
	"Apoio solicitado",
	"texto",
	se="solicitar_apoio",
	ajuda="Complete a frase “gostaríamos de solicitar…”. Ex.: uma vistoria prévia da área de camping",
)

ATIVIDADE_COMPLETA = (EVENTO, QUANDO, LOCAL, JOVENS, ADULTOS, PUBLICO, OBJETIVO)


def _texto(chave, rotulo, ajuda="Escreva como deve sair no ofício, em frases completas.", **kw) -> Campo:
	return _c(chave, rotulo, "texto", ajuda=ajuda, **kw)


# ------------------------------------------------------------------ comunicações


def _p1_comunicacao(c: Contexto, inicio: str, verbo_do_evento: str = "realizará") -> str:
	"""'Comunicamos que o Grupo … realizará o Acampamento…, de 16 a 18…, no Sítio…'."""
	evento = c.evento() or "uma atividade escoteira"
	c.usar("evento", "quando", "local")
	return frase(inicio, f" {verbo_do_evento} {evento}", c.virgula(c.quando()), c.virgula(c.local()))


def _participacao(c: Contexto) -> str:
	"""'A atividade contará com a participação de aproximadamente 32 …, acompanhados por 9 …,
	e terá como objetivo …' — só com o que foi informado."""
	jovens, adultos, objetivo = c.jovens(), c.adultos(), c.t("objetivo")
	c.usar("qtd_jovens", "qtd_adultos", "publico", "objetivo")
	partes = []
	if jovens:
		aprox = "aproximadamente " if c.num("qtd_jovens") else ""
		acompanhados = f", {publico.acompanhados(jovens)} por {adultos or publico.ADULTOS}"
		partes.append(f"contará com a participação de {aprox}{jovens}{acompanhados}")
	elif adultos:
		partes.append(f"contará com a participação de {adultos}")
	if objetivo:
		partes.append(f"terá como objetivo {objetivo}")
	if not partes:
		return ""
	if len(partes) == 2:
		return frase(f"A atividade {partes[0]}, e {partes[1]}")
	return frase(f"A atividade {partes[0]}")


def _contato(c: Contexto) -> str:
	c.usar("responsavel")
	responsavel = c.n("responsavel")
	return frase(f"Durante a atividade, o contato responsável será {responsavel}") if responsavel else ""


def _apoio(c: Contexto, para_que: str, motivo: str = "da atividade") -> str:
	if not c.sim("solicitar_apoio"):
		return ""
	# Ligado sem dizer o quê: o trecho fica marcado e segura a emissão.
	apoio = c.exigir("apoio")
	return frase(
		f"Considerando as características {motivo}, gostaríamos de solicitar, conforme a disponibilidade "
		f"{c.dest.de_quem()}, {apoio}, contribuindo para {para_que}"
	)


def _com_apoio(c: Contexto) -> bool:
	return c.sim("solicitar_apoio")


def _assunto_com_apoio(c: Contexto, base: str) -> str:
	return f"{base} e solicitação de apoio" if _com_apoio(c) else base


def _seguranca(c: Contexto) -> dict:
	corpo = [
		_p1_comunicacao(c, f"Comunicamos que {c.o_grupo}"),
		_participacao(c),
		*c.paragrafos("caracteristicas"),
		*c.paragrafos("seguranca_info"),
		_contato(c),
	]
	if _com_apoio(c):
		corpo.append(_apoio(c, "a segurança dos participantes e a adequada realização da programação"))
	else:
		corpo.append(
			frase(
				f"Encaminhamos esta comunicação para ciência {c.dest.de_quem()}, contribuindo para a segurança "
				"e a adequada realização da atividade"
			)
		)
	return {
		"corpo": corpo,
		"fecho": [
			"Permanecemos à disposição para fornecer informações complementares e atender a eventuais orientações."
		],
	}


def _saude(c: Contexto) -> dict:
	evento = c.evento() or "uma atividade escoteira"
	c.usar("evento", "quando", "local", "qtd_jovens", "qtd_adultos", "publico")
	participantes = c.participantes()
	p1 = frase(
		f"Comunicamos a realização {apos('de', evento)}",
		c.virgula(c.quando()),
		c.virgula(c.local()),
		participantes and f", com a participação de {participantes}",
	)
	objetivo = c.t("objetivo")
	c.usar("objetivo")
	corpo = [
		p1,
		frase(f"A atividade tem como objetivo {objetivo}") if objetivo else "",
		*c.paragrafos("caracteristicas"),
		*c.paragrafos("saude_info"),
		*c.paragrafos("estrutura"),
		_contato(c),
	]
	if _com_apoio(c):
		corpo.append(_apoio(c, "a prevenção e o pronto atendimento de eventuais intercorrências de saúde"))
	else:
		corpo.append(
			frase(
				f"Considerando as características da atividade, encaminhamos esta comunicação para conhecimento "
				f"{c.dest.de_quem()} e, quando pertinente, para receber orientações relativas à prevenção e ao "
				"atendimento de eventuais intercorrências de saúde"
			)
		)
	return {
		"corpo": corpo,
		"fecho": ["Permanecemos à disposição para esclarecimentos e informações adicionais."],
	}


def _bombeiros(c: Contexto) -> dict:
	evento = c.evento() or "uma atividade escoteira"
	c.usar("evento", "quando", "local", "qtd_jovens", "qtd_adultos", "publico")
	participantes = c.participantes()
	p1 = frase(
		f"Comunicamos que realizaremos {evento}",
		c.virgula(c.quando()),
		c.virgula(c.local()),
		participantes and f", envolvendo {participantes}",
	)
	programacao = c.t("programacao")
	c.usar("programacao", "objetivo")
	objetivo = c.t("objetivo")
	corpo = [
		p1,
		frase(
			f"A programação contempla {programacao}, sob acompanhamento de adultos voluntários responsáveis"
		)
		if programacao
		else "",
		frase(f"A atividade tem como objetivo {objetivo}") if objetivo else "",
		*c.paragrafos("condicoes_local"),
		*c.paragrafos("prevencao"),
		frase(f"Como estrutura de segurança, contaremos com {c.t('estrutura')}") if c.t("estrutura") else "",
		_contato(c),
	]
	if _com_apoio(c):
		corpo.append(_apoio(c, "a prevenção de acidentes e a segurança dos participantes"))
		fecho = [
			"Permanecemos à disposição para alinhar os detalhes e fornecer as informações complementares necessárias."
		]
	else:
		corpo.append(
			frase(
				f"Encaminhamos esta comunicação para conhecimento {c.dest.de_quem()}, colocando-nos à disposição "
				"para receber orientações relacionadas à prevenção de acidentes e à segurança dos participantes"
			)
		)
		fecho = []
	return {"corpo": corpo, "fecho": fecho}


def _outras_autoridades(c: Contexto) -> dict:
	descricao = c.t("descricao_comunicacao")
	evento = c.evento()
	if descricao:
		p1 = frase(f"Por meio deste, comunicamos a {c.dest.tratamento_direto()} {descricao}")
	elif evento:
		c.usar("evento", "quando", "local")
		p1 = frase(
			f"Por meio deste, comunicamos a {c.dest.tratamento_direto()} a realização {apos('de', evento)}",
			c.virgula(c.quando()),
			c.virgula(c.local()),
		)
	else:
		p1 = frase(
			f"Por meio deste, comunicamos a {c.dest.tratamento_direto()} {c.marca('descricao_comunicacao')}"
		)
	objetivo, contexto = c.t("objetivo"), c.t("contexto_comunicacao")
	c.usar("objetivo")
	if objetivo and contexto:
		p2 = frase(f"A iniciativa tem como objetivo {objetivo} e será desenvolvida {contexto}")
	elif objetivo:
		p2 = frase(f"A iniciativa tem como objetivo {objetivo}")
	elif contexto:
		p2 = frase(f"A iniciativa será desenvolvida {contexto}")
	else:
		p2 = ""
	corpo = [p1, p2]
	if _com_apoio(c):
		corpo.append(_apoio(c, "a adequada realização da iniciativa", motivo="da iniciativa"))
		fecho = ["Permanecemos à disposição para eventuais esclarecimentos."]
	else:
		fecho = [
			"Encaminhamos as presentes informações para ciência e permanecemos à disposição para eventuais esclarecimentos."
		]
	return {"corpo": corpo, "fecho": fecho}


def _assunto_outras(c: Contexto) -> str:
	base = _assunto_com_apoio(c, "Comunicação institucional")
	tema = c.n("assunto_comunicacao")
	return f"{base} \u2013 {tema}" if tema else base


def _resposta(c: Contexto) -> dict:
	numero, recebido, assunto = c.n("ref_numero"), c.data("ref_data"), c.t("ref_assunto")
	documento = c.t("ref_documento")
	respostas = c.paragrafos("resposta") or [c.marca("resposta")]
	p1 = frase(
		f"Em atenção ao Ofício nº {numero}" if numero else "Em atenção ao ofício recebido",
		recebido and f", recebido em {recebido}",
		assunto and f", referente {apos('a', assunto)}",
		documento and f", e considerando {documento}",
		", apresentamos as seguintes informações:" if respostas else ", apresentamos nossa resposta",
	)
	if respostas:
		p1 = p1.rstrip(".")
	return {"corpo": [p1, *respostas], "fecho": ["Permanecemos à disposição para eventuais esclarecimentos."]}


def _assunto_resposta(c: Contexto) -> str:
	numero = c.n("ref_numero")
	return f"Resposta ao Ofício nº {numero}" if numero else "Resposta a ofício recebido"


# ------------------------------------------------------------------ espaços e autorizações


def _espaco(c: Contexto) -> dict:
	espaco = c.exigir("espaco")
	finalidade = c.t("finalidade")
	evento = c.evento()
	c.usar("quando")
	if finalidade:
		para = f", com a finalidade de {finalidade}"
	elif evento:
		c.usar("evento")
		para = f", com a finalidade de realizar {evento}"
	else:
		para = ""
	p1 = frase(f"Solicitamos a autorização para utilização {apos('de', espaco)}", c.virgula(c.quando()), para)
	publico, objetivo = c.jovens(), c.t("objetivo")
	c.usar("qtd_jovens", "publico", "objetivo")
	p2 = frase(
		"A utilização do espaço contribuirá para o desenvolvimento de atividades educativas",
		publico and f" voltadas a {publico}",
		objetivo and f", promovendo {objetivo}",
	)
	recursos = c.t("recursos")
	return {
		"corpo": [
			p1,
			p2,
			*c.paragrafos("atividades_previstas"),
			frase(f"Para a utilização, gostaríamos de contar também com {recursos}") if recursos else "",
			"Comprometemo-nos a respeitar as normas de utilização do local, zelar pela conservação de suas "
			"instalações e adotar os cuidados necessários durante sua ocupação.",
		],
		"fecho": [
			frase(
				f"Agradecemos a atenção dispensada e contamos com a colaboração {c.dest.de_quem()} para a "
				"realização da iniciativa"
			)
		],
	}


def _assunto_espaco(c: Contexto) -> str:
	espaco = c.t("espaco")
	return (
		f"Solicitação de autorização para utilização {apos('de', espaco)}"
		if espaco
		else ("Solicitação de autorização para utilização de espaço")
	)


def _autorizacao(c: Contexto) -> dict:
	evento = c.evento() or "uma atividade escoteira"
	c.usar("evento", "quando", "local", "objetivo")
	objetivo = c.t("objetivo")
	necessaria = c.t("autorizacao_necessaria")
	return {
		"corpo": [
			frase(
				f"Solicitamos a autorização {c.dest.de_quem()} para a realização {apos('de', evento)}",
				c.virgula(c.quando()),
				c.virgula(c.local()),
			),
			frase(
				f"A iniciativa tem como objetivo {objetivo}, contribuindo para o desenvolvimento educacional e "
				"comunitário dos participantes"
			)
			if objetivo
			else "",
			frase(f"A autorização solicitada refere-se {apos('a', necessaria)}") if necessaria else "",
			*c.paragrafos("condicoes"),
			"Comprometemo-nos a observar as orientações e condições estabelecidas para sua realização.",
		],
		"fecho": [
			"Permanecemos à disposição para apresentar informações adicionais necessárias à avaliação da solicitação."
		],
	}


def _assunto_autorizacao(c: Contexto) -> str:
	evento = c.evento()
	return (
		f"Solicitação de autorização para realização {apos('de', evento)}"
		if evento
		else "Solicitação de autorização para realização de atividade"
	)


def _instituicao_da_visita(c: Contexto) -> str:
	return c.n("instituicao_visita") or c.dest.entidade


def _visita(c: Contexto) -> dict:
	instituicao = _instituicao_da_visita(c)
	if instituicao:
		instalacoes = f"às instalações {com_preposicao('de', instituicao)}"
	else:
		instalacoes = f"às instalações {c.dest.de_quem()}"
	c.usar("qtd_jovens", "qtd_adultos", "publico")
	participantes = c.participantes()
	data = c.data("data")
	tema = c.t("tema")
	objetivo = c.t("objetivo_educacional")
	return {
		"corpo": [
			frase(
				f"Gostaríamos de solicitar a possibilidade de realização de uma visita educativa {instalacoes}",
				data and f", preferencialmente no dia {data}",
				participantes and f", envolvendo {participantes}",
			),
			frase(
				"A visita tem como objetivo proporcionar aos jovens uma experiência de aprendizado",
				tema and f" relacionada {apos('a', tema)}",
				", permitindo conhecer de perto o trabalho desenvolvido por esta instituição",
			),
			frase(f"Com a visita, buscamos também {objetivo}") if objetivo else "",
		],
		"fecho": [
			"Estamos à disposição para adequar a programação às condições de funcionamento, às orientações e à "
			"disponibilidade da equipe responsável."
		],
	}


def _assunto_visita(c: Contexto) -> str:
	instituicao = _instituicao_da_visita(c)
	if not instituicao:
		return "Solicitação de visita educativa"
	if com_artigo(instituicao) != instituicao:
		return f"Solicitação de visita educativa {com_preposicao('a', instituicao)}"
	return f"Solicitação de visita educativa \u2013 {instituicao}"


# ------------------------------------------------------------------ apoio e recursos


def _apoio_institucional(c: Contexto) -> dict:
	evento = c.evento()
	objetivo = c.t("objetivo")
	c.usar("evento", "objetivo")
	apoio, impacto, prazo = c.t("apoio_solicitado"), c.t("impacto"), c.data("prazo")
	return {
		"corpo": [
			frase(
				f"Gostaríamos de solicitar o apoio {c.dest.de_quem()}",
				evento and f" para {evento}",
				objetivo and f", cujo objetivo é {objetivo}",
			),
			frase(f"Para viabilizar sua realização, buscamos a colaboração por meio {apos('de', apoio)}")
			if apoio
			else "",
			frase(
				f"Acreditamos que essa colaboração contribuirá significativamente para {impacto}, fortalecendo "
				"nosso trabalho educacional e comunitário"
			)
			if impacto
			else "",
			frase(f"Para que possamos nos organizar, pedimos, se possível, uma resposta até {prazo}")
			if prazo
			else "",
		],
		"fecho": [
			"Colocamo-nos à disposição para apresentar mais detalhes e avaliar conjuntamente as possibilidades de apoio."
		],
	}


def _assunto_apoio_institucional(c: Contexto) -> str:
	evento = c.evento()
	return f"Solicitação de apoio para {evento}" if evento else "Solicitação de apoio institucional"


def _doacao(c: Contexto) -> dict:
	materiais, finalidade, quantidades = c.exigir("materiais"), c.t("finalidade"), c.t("quantidades")
	beneficio, prazo, entrega = c.t("beneficio"), c.data("prazo"), c.t("entrega")
	return {
		"corpo": [
			frase(
				f"Solicitamos a colaboração {c.dest.de_quem()} por meio da doação",
				materiais and f" {apos('de', materiais)}",
				finalidade and f", para {finalidade}",
			),
			frase(f"As quantidades necessárias são: {quantidades}") if quantidades else "",
			frase(
				f"Os recursos recebidos contribuirão diretamente para {beneficio}, possibilitando a continuidade e "
				"o aprimoramento das ações educativas e comunitárias desenvolvidas pelo grupo"
			)
			if beneficio
			else "Os recursos recebidos possibilitarão a continuidade e o aprimoramento das ações educativas e "
			"comunitárias desenvolvidas pelo grupo.",
			frase(f"Se possível, gostaríamos de receber os materiais até {prazo}") if prazo else "",
			frase(f"Para a entrega, propomos {entrega}") if entrega else "",
		],
		"fecho": [
			"Agradecemos antecipadamente a atenção e permanecemos à disposição para esclarecer dúvidas ou "
			"apresentar informações adicionais sobre a destinação dos recursos."
		],
	}


def _assunto_doacao(c: Contexto) -> str:
	materiais = c.t("materiais")
	return f"Solicitação de doação {apos('de', materiais)}" if materiais else "Solicitação de doação"


def _patrocinio(c: Contexto) -> dict:
	entidade = c.dest.entidade
	if entidade and com_artigo(entidade) != entidade:
		masculino = com_artigo(entidade).startswith("o ")
		quem = f"{com_preposicao('de', entidade)} como {'patrocinador' if masculino else 'patrocinadora'}"
	else:
		quem = f"{c.dest.de_quem()} como {'patrocinadora' if c.dest.de_quem() == 'desta instituição' else 'patrocinador(a)'}"
	evento = c.evento()
	c.usar("evento", "objetivo", "publico", "qtd_jovens")
	objetivo, impacto = c.t("objetivo"), c.t("impacto")
	beneficiados = c.t("publico_beneficiado") or c.jovens()
	necessidades, contrapartidas = c.t("necessidades"), c.t("contrapartidas")
	return {
		"corpo": [
			frase(
				f"Gostaríamos de apresentar a oportunidade de participação {quem} {apos('de', evento or c.marca('evento'))}"
			),
			_objetivo_do_patrocinio(objetivo, beneficiados, impacto),
			frase(
				f"Buscamos apoio para {necessidades}, possibilitando ampliar o alcance e a qualidade das ações "
				"desenvolvidas"
			)
			if necessidades
			else "",
			frase(f"Como contrapartida, oferecemos {contrapartidas}") if contrapartidas else "",
		],
		"fecho": [
			"Estamos à disposição para apresentar o projeto detalhadamente e conversar sobre as possibilidades de "
			"colaboração."
		],
	}


def _objetivo_do_patrocinio(objetivo: str, beneficiados: str, impacto: str) -> str:
	if objetivo:
		partes = [
			p
			for p in (
				beneficiados and f"beneficiando {beneficiados}",
				impacto and f"contribuindo para {impacto}",
			)
			if p
		]
		return frase(f"A iniciativa tem como objetivo {objetivo}", partes and ", " + " e ".join(partes))
	partes = [
		p
		for p in (beneficiados and f"beneficiará {beneficiados}", impacto and f"contribuirá para {impacto}")
		if p
	]
	return frase("A iniciativa " + " e ".join(partes)) if partes else ""


def _assunto_patrocinio(c: Contexto) -> str:
	evento = c.evento()
	return f"Proposta de patrocínio para {evento}" if evento else "Proposta de patrocínio"


def _emprestimo(c: Contexto) -> dict:
	from gris.api.oficios.redacao import quando

	materiais, quantidades, finalidade = c.exigir("materiais"), c.t("quantidades"), c.t("finalidade")
	periodo = quando(c.v("retirada"), c.v("devolucao") or None, com_horario=False) if c.v("retirada") else ""
	if periodo:
		c.usar("quando")
	return {
		"corpo": [
			frase(
				"Solicitamos a possibilidade de empréstimo",
				materiais and f" {apos('de', materiais)}",
				periodo and f" para utilização {periodo}",
				finalidade and f", com a finalidade de {finalidade}",
			),
			frase(f"As quantidades necessárias são: {quantidades}") if quantidades else "",
			"Comprometemo-nos a zelar pela adequada utilização e conservação dos materiais disponibilizados, "
			"realizando sua devolução conforme as condições previamente acordadas.",
			*c.paragrafos("condicoes"),
		],
		"fecho": [
			"Agradecemos a atenção e permanecemos à disposição para alinhar os procedimentos de retirada, "
			"utilização e devolução."
		],
	}


def _assunto_emprestimo(c: Contexto) -> str:
	materiais = c.t("materiais")
	return (
		f"Solicitação de empréstimo {apos('de', materiais)}"
		if materiais
		else "Solicitação de empréstimo de materiais"
	)


def _transporte(c: Contexto) -> dict:
	c.usar("qtd_jovens", "qtd_adultos", "publico")
	participantes = c.participantes()
	data = c.data("data")
	origem, destino = c.n("origem"), c.n("destino")
	saida, retorno = c.hora("saida"), c.hora("retorno")
	finalidade = c.t("finalidade")
	evento = c.evento()
	if saida and retorno:
		horarios = f"A saída está prevista para as {saida} e o retorno, para as {retorno}."
	elif saida:
		horarios = f"A saída está prevista para as {saida}."
	elif retorno:
		horarios = f"O retorno está previsto para as {retorno}."
	else:
		horarios = ""
	if finalidade:
		p2 = frase(
			f"O transporte será utilizado para {finalidade}, contribuindo para a participação dos jovens nas "
			"atividades educativas promovidas pelo grupo"
		)
	elif evento:
		c.usar("evento")
		p2 = frase(
			f"O transporte será utilizado para a participação {apos('em', evento)}, contribuindo para a "
			"participação dos jovens nas atividades educativas promovidas pelo grupo"
		)
	else:
		p2 = ""
	return {
		"corpo": [
			frase(
				"Solicitamos a possibilidade de disponibilização de transporte",
				participantes and f" para {participantes}",
				data and f", no dia {data}",
				origem and f", com saída {com_preposicao('de', origem)}",
				destino
				and (
					f" e destino {com_preposicao('a', destino)}"
					if origem
					else f", com destino {com_preposicao('a', destino)}"
				),
			),
			horarios,
			p2,
		],
		"fecho": [
			"Estamos à disposição para apresentar os horários, itinerários e demais informações necessárias à "
			"avaliação da solicitação."
		],
	}


def _servicos(c: Contexto) -> dict:
	servico, finalidade, impacto = c.exigir("servico"), c.t("finalidade"), c.t("impacto")
	c.usar("quando", "local")
	quando, local = c.quando(), c.local()
	quando_local = (
		frase("O serviço seria necessário", quando and f" {quando}", local and f", {local}")
		if quando or local
		else ""
	)
	return {
		"corpo": [
			frase(
				f"Solicitamos a colaboração {c.dest.de_quem()} na prestação",
				servico and f" {apos('de', servico)}",
				finalidade and f", destinada a {finalidade}",
			),
			quando_local,
			frase(
				f"Esse apoio contribuirá para {impacto}, possibilitando o desenvolvimento das atividades e "
				"iniciativas promovidas pelo grupo"
			)
			if impacto
			else "",
			*c.paragrafos("especificacoes"),
		],
		"fecho": [
			"Permanecemos à disposição para apresentar detalhes sobre a demanda e alinhar as condições de atendimento."
		],
	}


def _assunto_servicos(c: Contexto) -> str:
	servico = c.t("servico")
	return f"Solicitação de apoio com {servico}" if servico else "Solicitação de serviço"


# ------------------------------------------------------------------ relacionamento


def _com_quem(c: Contexto) -> str:
	"""'com a Prefeitura de X', 'com esta instituição', 'com Vossa Senhoria'."""
	entidade = c.dest.entidade
	if entidade:
		artigo = com_artigo(entidade)
		return f"com {artigo}" if artigo != entidade else "com esta instituição"
	return f"com {c.dest.tratamento_direto()}"


def _parceria(c: Contexto) -> dict:
	tema, areas = c.t("tema"), c.t("areas")
	objetivos, beneficios = c.t("objetivos"), c.t("beneficios")
	return {
		"corpo": [
			frase(
				f"Gostaríamos de manifestar nosso interesse no estabelecimento de uma parceria {_com_quem(c)}, "
				"considerando a convergência entre nossas áreas de atuação",
				tema and f" e os objetivos relacionados {apos('a', tema)}",
			),
			frase(
				f"Identificamos oportunidades de colaboração em iniciativas voltadas {apos('a', areas)}, que poderão "
				"contribuir para o desenvolvimento dos jovens e para o fortalecimento de ações em benefício da comunidade"
			)
			if areas
			else "",
			frase(f"Com a parceria, buscamos {objetivos}") if objetivos else "",
			frase(f"Entre os benefícios esperados, destacamos {beneficios}") if beneficios else "",
			*c.paragrafos("proposta"),
		],
		"fecho": [
			"Gostaríamos de propor um diálogo para avaliar as possibilidades de atuação conjunta e construir uma "
			"parceria que gere benefícios mútuos."
		],
	}


def _convite(c: Contexto) -> dict:
	evento = c.evento_exigido()
	c.usar("evento", "local", "objetivo", "quando")
	data, hora = c.data("data"), c.hora("hora")
	quando = f"no dia {data}" + (f", às {hora}" if hora else "") if data else c.t("quando")
	objetivo, publico = c.t("objetivo"), c.t("publico_evento")
	realizado = "realizado" if evento.startswith("o ") else "realizada"
	detalhes = [p for p in (quando, c.local()) if p]
	p1 = frase(
		f"Temos a satisfação de convidar {c.dest.tratamento_direto()} para participar {apos('de', evento)}",
		detalhes and f", que será {realizado} " + ", ".join(detalhes),
	)
	if objetivo and publico:
		p2 = frase(
			f"A iniciativa tem como objetivo {objetivo} e contará com a participação {apos('de', publico)}"
		)
	elif objetivo:
		p2 = frase(f"A iniciativa tem como objetivo {objetivo}")
	elif publico:
		p2 = frase(f"A iniciativa contará com a participação {apos('de', publico)}")
	else:
		p2 = ""
	presenca = "Sua presença" if c.dest.nome else "A presença de representantes desta instituição"
	confirmacao = ""
	if c.sim("confirmar"):
		prazo, forma = c.data("confirmacao_prazo"), c.t("confirmacao_forma")
		confirmacao = frase(
			"Pedimos, por gentileza, a confirmação de presença",
			prazo and f" até {prazo}",
			forma and f", {forma}",
		)
	return {
		"corpo": [p1, p2],
		"fecho": [
			f"{presenca} será motivo de grande satisfação para nosso grupo e contribuirá para o fortalecimento das "
			"relações institucionais e comunitárias.",
			confirmacao,
		],
	}


def _assunto_convite(c: Contexto) -> str:
	evento = c.evento()
	return f"Convite para {evento}" if evento else "Convite institucional"


def _reuniao(c: Contexto) -> dict:
	assunto, objetivo = c.t("assunto_reuniao"), c.t("objetivo_reuniao")
	participantes, data, modalidade = c.t("participantes_reuniao"), c.data("data_sugerida"), c.t("modalidade")
	com = (
		"com representantes desta instituição"
		if c.dest.entidade or not c.dest.nome
		else f"com {c.dest.tratamento_direto()}"
	)
	if data and modalidade:
		sugestao = frase(f"Como sugestão, propomos o dia {data}, {modalidade}")
	elif data:
		sugestao = frase(f"Como sugestão, propomos o dia {data}")
	elif modalidade:
		sugestao = frase(f"Propomos que a reunião ocorra {modalidade}")
	else:
		sugestao = ""
	return {
		"corpo": [
			frase(
				f"Gostaríamos de solicitar o agendamento de uma reunião {com}",
				assunto and f" para tratar {apos('de', assunto)}",
			),
			frase(
				f"O encontro tem como objetivo {objetivo}, possibilitando a troca de informações e a avaliação de "
				"oportunidades de colaboração"
			)
			if objetivo
			else "O encontro possibilitará a troca de informações e a avaliação de oportunidades de colaboração.",
			frase(f"Sugerimos a participação {apos('de', participantes)}") if participantes else "",
			sugestao,
		],
		"fecho": [
			"Permanecemos à disposição para adequar a reunião à disponibilidade da equipe responsável."
		],
	}


def _agradecimento(c: Contexto) -> dict:
	contribuicao, resultado = c.t("contribuicao"), c.t("resultado")
	evento = c.evento()
	c.usar("evento")
	return {
		"corpo": [
			frase(
				f"Em nome {com_preposicao('de', c.uel_nome) if c.uel_nome else 'de nosso grupo'}, expressamos nosso "
				f"agradecimento pelo apoio prestado {c.dest.por_quem()}",
				evento and f" {apos('a', evento)}",
				contribuicao and f", por meio {apos('de', contribuicao)}",
			),
			frase(
				f"Sua colaboração foi importante para {resultado}, fortalecendo nosso compromisso com a educação dos "
				"jovens e o desenvolvimento da comunidade"
			)
			if resultado
			else "Sua colaboração fortaleceu nosso compromisso com a educação dos jovens e o desenvolvimento da "
			"comunidade.",
		],
		"fecho": [
			"Reiteramos nosso reconhecimento e esperamos contar com novas oportunidades de colaboração no futuro."
		],
	}


def _assunto_agradecimento(c: Contexto) -> str:
	evento = c.evento()
	return f"Agradecimento pelo apoio {apos('a', evento)}" if evento else "Agradecimento pelo apoio recebido"


def _informacoes(c: Contexto) -> dict:
	informacoes, contexto, objetivo, prazo = (
		c.exigir("informacoes"),
		c.t("contexto_informacoes"),
		c.t("objetivo_informacoes"),
		c.data("prazo"),
	)
	return {
		"corpo": [
			frase(
				"Solicitamos, por meio deste, informações",
				informacoes and f" referentes {apos('a', informacoes)}",
				contexto and f", considerando {contexto}",
			),
			frase(f"As informações solicitadas contribuirão para {objetivo}") if objetivo else "",
			frase(f"Se possível, gostaríamos de receber a resposta até {prazo}") if prazo else "",
		],
		"fecho": [
			"Agradecemos antecipadamente a atenção e permanecemos à disposição para prestar esclarecimentos "
			"adicionais, caso necessário."
		],
	}


def _assunto_informacoes(c: Contexto) -> str:
	tema = c.t("tema_informacoes")
	return f"Solicitação de informações sobre {tema}" if tema else "Solicitação de informações"


# ------------------------------------------------------------------ personalizado


def _generico(c: Contexto) -> dict:
	return {"corpo": c.paragrafos("texto", pontuar=False) or [c.marca("texto")], "fecho": []}


# ------------------------------------------------------------------ registro


def _fixo(texto: str) -> Callable[[Contexto], str]:
	return lambda _c: texto


MODELOS: tuple[Modelo, ...] = (
	# Comunicações institucionais
	Modelo(
		"seguranca_publica",
		"Comunicação à segurança pública",
		"comunicacoes",
		"Polícia Militar, Guarda Municipal: avisa da atividade e, se quiser, pede apoio.",
		"shield",
		_seguranca,
		lambda c: _assunto_com_apoio(c, "Comunicação de realização de atividade escoteira"),
		(
			*ATIVIDADE_COMPLETA,
			RESPONSAVEL,
			_texto("caracteristicas", "Características da atividade"),
			_texto("seguranca_info", "Informações relevantes para a segurança"),
			SOLICITAR_APOIO,
			APOIO,
		),
		permite_apoio=True,
	),
	Modelo(
		"orgaos_de_saude",
		"Comunicação a órgãos de saúde",
		"comunicacoes",
		"UBS, hospital, SAMU: avisa da atividade e pede orientações.",
		"heart-pulse",
		_saude,
		lambda c: _assunto_com_apoio(c, "Comunicação de atividade escoteira"),
		(
			*ATIVIDADE_COMPLETA,
			RESPONSAVEL,
			_texto("caracteristicas", "Características da atividade"),
			_texto("saude_info", "Informações relevantes para o atendimento de saúde"),
			_texto("estrutura", "Estrutura de apoio disponível"),
			SOLICITAR_APOIO,
			APOIO,
		),
		permite_apoio=True,
	),
	Modelo(
		"corpo_de_bombeiros",
		"Comunicação ao Corpo de Bombeiros",
		"comunicacoes",
		"Programação, local e estrutura de segurança, com pedido de orientação.",
		"flame",
		_bombeiros,
		lambda c: _assunto_com_apoio(c, "Comunicação de atividade escoteira"),
		(
			*ATIVIDADE_COMPLETA,
			RESPONSAVEL,
			_c(
				"programacao",
				"Atividades previstas",
				"texto",
				fato="descricao",
				ajuda="Complete a frase “a programação contempla…”. Ex.: montagem de barracas, trilha de 3 km e fogueira controlada",
			),
			_texto("condicoes_local", "Características e condições do local"),
			_texto("prevencao", "Informações para prevenção de acidentes"),
			_c(
				"estrutura",
				"Estrutura de segurança",
				ajuda="Complete a frase “contaremos com…”. Ex.: dois extintores e kit de primeiros socorros",
			),
			SOLICITAR_APOIO,
			APOIO,
		),
		permite_apoio=True,
	),
	Modelo(
		"outras_autoridades",
		"Comunicação a outras autoridades",
		"comunicacoes",
		"Prefeitura, Conselho Tutelar, Defesa Civil: comunica uma iniciativa.",
		"landmark",
		_outras_autoridades,
		_assunto_outras,
		(
			EVENTO,
			QUANDO,
			LOCAL,
			OBJETIVO,
			_c(
				"assunto_comunicacao",
				"Tema da comunicação",
				ajuda="Entra no assunto. Ex.: campanha do agasalho",
			),
			_c(
				"descricao_comunicacao",
				"O que será comunicado",
				"texto",
				ajuda="Complete a frase “comunicamos a esta instituição…”. Ex.: a realização de uma campanha do agasalho no bairro",
			),
			_c(
				"contexto_comunicacao",
				"Como será desenvolvida",
				ajuda="Complete a frase “será desenvolvida…”. Ex.: em parceria com as escolas do bairro, durante junho",
			),
			SOLICITAR_APOIO,
			APOIO,
		),
		permite_apoio=True,
	),
	Modelo(
		"resposta",
		"Resposta a ofício",
		"comunicacoes",
		"Responde a um ofício recebido, citando número e data.",
		"reply",
		_resposta,
		_assunto_resposta,
		(
			_c("ref_numero", "Número do ofício recebido", largura="meia", ajuda="Ex.: 45/2027"),
			_c("ref_data", "Recebido em", "data", largura="meia"),
			_c(
				"ref_assunto", "Assunto do ofício recebido", ajuda="Ex.: o uso da praça para o desfile cívico"
			),
			_texto("resposta", "Resposta"),
			_c(
				"ref_documento",
				"Documento de referência",
				ajuda="Opcional. Ex.: a Lei Municipal nº 10.666/2023",
			),
		),
		apresentacao=SEM,
	),
	# Espaços e autorizações
	Modelo(
		"uso_de_espaco",
		"Utilização de espaço público ou privado",
		"espacos",
		"Pede para usar quadra, praça, salão ou área de outra instituição.",
		"map-pin",
		_espaco,
		_assunto_espaco,
		(
			EVENTO,
			_c(
				"quando",
				"Período de utilização",
				fato="quando",
				grupo="atividade",
				ajuda="Ex.: de 16 a 18 de abril de 2027",
			),
			JOVENS,
			PUBLICO,
			OBJETIVO,
			_c("espaco", "Espaço solicitado", ajuda="Ex.: a quadra poliesportiva da EMEF Vila Nova"),
			_c(
				"finalidade",
				"Finalidade",
				ajuda="Complete a frase “com a finalidade de…”. Ex.: realizar nossa gincana de primavera",
			),
			_texto("atividades_previstas", "Atividades previstas"),
			_c(
				"recursos",
				"Recursos ou instalações necessários",
				ajuda="Ex.: acesso aos banheiros e a um ponto de energia",
			),
		),
		contexto="solicitação",
	),
	Modelo(
		"autorizacao",
		"Autorização para realização de atividade",
		"espacos",
		"Pede autorização para realizar uma atividade num local ou trajeto.",
		"file-check",
		_autorizacao,
		_assunto_autorizacao,
		(
			EVENTO,
			QUANDO,
			LOCAL,
			JOVENS,
			ADULTOS,
			PUBLICO,
			OBJETIVO,
			_c(
				"autorizacao_necessaria",
				"Autorização necessária",
				ajuda="Complete a frase “a autorização refere-se a…”. Ex.: o uso da trilha do parque fora do horário de visitação",
			),
			_texto("condicoes", "Condições específicas"),
		),
		contexto="solicitação",
	),
	Modelo(
		"visita",
		"Visita institucional",
		"espacos",
		"Pede uma visita educativa às instalações de uma instituição.",
		"building-2",
		_visita,
		_assunto_visita,
		(
			JOVENS,
			ADULTOS,
			PUBLICO,
			_c(
				"instituicao_visita",
				"Instituição ou local da visita",
				ajuda="Em branco, usa a entidade do destinatário",
			),
			_c("data", "Data pretendida", "data", fato="data", largura="meia"),
			_c("tema", "Tema", ajuda="Ex.: a preservação de nascentes"),
			_c(
				"objetivo_educacional",
				"Objetivo educacional",
				ajuda="Complete a frase “com a visita, buscamos…”. Ex.: aproximar os jovens do trabalho de proteção ambiental",
			),
		),
		contexto="solicitação",
	),
	# Apoio e recursos
	Modelo(
		"apoio_institucional",
		"Solicitação de apoio institucional",
		"apoio",
		"Pede apoio de uma instituição para uma iniciativa.",
		"handshake",
		_apoio_institucional,
		_assunto_apoio_institucional,
		(
			EVENTO,
			QUANDO,
			LOCAL,
			JOVENS,
			ADULTOS,
			PUBLICO,
			OBJETIVO,
			_c(
				"apoio_solicitado",
				"Apoio solicitado",
				ajuda="Complete a frase “por meio de…”. Ex.: a cessão de um ônibus",
			),
			_c(
				"impacto",
				"Impacto esperado",
				ajuda="Complete a frase “contribuirá para…”. Ex.: garantir a participação de todas as famílias",
			),
			_c("prazo", "Prazo para resposta", "data", largura="meia"),
		),
		contexto="solicitação",
	),
	Modelo(
		"doacao",
		"Solicitação de doação",
		"apoio",
		"Pede materiais ou recursos, com finalidade e prazo.",
		"gift",
		_doacao,
		_assunto_doacao,
		(
			EVENTO,
			QUANDO,
			LOCAL,
			_c("materiais", "Materiais ou recursos", ajuda="Entra no assunto. Ex.: lonas e cordas"),
			_c("quantidades", "Quantidades", ajuda="Ex.: 10 lonas de 4 x 6 m e 200 m de corda"),
			_c(
				"finalidade",
				"Finalidade",
				ajuda="Complete a frase “para…”. Ex.: renovar o material de acampamento do grupo",
			),
			_c(
				"beneficio",
				"Benefício esperado",
				ajuda="Complete a frase “contribuirão para…”. Ex.: que os jovens acampem com segurança",
			),
			_c("prazo", "Prazo para recebimento", "data", largura="meia"),
			_c("entrega", "Forma de entrega", largura="meia", ajuda="Ex.: retirada por nossa equipe"),
		),
		apresentacao=RESUMIDA,
		contexto="solicitação",
	),
	Modelo(
		"patrocinio",
		"Solicitação de patrocínio",
		"apoio",
		"Apresenta um projeto e convida a empresa a patrocinar.",
		"badge-dollar-sign",
		_patrocinio,
		_assunto_patrocinio,
		(
			EVENTO,
			QUANDO,
			LOCAL,
			JOVENS,
			PUBLICO,
			OBJETIVO,
			_c(
				"publico_beneficiado",
				"Público beneficiado",
				ajuda="Em branco, usa a faixa etária. Ex.: 120 crianças e jovens do bairro",
			),
			_c("impacto", "Impacto esperado", ajuda="Complete a frase “contribuindo para…”"),
			_c(
				"necessidades",
				"Apoio solicitado",
				ajuda="Complete a frase “buscamos apoio para…”. Ex.: a compra de barracas novas",
			),
			_texto(
				"contrapartidas",
				"Contrapartidas",
				ajuda="Só entra no ofício se você escrever. Complete a frase “como contrapartida, oferecemos…”",
			),
		),
		contexto="proposta",
	),
	Modelo(
		"emprestimo",
		"Empréstimo ou cessão de materiais",
		"apoio",
		"Pede materiais ou equipamentos emprestados, com retirada e devolução.",
		"package",
		_emprestimo,
		_assunto_emprestimo,
		(
			EVENTO,
			LOCAL,
			_c("materiais", "Materiais ou equipamentos", ajuda="Entra no assunto. Ex.: barracas e lonas"),
			_c("quantidades", "Quantidades", ajuda="Ex.: 6 barracas para 4 pessoas"),
			_c(
				"finalidade",
				"Finalidade",
				ajuda="Complete a frase “com a finalidade de…”. Ex.: abrigar os jovens no acampamento",
			),
			_c("retirada", "Data de retirada", "data", fato="data", largura="meia"),
			_c("devolucao", "Data de devolução", "data", fato="data_fim", largura="meia"),
			_texto("condicoes", "Condições adicionais"),
		),
		contexto="solicitação",
	),
	Modelo(
		"transporte",
		"Solicitação de transporte",
		"apoio",
		"Pede ônibus ou van, com data, origem, destino e horários.",
		"bus",
		_transporte,
		lambda c: "Solicitação de apoio com transporte",
		(
			EVENTO,
			JOVENS,
			ADULTOS,
			PUBLICO,
			_c("data", "Data", "data", fato="data", largura="meia"),
			_c("origem", "Saída de", fato="sede", largura="meia", ajuda="Ex.: nossa sede"),
			_c("destino", "Destino", fato="local"),
			_c("saida", "Horário de saída", "hora", fato="hora_inicio", largura="meia"),
			_c("retorno", "Horário de retorno", "hora", fato="hora_fim", largura="meia"),
			_c(
				"finalidade",
				"Finalidade",
				ajuda="Complete a frase “será utilizado para…”. Ex.: levar os jovens ao acampamento",
			),
		),
	),
	Modelo(
		"servicos",
		"Solicitação de serviços",
		"apoio",
		"Pede um serviço (poda, limpeza, iluminação, ambulância…).",
		"wrench",
		_servicos,
		_assunto_servicos,
		(
			EVENTO,
			QUANDO,
			LOCAL,
			_c("servico", "Serviço solicitado", ajuda="Entra no assunto. Ex.: poda de árvores na trilha"),
			_c(
				"finalidade",
				"Finalidade",
				ajuda="Complete a frase “destinada a…”. Ex.: liberar o acesso à área de camping",
			),
			_c("impacto", "Impacto esperado", ajuda="Complete a frase “contribuirá para…”"),
			_texto("especificacoes", "Especificações complementares"),
		),
		contexto="solicitação",
	),
	# Relacionamento institucional
	Modelo(
		"parceria",
		"Proposta de parceria",
		"relacionamento",
		"Propõe uma parceria e um diálogo para atuação conjunta.",
		"users",
		_parceria,
		_fixo("Proposta de parceria institucional"),
		(
			_c(
				"tema",
				"Tema da parceria",
				ajuda="Complete a frase “os objetivos relacionados a…”. Ex.: educação ambiental",
			),
			_c(
				"areas",
				"Áreas de colaboração",
				ajuda="Complete a frase “iniciativas voltadas a…”. Ex.: mutirões de limpeza e plantio",
			),
			_c("objetivos", "Objetivos", ajuda="Complete a frase “com a parceria, buscamos…”"),
			_c("beneficios", "Benefícios esperados", ajuda="Complete a frase “destacamos…”"),
			_texto("proposta", "Proposta de atuação conjunta"),
		),
	),
	Modelo(
		"convite",
		"Convite institucional",
		"relacionamento",
		"Convida para um evento, com pedido de confirmação se quiser.",
		"mail-open",
		_convite,
		_assunto_convite,
		(
			EVENTO,
			_c("data", "Data", "data", fato="data", grupo="atividade", largura="meia"),
			_c("hora", "Horário", "hora", fato="hora_inicio", grupo="atividade", largura="meia"),
			LOCAL,
			OBJETIVO,
			_c(
				"publico_evento",
				"Público do evento",
				ajuda="Complete a frase “contará com a participação de…”. Ex.: famílias e jovens do grupo",
			),
			_c("confirmar", "Pedir confirmação de presença", "sim"),
			_c("confirmacao_prazo", "Confirmar até", "data", se="confirmar", largura="meia"),
			_c(
				"confirmacao_forma",
				"Como confirmar",
				se="confirmar",
				ajuda="Ex.: pelo telefone (11) 4444-0000",
			),
		),
		apresentacao=RESUMIDA,
	),
	Modelo(
		"reuniao",
		"Solicitação de reunião",
		"relacionamento",
		"Pede uma reunião, com assunto, objetivo e sugestão de data.",
		"calendar-clock",
		_reuniao,
		_fixo("Solicitação de reunião institucional"),
		(
			_c(
				"assunto_reuniao",
				"Assunto da reunião",
				ajuda="Complete a frase “para tratar de…”. Ex.: o uso da quadra aos sábados",
			),
			_c("objetivo_reuniao", "Objetivo", ajuda="Complete a frase “tem como objetivo…”"),
			_c(
				"participantes_reuniao",
				"Participantes pretendidos",
				ajuda="Ex.: a diretoria do grupo e a coordenação da escola",
			),
			_c("data_sugerida", "Sugestão de data", "data", largura="meia"),
			_c(
				"modalidade",
				"Modalidade ou local",
				largura="meia",
				ajuda="Ex.: presencialmente, em nossa sede",
			),
		),
	),
	Modelo(
		"agradecimento",
		"Agradecimento",
		"relacionamento",
		"Agradece um apoio recebido e o resultado dele.",
		"heart",
		_agradecimento,
		_assunto_agradecimento,
		(
			EVENTO,
			_c(
				"contribuicao",
				"Contribuição recebida",
				ajuda="Complete a frase “por meio de…”. Ex.: a doação de 10 lonas",
			),
			_c(
				"resultado",
				"Resultado ou impacto",
				ajuda="Complete a frase “foi importante para…”. Ex.: que 32 jovens acampassem com segurança",
			),
		),
		apresentacao=RESUMIDA,
	),
	Modelo(
		"informacoes",
		"Solicitação de informações",
		"relacionamento",
		"Pede informações, com contexto e prazo.",
		"info",
		_informacoes,
		_assunto_informacoes,
		(
			_c(
				"tema_informacoes",
				"Assunto",
				ajuda="Entra no assunto. Ex.: o calendário de eventos do parque",
			),
			_c(
				"informacoes",
				"Informações solicitadas",
				"texto",
				ajuda="Complete a frase “informações referentes a…”",
			),
			_c("contexto_informacoes", "Contexto", ajuda="Complete a frase “considerando…”"),
			_c("objetivo_informacoes", "Objetivo", ajuda="Complete a frase “contribuirão para…”"),
			_c("prazo", "Prazo desejado", "data", largura="meia"),
		),
	),
	# Personalizado
	Modelo(
		GENERICO,
		"Ofício genérico",
		"personalizado",
		"Assunto e texto livres, com a mesma estrutura dos outros.",
		"file-pen-line",
		_generico,
		_fixo(""),
		(
			_texto(
				"texto",
				"Texto do ofício",
				ajuda="Um parágrafo por linha em branco. Saudação, encerramento e assinaturas entram sozinhos.",
			),
		),
	),
)

POR_CHAVE = {m.chave: m for m in MODELOS}


def obter(chave: str | None) -> Modelo:
	return POR_CHAVE.get(chave or "") or POR_CHAVE[GENERICO]


def catalogo() -> list[dict]:
	"""Modelos por categoria, para a escolha do modelo."""
	return [
		{
			"chave": chave,
			"titulo": titulo,
			"modelos": [m.para_tela() for m in MODELOS if m.categoria == chave],
		}
		for chave, titulo in CATEGORIAS
	]
