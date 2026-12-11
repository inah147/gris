"""Checklist da visita técnica: as perguntas, as etapas e o que cada resposta quer dizer.

Fonte única: os campos do DocType `Visita Tecnica`, a página da visita, a revisão e o
histórico leem daqui. Sem Frappe neste módulo (funções puras, testadas à parte).

Pedido do usuário (acesso e transporte, estrutura, sinal por operadora) + "Segurança e
ambiente" do Anexo 2 do Manual do Escotista, aprovado em 10/12/2026.
"""

from __future__ import annotations

SIM, NAO = "Sim", "Não"
SIM_NAO = (SIM, NAO)
SINAIS = ("Bom", "Fraco", "Sem")
OPERADORAS = (("sinal_vivo", "Vivo"), ("sinal_claro", "Claro"), ("sinal_tim", "TIM"))

# Pergunta sim/não: `bom` é a resposta que não pede atenção. Em "Há áreas de risco?" o bom
# é "Não"; o "Sim" vira ponto de atenção na revisão e no histórico.
ETAPAS = (
	{
		"chave": "acesso",
		"titulo": "Acesso e transporte",
		"perguntas": (
			{
				"campo": "condicoes_acesso",
				"tipo": "texto",
				"texto": "Condições das estradas ou trilhas",
				"curto": "Acesso",
				"dica": "Asfalto, terra, trecho estreito para ônibus, trilha até o acampamento…",
			},
			{
				"campo": "estacionamento",
				"tipo": "sim_nao",
				"bom": SIM,
				"texto": "Tem estacionamento?",
				"curto": "Estacionamento",
			},
			{
				"campo": "embarque_seguro",
				"tipo": "sim_nao",
				"bom": SIM,
				"texto": "Tem local seguro para embarque e desembarque dos jovens?",
				"curto": "Embarque e desembarque",
			},
		),
	},
	{
		"chave": "estrutura",
		"titulo": "Estrutura",
		"perguntas": (
			{"campo": "qtd_banheiros", "tipo": "numero", "texto": "Banheiros", "curto": "Banheiros"},
			{"campo": "qtd_chuveiros", "tipo": "numero", "texto": "Chuveiros", "curto": "Chuveiros"},
			{
				"campo": "chuveiros_ok",
				"tipo": "sim_nao",
				"bom": SIM,
				"texto": "Chuveiros em boas condições?",
				"curto": "Chuveiros em boas condições",
				"obs": "chuveiros_obs",
			},
			{
				"campo": "agua_potavel",
				"tipo": "sim_nao",
				"bom": SIM,
				"texto": "Tem água potável?",
				"curto": "Água potável",
				"obs": "agua_obs",
			},
			{
				"campo": "abrigo_chuva",
				"tipo": "sim_nao",
				"bom": SIM,
				"texto": "Tem abrigo em caso de chuva?",
				"curto": "Abrigo para chuva",
				"obs": "abrigo_obs",
			},
			{
				"campo": "sinal",
				"tipo": "sinal",
				"texto": "Sinal de telefone",
				"curto": "Sinal de telefone",
				"obs": "sinal_obs",
			},
		),
	},
	{
		"chave": "seguranca",
		"titulo": "Segurança e ambiente",
		"perguntas": (
			{
				"campo": "areas_risco",
				"tipo": "sim_nao",
				"bom": NAO,
				"texto": "Há áreas de risco (rio, penhasco, terreno acidentado, arame farpado)?",
				"curto": "Áreas de risco",
			},
			{
				"campo": "sinalizacao_necessaria",
				"tipo": "sim_nao",
				"bom": NAO,
				"texto": "Alguma área perigosa precisa de sinalização?",
				"curto": "Sinalização de áreas perigosas",
			},
			{
				"campo": "animais_perigosos",
				"tipo": "sim_nao",
				"bom": NAO,
				"texto": "Há animais silvestres ou insetos perigosos?",
				"curto": "Animais ou insetos perigosos",
			},
			{
				"campo": "socorro_proximo",
				"tipo": "sim_nao",
				"bom": SIM,
				"texto": "Há socorro próximo (posto de saúde, hospital)?",
				"curto": "Socorro próximo",
			},
			{
				"campo": "regras_locais",
				"tipo": "sim_nao",
				"bom": SIM,
				"texto": "As regras do local são conhecidas (fogo, horários, restrições ambientais)?",
				"curto": "Regras do local",
			},
			{
				"campo": "autorizacao_responsavel",
				"tipo": "sim_nao",
				"bom": SIM,
				"texto": "Há autorização formal do responsável pelo local?",
				"curto": "Autorização do responsável",
			},
			{
				"campo": "cuidados_ambientais",
				"tipo": "sim_nao",
				"bom": SIM,
				"texto": "Os cuidados ambientais foram combinados (lixo, áreas de proteção)?",
				"curto": "Cuidados ambientais",
			},
			{
				"campo": "alternativa_chuva",
				"tipo": "sim_nao",
				"bom": SIM,
				"texto": "Há alternativa em caso de chuva, emergência médica ou outro imprevisto?",
				"curto": "Alternativa para imprevistos",
			},
		),
	},
)

PERGUNTAS = tuple(p for etapa in ETAPAS for p in etapa["perguntas"])
LIMITE_TEXTO = 2000
LIMITE_NUMERO = 999


def campo_de_obs(pergunta: dict) -> str | None:
	"""Nome do campo de observação da pergunta (sim/não e sinal têm; texto e número, não)."""
	if pergunta["tipo"] == "sim_nao":
		return pergunta.get("obs") or f"{pergunta['campo']}_obs"
	if pergunta["tipo"] == "sinal":
		return pergunta.get("obs")
	return None


def campos_da_visita() -> dict[str, str]:
	"""Todo campo de resposta editável e o seu tipo (sim_nao, sinal, numero, texto)."""
	campos: dict[str, str] = {}
	for p in PERGUNTAS:
		if p["tipo"] == "sinal":
			for campo, _ in OPERADORAS:
				campos[campo] = "sinal"
		else:
			campos[p["campo"]] = p["tipo"]
		obs = campo_de_obs(p)
		if obs:
			campos[obs] = "texto"
	campos["comentarios"] = "texto"
	return campos


CAMPOS = campos_da_visita()
# "Atualizar visita técnica" copia as respostas da última, menos os comentários finais
# (são daquela visita) e as fotos.
CAMPOS_COPIADOS = tuple(c for c in CAMPOS if c != "comentarios")
ITENS_DE_FOTO = ("Geral", *(p["curto"] for p in PERGUNTAS))


def limpar_campos(campos: dict) -> dict:
	"""Só os campos do checklist, com valores aceitos. O resto é ignorado em silêncio.

	Sim/Não e sinal fora das opções viram vazio (não respondido); número fica entre 0 e 999.
	"""
	saida = {}
	for campo, valor in (campos or {}).items():
		tipo = CAMPOS.get(campo)
		if not tipo:
			continue
		texto = "" if valor is None else str(valor).strip()
		if tipo == "sim_nao":
			saida[campo] = texto if texto in SIM_NAO else ""
		elif tipo == "sinal":
			saida[campo] = texto if texto in SINAIS else ""
		elif tipo == "numero":
			try:
				numero = int(float(texto)) if texto else 0
			except ValueError:
				numero = 0
			saida[campo] = max(0, min(numero, LIMITE_NUMERO))
		else:
			saida[campo] = texto[:LIMITE_TEXTO]
	return saida


def copiar_respostas(anterior: dict | None) -> dict:
	"""Respostas da visita anterior para começar a nova (sem fotos nem comentários)."""
	if not anterior:
		return {}
	return limpar_campos({c: anterior.get(c) for c in CAMPOS_COPIADOS if anterior.get(c) not in (None, "")})


def _texto_do_sinal(visita: dict) -> str:
	"""'Vivo e Claro bom · TIM fraco' (agrupado por qualidade)."""
	grupos: dict[str, list[str]] = {}
	for campo, nome in OPERADORAS:
		valor = visita.get(campo) or ""
		if valor:
			grupos.setdefault(valor, []).append(nome)
	partes = []
	for qualidade in SINAIS:
		nomes = grupos.get(qualidade)
		if not nomes:
			continue
		juntos = nomes[0] if len(nomes) == 1 else f"{', '.join(nomes[:-1])} e {nomes[-1]}"
		partes.append(f"{juntos} {'sem sinal' if qualidade == 'Sem' else qualidade.lower()}")
	return " · ".join(partes)


def _sinal_respondido(visita: dict) -> bool:
	return any(visita.get(campo) for campo, _ in OPERADORAS)


def _sinal_ruim(visita: dict) -> bool:
	"""Sem nenhuma operadora com sinal bom: é preciso combinar como falar com a sede."""
	respostas = [visita.get(campo) for campo, _ in OPERADORAS if visita.get(campo)]
	return bool(respostas) and "Bom" not in respostas


def situacao_da_pergunta(pergunta: dict, visita: dict) -> str:
	"""'ok', 'atencao' ou 'vazio'. Número e texto preenchidos contam como ok."""
	tipo = pergunta["tipo"]
	if tipo == "sim_nao":
		valor = visita.get(pergunta["campo"]) or ""
		if not valor:
			return "vazio"
		return "ok" if valor == pergunta["bom"] else "atencao"
	if tipo == "sinal":
		if not _sinal_respondido(visita):
			return "vazio"
		return "atencao" if _sinal_ruim(visita) else "ok"
	if tipo == "texto":
		return "ok" if str(visita.get(pergunta["campo"]) or "").strip() else "vazio"
	return "ok"


def resposta_em_texto(pergunta: dict, visita: dict) -> str:
	tipo = pergunta["tipo"]
	if tipo == "sinal":
		return _texto_do_sinal(visita)
	valor = visita.get(pergunta["campo"])
	if tipo == "numero":
		return str(int(valor or 0))
	return str(valor or "").strip()


def pontos_de_atencao(visita: dict) -> list[dict]:
	"""Respostas que pedem cuidado (o "não" que muda o plano de segurança), com a observação."""
	pontos = []
	for p in PERGUNTAS:
		if situacao_da_pergunta(p, visita) != "atencao":
			continue
		obs = campo_de_obs(p)
		pontos.append(
			{
				"campo": p["campo"],
				"texto": p["curto"],
				"resposta": resposta_em_texto(p, visita),
				"obs": str(visita.get(obs) or "").strip() if obs else "",
			}
		)
	return pontos


def sem_resposta(visita: dict) -> list[dict]:
	"""Perguntas de sim/não, sinal e texto ainda em branco, com a etapa onde estão."""
	faltam = []
	for numero, etapa in enumerate(ETAPAS, start=1):
		for p in etapa["perguntas"]:
			if p["tipo"] != "numero" and situacao_da_pergunta(p, visita) == "vazio":
				faltam.append({"campo": p["campo"], "texto": p["curto"], "etapa": numero})
	return faltam


def diferencas(anterior: dict | None, atual: dict) -> list[dict]:
	"""O que mudou de uma visita para a seguinte, em respostas (não em observações)."""
	if not anterior:
		return []
	mudou = []
	for p in PERGUNTAS:
		if p["tipo"] == "texto":
			continue
		antes, depois = resposta_em_texto(p, anterior), resposta_em_texto(p, atual)
		if antes != depois:
			mudou.append({"texto": p["curto"], "antes": antes or "—", "depois": depois or "—"})
	return mudou


def resumo_das_diferencas(mudancas: list[dict], limite: int = 3) -> str:
	"""'Chuveiros em boas condições: Sim → Não; Banheiros: 4 → 6 (+2)'."""
	if not mudancas:
		return ""
	partes = [f"{m['texto']}: {m['antes']} → {m['depois']}" for m in mudancas[:limite]]
	resto = len(mudancas) - limite
	return "; ".join(partes) + (f" (+{resto})" if resto > 0 else "")


def etapas_para_a_pagina() -> list[dict]:
	"""As etapas com as perguntas e o nome do campo de observação, para o template."""
	return [
		{
			"chave": e["chave"],
			"titulo": e["titulo"],
			"perguntas": [{**p, "obs_campo": campo_de_obs(p)} for p in e["perguntas"]],
		}
		for e in ETAPAS
	]
