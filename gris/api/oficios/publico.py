"""Público da atividade em linguagem de fora: faixas etárias, nunca o nome da seção.

Seção → ramo pelo cadastro (`catalogo_de_secoes`) → faixa etária do pedido. Faixas
vizinhas se juntam ("crianças e jovens de 6,5 a 14 anos"); faixas separadas ficam
separadas ("crianças de 6,5 a 10 anos e jovens de 15 a 17 anos"). Abaixo de 11 anos são
"crianças"; a partir de 11, "jovens". Escotistas e diretoria são "adultos voluntários
responsáveis".
"""

from __future__ import annotations

import re

from frappe.utils import cstr

from gris.api.oficios.redacao import juntar

ORDEM = ("Filhotes", "Lobinho", "Escoteiro", "Sênior", "Pioneiro")
FAIXAS = {
	"Filhotes": (5, 6.5),
	"Lobinho": (6.5, 10),
	"Escoteiro": (11, 14),
	"Sênior": (15, 17),
	"Pioneiro": (18, 22),
}
ADULTOS = "adultos voluntários responsáveis"
ADULTO = "adulto voluntário responsável"


def _idade(valor: float) -> str:
	return f"{valor:g}".replace(".", ",")


def _substantivo(inicio: float, fim: float) -> str:
	if fim <= 10:
		return "crianças"
	if inicio >= 11:
		return "jovens"
	return "crianças e jovens"


def grupos(ramos) -> list[tuple[float, float]]:
	"""Faixas dos ramos, com as vizinhas juntas: [(6.5, 14), (18, 22)]."""
	posicoes = sorted({ORDEM.index(r) for r in ramos if r in FAIXAS})
	saida: list[list[int]] = []
	for p in posicoes:
		if saida and p == saida[-1][-1] + 1:
			saida[-1].append(p)
		else:
			saida.append([p])
	return [(FAIXAS[ORDEM[g[0]]][0], FAIXAS[ORDEM[g[-1]]][1]) for g in saida]


def descrever_faixas(ramos) -> str:
	"""'crianças e jovens de 6,5 a 14 anos' ou 'crianças de 6,5 a 10 anos e jovens de 15 a 17 anos'."""
	return juntar(f"{_substantivo(i, f)} de {_idade(i)} a {_idade(f)} anos" for i, f in grupos(ramos))


def descricao_do_publico(ramos) -> str:
	"""O público como entra no ofício, com ou sem quantidade na frente.

	Uma faixa: 'crianças e jovens de 6,5 a 14 anos'. Faixas separadas:
	'crianças e jovens, nas faixas de 6,5 a 10 e de 15 a 17 anos' (assim '20 crianças e
	jovens, nas faixas…' não diz que as 20 são crianças).
	"""
	faixas = grupos(ramos)
	if not faixas:
		return ""
	nome = _substantivo(faixas[0][0], faixas[-1][1])
	if len(faixas) == 1:
		return f"{nome} de {_idade(faixas[0][0])} a {_idade(faixas[0][1])} anos"
	intervalos = juntar(f"de {_idade(i)} a {_idade(f)}" for i, f in faixas)
	return f"{nome}, nas faixas {intervalos} anos"


_SINGULAR = {"crianças e jovens": "criança ou jovem", "crianças": "criança", "jovens": "jovem"}


def jovens_com_quantidade(quantidade: int, descricao: str) -> str:
	"""'32 crianças e jovens de 6,5 a 14 anos'; sem descrição, '32 crianças e jovens'."""
	descricao = cstr(descricao).strip() or "crianças e jovens"
	if not quantidade:
		return descricao
	if quantidade == 1:
		for plural, singular in _SINGULAR.items():
			if descricao.startswith(plural):
				descricao = singular + descricao[len(plural) :]
				break
	return f"{quantidade} {descricao}"


def acompanhados(jovens: str) -> str:
	"""Concordância com o grupo de jovens: 'acompanhadas' só quando são só crianças."""
	nucleo = re.sub(r"^\d+\s+", "", cstr(jovens))
	so_criancas = nucleo.startswith("criança") and not nucleo.startswith(
		("crianças e jovens", "criança e jovem")
	)
	um = re.match(r"^1\s", cstr(jovens)) is not None
	if so_criancas:
		return "acompanhada" if um else "acompanhadas"
	return "acompanhado" if um else "acompanhados"


def adultos_com_quantidade(quantidade: int) -> str:
	if not quantidade:
		return ADULTOS
	return f"{quantidade} {ADULTO if quantidade == 1 else ADULTOS}"


def ramos_das_secoes(secoes, catalogo: list[dict]) -> tuple[list[str], bool]:
	"""Ramos (na ordem) e se há seção de adultos (diretoria, sem ramo)."""
	ramo_de = {c["secao"]: cstr(c.get("ramo")) for c in catalogo}
	ramos, adultos = [], False
	for secao in secoes or []:
		ramo = ramo_de.get(secao, "")
		if ramo in FAIXAS:
			if ramo not in ramos:
				ramos.append(ramo)
		else:
			adultos = True
	return sorted(ramos, key=ORDEM.index), adultos
