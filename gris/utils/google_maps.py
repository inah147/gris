"""Cliente do Google Maps Platform usado pelas atividades do calendário.

Só o servidor fala com o Google, com a chave de servidor de ``Configuracoes de Localizacao``
(lida com ``get_password``). Nenhuma função levanta exceção por causa do Google: todas devolvem
``{"ok": True, ...}`` ou ``{"ok": False, "codigo": ..., "erro": ...}``, para a tela seguir
funcionando com o endereço em texto livre quando a integração está desligada ou fora do ar.

APIs usadas (todas do mesmo projeto GCP):

- Places API (New): ``places:autocomplete``, ``places/{id}``, ``places:searchText`` e
  ``places:searchNearby``. A geocodificação de um texto é um ``searchText``: dispensa a
  Geocoding API.
- Routes API: ``computeRoutes`` e ``computeRouteMatrix``.

Nada é guardado em ``frappe.cache``: quem chama grava o resultado em campo.
"""

from __future__ import annotations

import math
import re
import unicodedata

import frappe
import requests
from frappe.utils import cint, cstr, flt, getdate, now_datetime, today
from frappe.utils.password import get_decrypted_password

DOCTYPE = "Configuracoes de Localizacao"
TIMEOUT = 8
IDIOMA = "pt-BR"
REGIAO = "br"
RAIO_MAXIMO_M = 50_000  # limite da Places API (New) para círculos

URL_AUTOCOMPLETE = "https://places.googleapis.com/v1/places:autocomplete"
URL_LUGAR = "https://places.googleapis.com/v1/places/{place_id}"
URL_BUSCA_TEXTO = "https://places.googleapis.com/v1/places:searchText"
URL_BUSCA_PROXIMOS = "https://places.googleapis.com/v1/places:searchNearby"
URL_ROTA = "https://routes.googleapis.com/directions/v2:computeRoutes"
URL_MATRIZ = "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix"

CAMPOS_AUTOCOMPLETE = ",".join(
	(
		"suggestions.placePrediction.placeId",
		"suggestions.placePrediction.text",
		"suggestions.placePrediction.structuredFormat",
	)
)
CAMPOS_LUGAR = "id,formattedAddress,location,addressComponents,displayName"
CAMPOS_BUSCA = ",".join(
	f"places.{c}"
	for c in (
		"id",
		"displayName",
		"formattedAddress",
		"nationalPhoneNumber",
		"location",
		"addressComponents",
		"primaryType",
		"types",
	)
)
CAMPOS_ROTA = "routes.distanceMeters,routes.duration"
CAMPOS_MATRIZ = "originIndex,destinationIndex,distanceMeters,duration,condition"

# Serviços do plano de segurança: tipo do Places (busca por proximidade) ou texto (busca textual).
TIPOS_DE_SERVICO = {
	"Hospital": {"tipo": "hospital"},
	"Bombeiros": {"tipo": "fire_station"},
	"Delegacia": {"tipo": "police"},
	"UBS": {"texto": "UBS Unidade Básica de Saúde"},
	"UPA": {"texto": "UPA 24h"},
}

# Filtro dos serviços de emergência. O tipo no Google é a etiqueta que o próprio estabelecimento
# escolhe: empresa de laudo se marca como "fire_station", consultório de especialista como
# "hospital". Estas regras saíram de buscas reais (2026-12): unidade pública de bombeiros e de
# polícia só traz tipos de governo; hospital e pronto atendimento têm tipo de saúde e nome
# reconhecível. Na dúvida o lugar fica de fora: a coordenação pode incluir à mão.
_TIPOS_COMERCIAIS = frozenset(
	{
		"consultant",
		"supplier",
		"manufacturer",
		"corporate_office",
		"store",
		"wholesaler",
		"lawyer",
		"insurance_agency",
		"real_estate_agency",
		"school",
		"educational_institution",
	}
)
_TIPOS_FORA_DA_URGENCIA = frozenset(
	{
		"dentist",
		"dental_clinic",
		"veterinary_care",
		"pharmacy",
		"drugstore",
		"medical_lab",
		"physiotherapist",
		"psychologist",
		"chiropractor",
		"spa",
		"beauty_salon",
	}
)
_TIPOS_DE_SAUDE = frozenset(
	{"hospital", "general_hospital", "medical_center", "medical_clinic", "doctor", "health"}
)
_TIPOS_DE_GOVERNO = frozenset({"government_office", "local_government_office"})
_NOME_DO_SERVICO = {
	"Hospital": re.compile(
		r"\b(hospital|hosp|santa casa|maternidade|beneficencia|pronto[ -]?socorro|pronto[ -]?atendimento)\b"
	),
	"UPA": re.compile(r"\b(upa|ama|ps|pronto[ -]?socorro|pronto[ -]?atendimento)\b"),
	"UBS": re.compile(
		r"\b(ubs|ama|usf|esf|unidade basica|unidade de saude|centro de saude|posto( municipal)? d[ae] saude)\b"
	),
	"Bombeiros": re.compile(r"\bbombeir"),
	"Delegacia": re.compile(
		r"\b(delegacia|policia|policial|batalhao|distrito policial|guarda (civil|municipal)|base comunitaria)\b"
	),
}
_NOME_RECUSADO = re.compile(
	r"veterin|odonto|dental|dentist|\bpet\b|laborat|diagnost|estetic|medicina do trabalho|ocupacional"
	r"|laudo|assessoria|consultoria|extintor|engenharia|treinamento|brigada|vigilancia|seguranca privada"
	r"|despachante|\bcurso"
)
# Busca do Google antes do filtro: o que sobra é cortado no limite pedido.
_RESULTADOS_ANTES_DO_FILTRO = 20


def _sem_acento(texto: str) -> str:
	return unicodedata.normalize("NFKD", cstr(texto)).encode("ascii", "ignore").decode().lower()


def serve_como(servico: str, lugar: dict) -> bool:
	"""O lugar bruto do Places (com ``primaryType`` e ``types``) é mesmo esse serviço?"""
	nome = _sem_acento((lugar.get("displayName") or {}).get("text"))
	primario = cstr(lugar.get("primaryType"))
	tipos = set(lugar.get("types") or [])
	if not nome or _NOME_RECUSADO.search(nome) or tipos & _TIPOS_COMERCIAIS:
		return False
	nome_confere = bool(_NOME_DO_SERVICO[servico].search(nome)) if servico in _NOME_DO_SERVICO else False
	if servico in ("Bombeiros", "Delegacia"):
		alvo = "fire_station" if servico == "Bombeiros" else "police"
		if alvo not in tipos or tipos & (_TIPOS_DE_SAUDE | _TIPOS_FORA_DA_URGENCIA):
			return False
		return primario == alvo or nome_confere
	if tipos & _TIPOS_FORA_DA_URGENCIA or primario in _TIPOS_FORA_DA_URGENCIA:
		return False
	if servico == "Hospital":
		return primario == "general_hospital" or ("hospital" in tipos and nome_confere)
	# UPA e UBS vêm da busca textual: o nome diz o que é, o tipo confirma que é saúde ou governo.
	return nome_confere and bool(tipos & (_TIPOS_DE_SAUDE | _TIPOS_DE_GOVERNO))


_SESSAO_VALIDA = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
# O Google não fixa tamanho para o place_id: o de um endereço (começa com "Ek…") carrega o
# endereço codificado e passa fácil de 200 caracteres. O teto aqui só barra lixo.
_PLACE_ID_VALIDO = re.compile(r"^[A-Za-z0-9_-]{10,1000}$")


# ------------------------------------------------------------------ configuração


def configuracao() -> frappe._dict:
	"""Valores do Single, sem a chave. `get_singles_dict` evita o 0 de Check ausente."""
	valores = frappe.db.get_singles_dict(DOCTYPE)
	return frappe._dict(
		habilitado=bool(cint(valores.get("habilitar_google_maps"))),
		chave_navegador=(valores.get("maps_chave_navegador") or "").strip(),
		limite_diario=cint(valores.get("limite_diario_chamadas")),
		chamadas_hoje=cint(valores.get("chamadas_hoje")),
		chamadas_dia=valores.get("chamadas_dia"),
	)


def _chave_servidor() -> str:
	chave = get_decrypted_password(DOCTYPE, DOCTYPE, "maps_chave_servidor", raise_exception=False)
	return (chave or "").strip()


def disponivel() -> bool:
	"""Integração ligada e com chave de servidor. É o que decide texto livre ou busca."""
	return configuracao().habilitado and bool(_chave_servidor())


def chave_do_navegador() -> str:
	"""Chave do Maps Embed (restrita por referrer), ou vazio com a integração desligada."""
	cfg = configuracao()
	return cfg.chave_navegador if cfg.habilitado else ""


def _falha(codigo: str, erro: str) -> dict:
	return {"ok": False, "codigo": codigo, "erro": erro}


def _registrar_erro(texto: str) -> None:
	frappe.db.set_single_value(DOCTYPE, {"ultimo_erro": texto[:1000], "ultimo_erro_em": now_datetime()})


def _reservar_chamada() -> bool:
	"""Conta a chamada do dia. Falso quando o limite diário já foi atingido.

	O contador vive no próprio Single (sem cache): a virada do dia zera e o incremento é um
	UPDATE só, para duas chamadas simultâneas não lerem o mesmo valor.
	"""
	cfg = configuracao()
	hoje = getdate(today())
	if not cfg.chamadas_dia or getdate(cfg.chamadas_dia) != hoje:
		frappe.db.set_single_value(DOCTYPE, {"chamadas_dia": hoje, "chamadas_hoje": 0})
		cfg.chamadas_hoje = 0
	if cfg.limite_diario and cfg.chamadas_hoje >= cfg.limite_diario:
		return False
	frappe.db.sql(
		"""UPDATE `tabSingles` SET `value` = CAST(`value` AS UNSIGNED) + 1
		WHERE `doctype` = %s AND `field` = 'chamadas_hoje'""",
		DOCTYPE,
	)
	return True


def _detalhe_do_erro(resposta) -> str:
	"""Mensagem do Google. A Route Matrix devolve o erro dentro de uma lista: ``[{"error": …}]``."""
	try:
		corpo = resposta.json()
	except ValueError:
		return ""
	if isinstance(corpo, list):
		corpo = corpo[0] if corpo else {}
	erro = corpo.get("error") if isinstance(corpo, dict) else None
	if not isinstance(erro, dict):
		return ""
	servico = motivo = ""
	for detalhe in erro.get("details") or []:
		if not isinstance(detalhe, dict):
			continue
		motivo = cstr(detalhe.get("reason")) or motivo
		if isinstance(detalhe.get("metadata"), dict):
			servico = detalhe["metadata"].get("service") or servico
	extra = ", ".join(t for t in (servico, motivo) if t)
	return " ".join(t for t in (cstr(erro.get("message")), f"({extra})" if extra else "") if t)


def _post_ou_get(metodo: str, url: str, campos: str, corpo: dict | None = None, params=None) -> dict:
	"""Faz a chamada e devolve ``{"ok": True, "dados": json}`` ou a falha como dado."""
	cfg = configuracao()
	chave = _chave_servidor()
	if not cfg.habilitado or not chave:
		return _falha("sem_chave", "O Google Maps não está configurado.")
	if not _reservar_chamada():
		return _falha("limite", "O limite diário de buscas no Google Maps acabou. Tente amanhã.")

	cabecalhos = {"X-Goog-Api-Key": chave, "X-Goog-FieldMask": campos}
	try:
		if metodo == "GET":
			resposta = requests.get(url, headers=cabecalhos, params=params, timeout=TIMEOUT)
		else:
			cabecalhos["Content-Type"] = "application/json"
			resposta = requests.post(url, headers=cabecalhos, json=corpo, timeout=TIMEOUT)
	except requests.Timeout:
		_registrar_erro(f"Tempo esgotado em {url}")
		return _falha("timeout", "O Google Maps demorou para responder. Tente de novo.")
	except requests.RequestException as erro:
		_registrar_erro(f"{type(erro).__name__} em {url}")
		return _falha("rede", "Não foi possível falar com o Google Maps.")

	if resposta.status_code >= 400:
		detalhe = _detalhe_do_erro(resposta)
		_registrar_erro(f"HTTP {resposta.status_code} em {url}: {detalhe}"[:1000])
		if resposta.status_code == 403:
			return _falha(
				"permissao",
				"A chave do Google Maps não tem acesso a este serviço. Avise quem administra o Gris.",
			)
		return _falha("http", "O Google Maps recusou a busca. Avise quem administra o Gris.")

	try:
		return {"ok": True, "dados": resposta.json()}
	except ValueError:
		_registrar_erro(f"Resposta sem JSON em {url}")
		return _falha("resposta", "O Google Maps respondeu algo inesperado.")


# ------------------------------------------------------------------ formatos


def _ponto(lat, lng) -> dict:
	return {"latitude": flt(lat), "longitude": flt(lng)}


def _waypoint(lat, lng) -> dict:
	return {"location": {"latLng": _ponto(lat, lng)}}


def _segundos(duracao) -> int:
	"""'1234s' → 1234."""
	try:
		return int(float(str(duracao or "0").rstrip("s")))
	except ValueError:
		return 0


def _componente(componentes: list, *tipos: str, curto: bool = False) -> str:
	for tipo in tipos:
		for c in componentes or []:
			if tipo in (c.get("types") or []):
				return (c.get("shortText") if curto else c.get("longText")) or ""
	return ""


def lugar_do_google(lugar: dict) -> dict:
	"""Lugar da Places API (New) no formato dos campos do Gris."""
	componentes = lugar.get("addressComponents") or []
	local = lugar.get("location") or {}
	return {
		"place_id": lugar.get("id") or "",
		"nome": (lugar.get("displayName") or {}).get("text") or "",
		"endereco": lugar.get("formattedAddress") or "",
		"cidade": _componente(componentes, "administrative_area_level_2", "locality"),
		"uf": _componente(componentes, "administrative_area_level_1", curto=True)[:2].upper(),
		"latitude": local.get("latitude"),
		"longitude": local.get("longitude"),
		"telefone": lugar.get("nationalPhoneNumber") or "",
	}


def distancia_em_linha_reta_km(lat1, lng1, lat2, lng2) -> float:
	"""Haversine. Serve para filtrar a busca textual pelo raio (o Google só aceita viés)."""
	r = 6371.0
	p1, p2 = math.radians(flt(lat1)), math.radians(flt(lat2))
	dp, dl = p2 - p1, math.radians(flt(lng2) - flt(lng1))
	a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
	return 2 * r * math.asin(math.sqrt(a))


def sessao_valida(sessao: str | None) -> str | None:
	sessao = (sessao or "").strip()
	return sessao if _SESSAO_VALIDA.match(sessao) else None


def place_id_valido(place_id: str | None) -> bool:
	return bool(_PLACE_ID_VALIDO.match((place_id or "").strip()))


# ------------------------------------------------------------------ chamadas


def autocompletar(texto: str, sessao: str | None = None, origem: tuple | None = None) -> dict:
	"""Sugestões de endereço e lugar. ``origem`` (lat, lng) puxa as sugestões para perto da sede."""
	texto = (texto or "").strip()
	if len(texto) < 3:
		return {"ok": True, "sugestoes": []}
	corpo = {
		"input": texto[:200],
		"languageCode": IDIOMA,
		"regionCode": REGIAO,
		"includedRegionCodes": [REGIAO],
	}
	if sessao_valida(sessao):
		corpo["sessionToken"] = sessao
	if origem and origem[0] is not None and origem[1] is not None:
		corpo["locationBias"] = {"circle": {"center": _ponto(*origem), "radius": float(RAIO_MAXIMO_M)}}

	r = _post_ou_get("POST", URL_AUTOCOMPLETE, CAMPOS_AUTOCOMPLETE, corpo)
	if not r["ok"]:
		return r
	sugestoes = []
	for item in r["dados"].get("suggestions") or []:
		previsao = item.get("placePrediction")
		if not previsao or not previsao.get("placeId"):
			continue
		formato = previsao.get("structuredFormat") or {}
		sugestoes.append(
			{
				"place_id": previsao["placeId"],
				"titulo": (formato.get("mainText") or {}).get("text")
				or (previsao.get("text") or {}).get("text")
				or "",
				"detalhe": (formato.get("secondaryText") or {}).get("text") or "",
			}
		)
	return {"ok": True, "sugestoes": sugestoes}


def detalhar(place_id: str, sessao: str | None = None) -> dict:
	"""Endereço formatado, cidade, UF e coordenadas de um lugar. Encerra a sessão do autocomplete."""
	if not place_id_valido(place_id):
		return _falha("parametro", "Lugar inválido.")
	params = {"languageCode": IDIOMA, "regionCode": REGIAO}
	if sessao_valida(sessao):
		params["sessionToken"] = sessao
	r = _post_ou_get("GET", URL_LUGAR.format(place_id=place_id.strip()), CAMPOS_LUGAR, params=params)
	if not r["ok"]:
		return r
	lugar = lugar_do_google(r["dados"])
	if lugar["latitude"] is None or lugar["longitude"] is None:
		return _falha("vazio", "O Google não informou a localização deste lugar.")
	return {"ok": True, "lugar": lugar}


def geocodificar(endereco: str) -> dict:
	"""Primeiro lugar que o Google acha para o texto (busca textual da Places API)."""
	endereco = (endereco or "").strip()
	if len(endereco) < 5:
		return _falha("parametro", "Endereço curto demais para localizar.")
	corpo = {"textQuery": endereco[:300], "languageCode": IDIOMA, "regionCode": REGIAO, "pageSize": 1}
	r = _post_ou_get("POST", URL_BUSCA_TEXTO, CAMPOS_BUSCA, corpo)
	if not r["ok"]:
		return r
	lugares = r["dados"].get("places") or []
	if not lugares:
		return _falha("vazio", "O Google não encontrou esse endereço.")
	return {"ok": True, "lugar": lugar_do_google(lugares[0])}


def rota(origem: tuple, destino: tuple) -> dict:
	"""Distância (km) e tempo (min) de carro, sem trânsito, entre dois pontos (lat, lng)."""
	corpo = {
		"origin": _waypoint(*origem),
		"destination": _waypoint(*destino),
		"travelMode": "DRIVE",
		"routingPreference": "TRAFFIC_UNAWARE",
		"languageCode": IDIOMA,
		"units": "METRIC",
	}
	r = _post_ou_get("POST", URL_ROTA, CAMPOS_ROTA, corpo)
	if not r["ok"]:
		return r
	rotas = r["dados"].get("routes") or []
	if not rotas:
		return _falha("vazio", "O Google não achou um caminho de carro entre os dois pontos.")
	return {
		"ok": True,
		"distancia_km": round(cint(rotas[0].get("distanceMeters")) / 1000, 1),
		"duracao_min": math.ceil(_segundos(rotas[0].get("duration")) / 60),
	}


def rotas_para_varios(origem: tuple, destinos: list[tuple]) -> dict:
	"""Distância e tempo da origem até cada destino, numa chamada só (na ordem dos destinos).

	Destino sem rota volta com ``None``.
	"""
	if not destinos:
		return {"ok": True, "rotas": []}
	corpo = {
		"origins": [{"waypoint": _waypoint(*origem)}],
		"destinations": [{"waypoint": _waypoint(*d)} for d in destinos[:25]],
		"travelMode": "DRIVE",
		"routingPreference": "TRAFFIC_UNAWARE",
	}
	r = _post_ou_get("POST", URL_MATRIZ, CAMPOS_MATRIZ, corpo)
	if not r["ok"]:
		# Há projeto em que o Google libera a Routes API mas nega só a matriz (403
		# ACCESS_DENIED em computeRouteMatrix, com computeRoutes funcionando). O preço por
		# destino é o mesmo; só demora mais.
		if r.get("codigo") in ("permissao", "http"):
			return _rotas_uma_a_uma(origem, destinos[:25], r)
		return r
	rotas: list[dict | None] = [None] * len(corpo["destinations"])
	for item in r["dados"] if isinstance(r["dados"], list) else []:
		i = cint(item.get("destinationIndex"))
		if 0 <= i < len(rotas) and item.get("condition") == "ROUTE_EXISTS":
			rotas[i] = {
				"distancia_km": round(cint(item.get("distanceMeters")) / 1000, 1),
				"duracao_min": math.ceil(_segundos(item.get("duration")) / 60),
			}
	return {"ok": True, "rotas": rotas}


def _rotas_uma_a_uma(origem: tuple, destinos: list[tuple], falha_da_matriz: dict) -> dict:
	"""Uma chamada de rota por destino. Para na primeira falha que não seja "sem caminho"."""
	rotas: list[dict | None] = []
	for destino in destinos:
		r = rota(origem, destino)
		if r["ok"]:
			rotas.append({"distancia_km": r["distancia_km"], "duracao_min": r["duracao_min"]})
		elif r.get("codigo") == "vazio":
			rotas.append(None)
		elif not any(rotas):
			return falha_da_matriz
		else:
			break
	rotas += [None] * (len(destinos) - len(rotas))
	return {"ok": True, "rotas": rotas}


def proximos(lat, lng, servico: str, raio_km: int, limite: int = 5) -> dict:
	"""Serviços de emergência perto de um ponto, do mais perto para o mais longe.

	``servico`` é uma chave de ``TIPOS_DE_SERVICO``. Hospital, Bombeiros e Delegacia usam a busca
	por tipo (restrita ao raio); UBS e UPA não têm tipo no Google e usam a busca textual, que só
	aceita viés: o resultado é filtrado pelo raio aqui.
	"""
	regra = TIPOS_DE_SERVICO.get(servico)
	if not regra:
		return _falha("parametro", "Tipo de serviço desconhecido.")
	# O raio é regra do plano de segurança (Configuracoes de Atividades): quem chama informa.
	raio_m = min(max(cint(raio_km), 1) * 1000, RAIO_MAXIMO_M)
	circulo = {"circle": {"center": _ponto(lat, lng), "radius": float(raio_m)}}
	limite = min(max(cint(limite), 1), 20)

	if "tipo" in regra:
		corpo = {
			"includedTypes": [regra["tipo"]],
			"maxResultCount": _RESULTADOS_ANTES_DO_FILTRO,
			"locationRestriction": circulo,
			"rankPreference": "DISTANCE",
			"languageCode": IDIOMA,
			"regionCode": REGIAO,
		}
		r = _post_ou_get("POST", URL_BUSCA_PROXIMOS, CAMPOS_BUSCA, corpo)
	else:
		corpo = {
			"textQuery": regra["texto"],
			"pageSize": _RESULTADOS_ANTES_DO_FILTRO,
			"locationBias": circulo,
			"rankPreference": "DISTANCE",
			"languageCode": IDIOMA,
			"regionCode": REGIAO,
		}
		r = _post_ou_get("POST", URL_BUSCA_TEXTO, CAMPOS_BUSCA, corpo)
	if not r["ok"]:
		return r

	lugares = []
	for bruto in r["dados"].get("places") or []:
		if not serve_como(servico, bruto):
			continue
		lugar = lugar_do_google(bruto)
		if lugar["latitude"] is None or lugar["longitude"] is None:
			continue
		lugar["linha_reta_km"] = round(
			distancia_em_linha_reta_km(lat, lng, lugar["latitude"], lugar["longitude"]), 1
		)
		if lugar["linha_reta_km"] * 1000 > raio_m:
			continue
		lugar["tipo"] = servico
		lugares.append(lugar)
	lugares.sort(key=lambda x: x["linha_reta_km"])
	# O mesmo estabelecimento às vezes tem dois cadastros (dois place_id): fica o mais perto.
	unicos, vistos = [], set()
	for lugar in lugares:
		chave = (_sem_acento(lugar["nome"]), _sem_acento(lugar["endereco"]))
		if chave not in vistos:
			vistos.add(chave)
			unicos.append(lugar)
	return {"ok": True, "lugares": unicos[:limite]}
