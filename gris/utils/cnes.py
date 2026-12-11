"""Público, privado ou filantrópico: os serviços de saúde do plano de segurança no CNES.

O Google não diz quem mantém o lugar. O CNES (Cadastro Nacional de Estabelecimentos de Saúde,
do Ministério da Saúde) diz, pela natureza jurídica, e tem API aberta, sem chave:
``apidadosabertos.saude.gov.br``. A API não busca por coordenada nem por nome, só por município
e tipo de unidade, 20 registros por página; por isso as páginas vêm em paralelo e com prazo. O
código do município é o do IBGE sem o dígito verificador, tirado da API de localidades do IBGE.

O casamento com o lugar do Google é conservador: até 300 m e pelo menos uma palavra própria do
nome em comum. Na dúvida, o lugar fica sem natureza: chamar de público um hospital privado é pior
que não dizer nada.

Nada aqui usa o banco nem ``frappe.local``: as funções rodam em threads.
"""

from __future__ import annotations

import math
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as PrazoEsgotado

import requests
from frappe.utils import cstr, flt

URL_IBGE = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/{uf}/municipios"
URL_CNES = "https://apidadosabertos.saude.gov.br/cnes/estabelecimentos"

PUBLICO, PRIVADO, FILANTROPICO = "Público", "Privado", "Filantrópico"
NATUREZAS = (PUBLICO, PRIVADO, FILANTROPICO)

# Tipos de unidade do CNES que atendem urgência: hospital geral (5), especializado (7), unidade
# mista (15), pronto-socorro geral (20) e especializado (21), hospital-dia (62) e pronto
# atendimento, onde estão as UPAs (73). UBS (1, 2) fica de fora: são centenas por cidade grande.
TIPOS_DE_UNIDADE = (5, 7, 15, 20, 21, 62, 73)
TIPOS_DE_SAUDE = ("Hospital", "UPA", "UBS")

POR_PAGINA = 20
PAGINAS_POR_RODADA = 4
TIMEOUT = 6
PRAZO_TOTAL = 9
DISTANCIA_MAXIMA_KM = 0.3
# Dois candidatos quase à mesma distância com naturezas diferentes: não dá para escolher.
EMPATE_KM = 0.05

# Siglas de programa do SUS no nome bastam: UPA, UBS, AMA, USF e ESF não existem fora dele.
_SIGLA_DO_SUS = re.compile(r"\b(upa|ubs|ama|usf|esf|unidade basica)\b")
# Palavras que não distinguem um estabelecimento de outro.
_PALAVRAS_COMUNS = frozenset(
	"hospital hosp de da do das dos e em unidade pronto socorro atendimento upa ps pa municipal "
	"estadual federal dr dra sr sra s a sa ltda me epp eireli centro saude medico medica clinica "
	"geral sao santa santo".split()
)


def _sem_acento(texto) -> str:
	texto = unicodedata.normalize("NFKD", cstr(texto)).encode("ascii", "ignore").decode().lower()
	return re.sub(r"[^a-z0-9]+", " ", texto).strip()


def _palavras(nome) -> set[str]:
	return {p for p in _sem_acento(nome).split() if len(p) > 1 and p not in _PALAVRAS_COMUNS}


def natureza_do_codigo(codigo) -> str:
	"""Natureza jurídica (tabela da CONCLA, 4 dígitos) para Público, Privado ou Filantrópico.

	1xxx é administração pública; empresa pública (2011) e sociedade de economia mista (2038)
	também atendem como públicas (hospitais da Ebserh, Grupo Conceição). 2xxx e 4xxx são
	empresas e pessoas físicas; 3xxx, entidades sem fins lucrativos.
	"""
	c = cstr(codigo).strip()
	if len(c) != 4 or not c.isdigit():
		return ""
	if c[0] == "1" or c in ("2011", "2038"):
		return PUBLICO
	if c[0] in "24":
		return PRIVADO
	if c[0] == "3":
		return FILANTROPICO
	return ""


def publico_pelo_nome(lugar: dict) -> bool:
	"""UBS e UPA (com a sigla no nome) são do SUS por definição: nem precisa do CNES."""
	if lugar.get("tipo") == "UBS":
		return bool(_SIGLA_DO_SUS.search(_sem_acento(lugar.get("nome"))))
	if lugar.get("tipo") == "UPA":
		return bool(re.search(r"\bupa\b", _sem_acento(lugar.get("nome"))))
	return False


def _km(lat1, lng1, lat2, lng2) -> float:
	p1, p2 = math.radians(flt(lat1)), math.radians(flt(lat2))
	dlat, dlng = p2 - p1, math.radians(flt(lng2) - flt(lng1))
	a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlng / 2) ** 2
	return 2 * 6371 * math.asin(math.sqrt(a))


def casar(lugar: dict, estabelecimentos: list[dict]) -> dict | None:
	"""O estabelecimento do CNES que é o lugar do Google, ou ``None`` se não houver certeza."""
	palavras = _palavras(lugar.get("nome"))
	if not palavras:
		return None
	candidatos = []
	for e in estabelecimentos:
		if e.get("codigo_motivo_desabilitacao_estabelecimento"):
			continue
		lat, lng = (
			e.get("latitude_estabelecimento_decimo_grau"),
			e.get("longitude_estabelecimento_decimo_grau"),
		)
		if not lat or not lng:
			continue
		distancia = _km(lugar.get("latitude"), lugar.get("longitude"), lat, lng)
		if distancia > DISTANCIA_MAXIMA_KM:
			continue
		nomes = (e.get("nome_fantasia"), e.get("nome_razao_social"))
		if any(palavras & _palavras(n) for n in nomes):
			candidatos.append((distancia, e))
	if not candidatos:
		return None
	candidatos.sort(key=lambda c: c[0])
	distancia, melhor = candidatos[0]
	natureza = natureza_do_codigo(melhor.get("descricao_natureza_juridica_estabelecimento"))
	for outra_distancia, outro in candidatos[1:]:
		if outra_distancia - distancia > EMPATE_KM:
			break
		if natureza_do_codigo(outro.get("descricao_natureza_juridica_estabelecimento")) != natureza:
			return None
	return melhor


def _codigos_da_uf(uf: str) -> dict[str, str]:
	"""Nome do município sem acento para o código de 6 dígitos que o CNES usa."""
	resposta = requests.get(URL_IBGE.format(uf=uf), timeout=TIMEOUT)
	resposta.raise_for_status()
	return {_sem_acento(m.get("nome")): cstr(m.get("id"))[:6] for m in resposta.json() or [] if m.get("id")}


def _pagina(municipio: str, tipo: int, pagina: int) -> list[dict]:
	resposta = requests.get(
		URL_CNES,
		params={
			"codigo_municipio": municipio,
			"codigo_tipo_unidade": tipo,
			"limit": POR_PAGINA,
			"offset": pagina * POR_PAGINA,
		},
		timeout=TIMEOUT,
	)
	resposta.raise_for_status()
	return (resposta.json() or {}).get("estabelecimentos") or []


def _baixar(municipios: set[str], prazo: float) -> tuple[dict[str, list[dict]], set[str]]:
	"""Estabelecimentos de urgência de cada município e os municípios em que algo falhou.

	Cada (município, tipo) pede ``PAGINAS_POR_RODADA`` páginas por rodada e só segue se todas
	vieram cheias.
	"""
	por_municipio: dict[str, list[dict]] = {m: [] for m in municipios}
	falhos: set[str] = set()
	pendentes = {(m, t): 0 for m in municipios for t in TIPOS_DE_UNIDADE}
	with ThreadPoolExecutor(max_workers=8) as executor:
		while pendentes:
			pedidos = {
				(m, t, p): executor.submit(_pagina, m, t, p)
				for (m, t), inicio in pendentes.items()
				for p in range(inicio, inicio + PAGINAS_POR_RODADA)
			}
			seguem = {}
			for (m, t), inicio in pendentes.items():
				cheias = True
				for p in range(inicio, inicio + PAGINAS_POR_RODADA):
					try:
						linhas = pedidos[(m, t, p)].result(timeout=max(prazo - time.monotonic(), 0.01))
					except (PrazoEsgotado, requests.RequestException, ValueError):
						falhos.add(m)
						cheias = False
						continue
					por_municipio[m].extend(linhas)
					cheias = cheias and len(linhas) == POR_PAGINA
				if cheias and time.monotonic() < prazo:
					seguem[(m, t)] = inicio + PAGINAS_POR_RODADA
			pendentes = seguem
			if time.monotonic() >= prazo:
				for future in pedidos.values():
					future.cancel()
				break
	return por_municipio, falhos


def classificar(lugares: list[dict]) -> tuple[list[dict], bool]:
	"""Natureza de cada lugar (na ordem): ``{"natureza", "cnes"}``, vazios quando não se sabe.

	O segundo valor diz se a consulta falhou para algum lugar que precisava dela. Cada lugar traz
	``tipo``, ``nome``, ``latitude``, ``longitude``, ``cidade`` e ``uf``.
	"""
	saida = [{"natureza": "", "cnes": ""} for _ in lugares]
	consultar = []
	for i, lugar in enumerate(lugares):
		if lugar.get("tipo") not in TIPOS_DE_SAUDE:
			continue
		if publico_pelo_nome(lugar):
			saida[i]["natureza"] = PUBLICO
		elif lugar.get("tipo") != "UBS" and lugar.get("cidade") and lugar.get("uf"):
			consultar.append(i)
	if not consultar:
		return saida, False

	prazo = time.monotonic() + PRAZO_TOTAL
	ufs = sorted({cstr(lugares[i]["uf"]).upper()[:2] for i in consultar})
	codigos: dict[str, dict[str, str]] = {}
	falhou = False
	with ThreadPoolExecutor(max_workers=4) as executor:
		pedidos = {uf: executor.submit(_codigos_da_uf, uf) for uf in ufs}
		for uf, future in pedidos.items():
			try:
				codigos[uf] = future.result(timeout=max(prazo - time.monotonic(), 0.01))
			except (PrazoEsgotado, requests.RequestException, ValueError):
				falhou = True

	municipio_de = {}
	for i in consultar:
		uf = cstr(lugares[i]["uf"]).upper()[:2]
		codigo = codigos.get(uf, {}).get(_sem_acento(lugares[i]["cidade"]))
		if codigo:
			municipio_de[i] = codigo
	if not municipio_de:
		return saida, falhou

	estabelecimentos, falhos = _baixar(set(municipio_de.values()), prazo)
	for i, municipio in municipio_de.items():
		if municipio in falhos:
			falhou = True
		achado = casar(lugares[i], estabelecimentos.get(municipio) or [])
		if achado:
			natureza = natureza_do_codigo(achado.get("descricao_natureza_juridica_estabelecimento"))
			if natureza:
				saida[i] = {"natureza": natureza, "cnes": cstr(achado.get("codigo_cnes"))}
	return saida, falhou
