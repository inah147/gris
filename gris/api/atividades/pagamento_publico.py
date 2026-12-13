"""Pagamento de atividades por quem paga: o responsável do jovem ou o próprio adulto.

Três portas para a mesma lista de "cartões de atividade" (um cartão por atividade, uma linha
por pessoa):

- ``/responsavel/atividades``: o responsável logado vê os jovens vinculados a ele e a si
  mesmo, quando participa;
- ``/meu_painel/atividades``: o associado logado vê as próprias participações. Paga só se ele
  for quem paga (adulto; o jovem paga pelo responsável);
- ``/atividade/pagar/<código>``: sem login, é o link que vai no WhatsApp. O código é do
  **destinatário** (``Token de Pagamento de Atividade``, um por pessoa, reaproveitado entre
  atividades) e mostra só o que é dele: nada de outra família.

Quem paga sai de ``cobranca.destinatario_do_participante``: adulto é todo associado que não é
da categoria Beneficiário (a idade não entra), e paga por si; o jovem paga pelo responsável.

O link da InfinitePay nunca vai na mensagem: nasce no clique em Pagar
(``cobranca.emitir_para_participante``) e volta para a página de origem com ``?pago=``, que
consulta o status a cada 5 s (``status_pelo_token``/``status_do_pagamento``). O comprovante
só aparece quando o ``receipt_url`` passa por ``is_safe_receipt_url``.
"""

from __future__ import annotations

import re
import secrets

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, cstr, get_datetime, getdate, now_datetime

from gris.api.atividades import cobranca, permissoes
from gris.utils.infinitepay import is_safe_receipt_url

TOKEN_DOCTYPE = "Token de Pagamento de Atividade"
ROTA_PUBLICA = "/atividade/pagar"
TIPOS_DE_DESTINATARIO = ("Responsavel", "Associado")
# secrets.token_urlsafe(24): 32 caracteres de [A-Za-z0-9_-].
PADRAO_TOKEN = re.compile(r"^[A-Za-z0-9_-]{32}$")

PAGO = "pago"
ISENTO = "isento"
AGUARDANDO = "aguardando"
NAO_LIBERADO = "nao_liberado"
ENCERRADO = "encerrado"
SEM_CUSTO = "sem_custo"

_MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")


# ------------------------------------------------------------------ código do link


def token_valido(token: str | None) -> bool:
	return bool(token) and bool(PADRAO_TOKEN.match(cstr(token)))


def _chave(tipo: str, destinatario: str) -> str:
	return f"{tipo}:{destinatario}"


def _nome_do_destinatario(tipo: str, destinatario: str) -> str | None:
	return frappe.db.get_value(tipo, destinatario, "nome_completo")


def obter_token(tipo: str, destinatario: str) -> str:
	"""Código do destinatário; cria no primeiro uso.

	Duas criações ao mesmo tempo esbarram no índice único de ``chave``: a segunda desfaz a
	sua e lê, com leitura bloqueante (enxerga o que a outra acabou de gravar), o código da
	primeira. Nada de cache: a fonte é a tabela.
	"""
	if tipo not in TIPOS_DE_DESTINATARIO:
		frappe.throw(_("Destinatário inválido."))
	chave = _chave(tipo, destinatario)
	atual = frappe.db.get_value(TOKEN_DOCTYPE, {"chave": chave}, "token")
	if atual:
		return atual
	nome = _nome_do_destinatario(tipo, destinatario)
	if nome is None:
		frappe.throw(_("Destinatário não encontrado."), frappe.DoesNotExistError)
	doc = frappe.get_doc(
		{
			"doctype": TOKEN_DOCTYPE,
			"destinatario_tipo": tipo,
			"destinatario": destinatario,
			"nome_destinatario": cstr(nome)[:140],
			"token": secrets.token_urlsafe(24),
			"chave": chave,
			"criado_em": now_datetime(),
		}
	)
	frappe.db.savepoint("token_atividade")
	try:
		# Criado pelo sistema (job de mensagens ou endpoint de quem gere a atividade).
		doc.insert(ignore_permissions=True)
	except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
		frappe.db.rollback(save_point="token_atividade")
		frappe.local.message_log = []
		return frappe.db.get_value(TOKEN_DOCTYPE, {"chave": chave}, "token", for_update=True)
	return doc.token


def destinatario_do_token(token: str | None) -> tuple[str, str] | None:
	"""(tipo, name) dono do código, ou None para código inexistente ou malformado."""
	if not token_valido(token):
		return None
	linha = frappe.db.get_value(
		TOKEN_DOCTYPE, {"token": cstr(token)}, ["destinatario_tipo", "destinatario"], as_dict=True
	)
	if not linha or linha.destinatario_tipo not in TIPOS_DE_DESTINATARIO:
		return None
	return (linha.destinatario_tipo, linha.destinatario)


def url_publica(tipo: str, destinatario: str) -> str:
	try:
		base = frappe.utils.get_url()
	except Exception:
		base = f"https://{frappe.local.site}"
	return f"{base.rstrip('/')}{ROTA_PUBLICA}/{obter_token(tipo, destinatario)}"


# ------------------------------------------------------------------ cartões (puro)


def _quando_curto(dt) -> str:
	return cobranca.quando(dt)


def _dia_e_mes(dt) -> tuple[str, str]:
	dt = get_datetime(dt)
	return f"{dt.day:02d}", _MESES[dt.month - 1]


def estado_da_pessoa(p, status_cobranca: str, cobrar) -> str:
	"""Estado que a linha mostra: pago, isento, aguardando, não liberado ou encerrado.

	``status_cobranca`` é o da janela (``status_pelo_relogio``): a página não espera o job
	para mostrar que abriu ou fechou. O participante removido nem chega aqui.
	"""
	if not cint(cobrar):
		return SEM_CUSTO
	if cstr(p.get("status_pagamento")) == cobranca.PAGO:
		return PAGO
	status = cobranca.status_do_participante(p, status_cobranca, 1)
	return {
		cobranca.ISENTO: ISENTO,
		cobranca.AGUARDANDO: AGUARDANDO,
		cobranca.NAO_LIBERADO: NAO_LIBERADO,
	}.get(status, ENCERRADO)


def _texto_do_estado(estado: str, p, fin) -> str:
	if estado == PAGO:
		return f"Pago em {getdate(p.get('pago_em')).strftime('%d/%m')}" if p.get("pago_em") else "Pago"
	if estado == ISENTO:
		return "Isento"
	if estado == AGUARDANDO:
		return "Aguardando pagamento"
	if estado == NAO_LIBERADO:
		if fin and fin.get("status") == cobranca.AGENDADO and fin.get("inicio_pagamento"):
			return f"Abre em {get_datetime(fin.inicio_pagamento).strftime('%d/%m')}"
		return "Pagamento ainda não liberado"
	if estado == ENCERRADO:
		return "Prazo encerrado"
	return ""


def _nota_da_atividade(status: str, fin, coordenacao: str, mensagens: bool) -> str:
	if status == cobranca.AGENDADO and fin.get("inicio_pagamento"):
		nota = f"O pagamento abre em {_quando_curto(fin.inicio_pagamento)}."
		return f"{nota} Você recebe o aviso pelo WhatsApp." if mensagens else nota
	if status in (cobranca.ENCERRADO, cobranca.FINALIZADO) and fin.get("limite_vendas"):
		nota = f"O prazo terminou em {get_datetime(fin.limite_vendas).strftime('%d/%m')}."
		if coordenacao:
			nota += f" Fale com {coordenacao} (coordenação) se ainda quiser participar."
		return nota
	return ""


def montar_cartoes(
	linhas,
	atividades: dict,
	financeiros: dict,
	coordenacao: dict,
	comprovantes: dict,
	pode_pagar,
	agora,
	so_com_cobranca: bool = False,
) -> list[dict]:
	"""Cartões por atividade, na ordem do início, a partir das linhas já filtradas.

	Função pura: recebe o que as consultas trouxeram. ``pode_pagar(p)`` diz se quem vê a
	página paga por aquela pessoa (o botão Pagar só aparece aí).
	"""
	cartoes: dict[str, dict] = {}
	for p in linhas:
		atv = atividades.get(p.get("atividade"))
		if not atv or cint(p.get("removido")):
			continue
		fin = financeiros.get(atv.name)
		cobrar = cint(atv.get("tem_cobranca")) and fin and cint(fin.get("cobrar"))
		if so_com_cobranca and (not cobrar or fin.get("status") == cobranca.RASCUNHO):
			continue
		status = (
			cobranca.status_pelo_relogio(fin.status, fin.inicio_pagamento, fin.limite_vendas, agora)
			if cobrar
			else ""
		)
		cartao = cartoes.get(atv.name)
		if not cartao:
			dia, mes = _dia_e_mes(atv.inicio)
			from gris.api.calendario.atividades import quando

			local = ", ".join(
				x for x in (cstr(atv.get("local")).strip(), cstr(atv.get("cidade")).strip()) if x
			)
			cartao = cartoes[atv.name] = {
				"atividade": atv.name,
				"titulo": cstr(atv.atividade),
				"dia": dia,
				"mes": mes,
				"inicio": str(get_datetime(atv.inicio)),
				"quando": quando(atv.inicio, atv.termino),
				"local": local,
				"cobra": bool(cobrar),
				"status": status,
				"limite": _quando_curto(fin.limite_vendas) if cobrar and status == cobranca.RECEBENDO else "",
				"coordenacao": coordenacao.get(atv.name, ""),
				"nota": _nota_da_atividade(
					status,
					fin or {},
					coordenacao.get(atv.name, ""),
					bool(cobrar and cint(fin.get("enviar_mensagens"))),
				)
				if cobrar
				else "",
				"pessoas": [],
			}
		estado = estado_da_pessoa(p, status, cobrar)
		comprovante = comprovantes.get(p.get("name")) if estado == PAGO else None
		paga = bool(pode_pagar(p))
		cartao["pessoas"].append(
			{
				"participante": p.get("name"),
				"nome": cstr(p.get("nome")),
				"secao": cstr(p.get("secao"))
				or ("Responsável" if p.get("tipo_pessoa") == "Responsavel" else ""),
				"valor": cobranca.arredondar(p.get("valor_final")),
				"estado": estado,
				"texto": _texto_do_estado(estado, p, fin),
				"comprovante": comprovante if is_safe_receipt_url(comprovante) else None,
				"pode_pagar": paga and estado == AGUARDANDO,
				"paga_outro": not paga and estado == AGUARDANDO,
			}
		)
	for cartao in cartoes.values():
		cartao["pessoas"].sort(key=lambda x: x["nome"].casefold())
		cartao["tem_aguardando"] = any(x["estado"] == AGUARDANDO for x in cartao["pessoas"])
	return sorted(cartoes.values(), key=lambda c: (c["inicio"], c["titulo"]))


# ------------------------------------------------------------------ leitura


CAMPOS = (
	"name",
	"atividade",
	"tipo_pessoa",
	"pessoa",
	"nome",
	"secao",
	"adulto",
	"categoria",
	"valor_categoria",
	"valor_final",
	"ajuste",
	"status_pagamento",
	"removido",
	"cobranca",
	"pago_em",
)


def _linhas_das_pessoas(associados: list[str], responsavel: str | None) -> list[frappe._dict]:
	linhas = []
	if associados:
		linhas += frappe.get_all(
			cobranca.PARTICIPANTE,
			filters={"tipo_pessoa": "Associado", "pessoa": ["in", associados], "removido": 0},
			fields=list(CAMPOS),
		)
	if responsavel:
		linhas += frappe.get_all(
			cobranca.PARTICIPANTE,
			filters={"tipo_pessoa": "Responsavel", "pessoa": responsavel, "removido": 0},
			fields=list(CAMPOS),
		)
	return linhas


def _atividades_abertas(nomes: list[str], hoje) -> dict[str, frappe._dict]:
	"""As atividades das linhas que ainda não terminaram e usam a lista de participantes."""
	if not nomes:
		return {}
	return {
		a.name: a
		for a in frappe.get_all(
			"Calendario",
			filters={
				"name": ["in", nomes],
				"termino": [">=", str(hoje)],
				"tem_participantes": 1,
				"sem_atividade": 0,
				"abertura_geral": 0,
			},
			fields=["name", "atividade", "inicio", "termino", "local", "cidade", "tem_cobranca", "publico"],
		)
	}


def _financeiros(nomes: list[str]) -> dict[str, frappe._dict]:
	if not nomes:
		return {}
	return {
		f.name: f
		for f in frappe.get_all(
			cobranca.DOCTYPE,
			filters={"name": ["in", nomes]},
			fields=["name", "status", "cobrar", "inicio_pagamento", "limite_vendas", "enviar_mensagens"],
		)
	}


def _coordenacao(nomes: list[str]) -> dict[str, str]:
	"""Primeiro coordenador de cada atividade (só o nome), numa consulta."""
	if not nomes:
		return {}
	saida: dict[str, str] = {}
	for linha in frappe.get_all(
		"Calendario Coordenador",
		filters={"parenttype": "Calendario", "parent": ["in", nomes]},
		fields=["parent", "nome", "associado"],
		order_by="idx asc",
	):
		if linha.parent not in saida and cstr(linha.nome).strip():
			saida[linha.parent] = cstr(linha.nome).strip()
	return saida


def _comprovantes(linhas) -> dict[str, str]:
	"""``receipt_url`` da cobrança paga de cada participante (só as de URL segura)."""
	cobrancas = [p.cobranca for p in linhas if p.cobranca and p.status_pagamento == cobranca.PAGO]
	if not cobrancas:
		return {}
	saida = {}
	for c in frappe.get_all(
		cobranca.COBRANCA,
		filters={"name": ["in", cobrancas], "status": cobranca.COB_PAGA},
		fields=["participante_atividade", "receipt_url"],
	):
		if is_safe_receipt_url(c.receipt_url):
			saida[c.participante_atividade] = c.receipt_url
	return saida


def cartoes_de(linhas, pode_pagar, so_com_cobranca: bool = False, agora=None) -> list[dict]:
	"""Consulta o que falta (atividades, cobranças, coordenação, comprovantes) e monta."""
	agora = agora or now_datetime()
	atividades = _atividades_abertas(sorted({p.atividade for p in linhas}), getdate(agora))
	linhas = [p for p in linhas if p.atividade in atividades]
	nomes = sorted(atividades)
	return montar_cartoes(
		linhas,
		atividades,
		_financeiros(nomes),
		_coordenacao(nomes),
		_comprovantes(linhas),
		pode_pagar,
		agora,
		so_com_cobranca,
	)


def _vinculos_de(responsavel: str) -> list[str]:
	return frappe.get_all(
		"Responsavel Vinculo",
		filters={"responsavel": responsavel, "beneficiario_associado": ["is", "set"]},
		pluck="beneficiario_associado",
	)


def linhas_do_responsavel(responsavel: str) -> list[frappe._dict]:
	"""O que o responsável paga: os jovens vinculados, ele mesmo como responsável e, se ele
	também é associado adulto (escotista, dirigente…), as inscrições dele como associado."""
	return linhas_dos_beneficiarios(responsavel) + linhas_proprias_do_responsavel(responsavel)


def linhas_dos_beneficiarios(responsavel: str) -> list[frappe._dict]:
	"""Só os jovens vinculados ao responsável (o adulto vinculado paga por si)."""
	proprios = set(cobranca.associados_da_mesma_pessoa(responsavel))
	jovens = [j for j in _vinculos_de(responsavel) if j not in proprios]
	return [p for p in _linhas_das_pessoas(jovens, None) if not cint(p.adulto)]


def linhas_proprias_do_responsavel(responsavel: str) -> list[frappe._dict]:
	"""As inscrições da própria pessoa: como responsável e como associado adulto."""
	proprios = cobranca.associados_da_mesma_pessoa(responsavel)
	return [
		p
		for p in _linhas_das_pessoas(proprios, responsavel)
		if p.tipo_pessoa == "Responsavel" or cint(p.adulto)
	]


def _paga_por_si(p, vinculos: dict) -> bool:
	"""O associado é quem paga por esta participação (adulto, ou jovem sem responsável)."""
	if cint(p.adulto):
		return True
	return cobranca.destinatario_do_participante(p, vinculos) == ("Associado", p.pessoa)


def linhas_do_associado(associado: str) -> list[frappe._dict]:
	"""As inscrições do associado, inclusive a feita pelo cadastro de Responsável da mesma
	pessoa (o escotista que entrou na lista como responsável continua vendo em "Minhas
	atividades")."""
	responsavel = cobranca.responsaveis_da_mesma_pessoa([associado]).get(associado)
	return _linhas_das_pessoas([associado], responsavel)


def linhas_do_token(token: str | None) -> tuple[tuple[str, str] | None, list[frappe._dict]]:
	"""Destinatário do código e as participações pelas quais ele paga. Nada de outra família."""
	dono = destinatario_do_token(token)
	if not dono:
		return None, []
	tipo, nome = dono
	if tipo == "Responsavel":
		return dono, linhas_do_responsavel(nome)
	linhas = linhas_do_associado(nome)
	vinculos = cobranca._vinculos(linhas)
	return dono, [p for p in linhas if _paga_por_si(p, vinculos)]


# ------------------------------------------------------------------ contexto das páginas


def contexto_do_responsavel(responsavel: str | None, com_as_proprias: bool = False) -> dict:
	"""Painel do Responsável: os beneficiários e, para quem não tem Meu Painel (o responsável
	que não é associado), também as inscrições dele, que não teriam outro lugar."""
	if not responsavel:
		return {"proprias": [], "beneficiarios": []}
	return {
		"proprias": (
			cartoes_de(linhas_proprias_do_responsavel(responsavel), lambda p: True) if com_as_proprias else []
		),
		"beneficiarios": cartoes_de(linhas_dos_beneficiarios(responsavel), lambda p: True),
	}


def contexto_do_painel(associado: str | None, responsavel: str | None) -> dict:
	"""Meu Painel: as atividades da pessoa e, se ela também é responsável, as dos beneficiários."""
	return {
		"proprias": contexto_do_associado(associado),
		"beneficiarios": (
			cartoes_de(linhas_dos_beneficiarios(responsavel), lambda p: True) if responsavel else []
		),
	}


def contexto_do_associado(associado: str | None) -> list[dict]:
	if not associado:
		return []
	linhas = linhas_do_associado(associado)
	vinculos = cobranca._vinculos(linhas)
	return cartoes_de(linhas, lambda p: _paga_por_si(p, vinculos))


def contexto_do_token(token: str | None) -> dict | None:
	"""Dados da página pública, ou None para código inválido."""
	dono, linhas = linhas_do_token(token)
	if not dono:
		return None
	tipo, nome = dono
	nome_completo = cstr(_nome_do_destinatario(tipo, nome))
	return {
		"primeiro_nome": nome_completo.split()[0].title() if nome_completo.strip() else "",
		"cartoes": cartoes_de(linhas, lambda p: True, so_com_cobranca=True),
	}


def contato_do_administrativo() -> dict:
	"""Nome e telefone de quem responde pela UEL, para a página de link inválido."""
	from gris.api.recepcao_mensagens import _buscar_responsavel_administrativo

	adm = _buscar_responsavel_administrativo() or {}
	return {"nome": cstr(adm.get("nome_completo")).strip(), "telefone": cstr(adm.get("telefone")).strip()}


# ------------------------------------------------------------------ status e pagamento


def situacao(participante: str) -> dict:
	"""O que a página mostra depois de voltar da InfinitePay. Só leitura."""
	p = frappe.db.get_value(cobranca.PARTICIPANTE, participante, [*CAMPOS], as_dict=True)
	if not p:
		return {"ok": False, "mensagem": _("Participante não encontrado.")}
	atv = frappe.db.get_value("Calendario", p.atividade, ["atividade", "tem_cobranca"], as_dict=True) or {}
	fin = cobranca.financeiro(p.atividade)
	cobrar = cint(atv.get("tem_cobranca")) and fin and cint(fin.cobrar)
	status = (
		cobranca.status_pelo_relogio(fin.status, fin.inicio_pagamento, fin.limite_vendas, now_datetime())
		if cobrar
		else ""
	)
	estado = ENCERRADO if cint(p.removido) else estado_da_pessoa(p, status, cobrar)
	comprovante = _comprovantes([p]).get(p.name) if estado == PAGO else None
	pago_em = get_datetime(p.pago_em) if p.pago_em else None
	return {
		"ok": True,
		"participante": p.name,
		"estado": estado,
		"nome": cstr(p.nome),
		"primeiro_nome": cstr(p.nome).split()[0] if cstr(p.nome).strip() else "",
		"atividade": cstr(atv.get("atividade")),
		"valor": cobranca.arredondar(p.valor_final),
		"pago_em": pago_em.strftime("%d/%m/%Y às %H:%M") if pago_em else "",
		"comprovante": comprovante,
	}


def confirmado_entre(cartoes: list[dict], participante: str | None) -> dict | None:
	"""Celebração do "Pagamento confirmado!" quando a página volta com ``?confirmado=``.

	Só para um participante que a própria página já mostra (os cartões de quem está vendo)
	e que está de fato pago; qualquer outro valor na URL é ignorado em silêncio.
	"""
	alvo = cstr(participante).strip()
	if not alvo:
		return None
	visiveis = {p["participante"] for c in cartoes for p in c.get("pessoas") or []}
	if alvo not in visiveis:
		return None
	dados = situacao(alvo)
	return dados if dados.get("ok") and dados.get("estado") == PAGO else None


def _participante_do_token(token: str | None, participante: str | None) -> str:
	_dono, linhas = linhas_do_token(token)
	alvo = cstr(participante)
	if not alvo or alvo not in {p.name for p in linhas}:
		# Mesmo erro para código inválido e para participante de outra família.
		frappe.throw(_("Link inválido."), frappe.PermissionError)
	return alvo


# Sem login: o código do link é a credencial, e só abre as participações da família dele.
@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep
@rate_limit(key="token", limit=10, seconds=60)
def gerar_link_pelo_token(token: str, participante: str) -> dict:
	"""Link da InfinitePay para uma participação da família do código (página sem login).

	Só as participações que o próprio código mostra; os erros previstos (fora da janela, já
	pago, InfinitePay fora do ar) voltam como dado.
	"""
	alvo = _participante_do_token(token, participante)
	frappe.db.savepoint("link_token_atividade")
	try:
		resultado = cobranca.emitir_para_participante(alvo, f"{ROTA_PUBLICA}/{token}")
	except frappe.ValidationError as erro:
		frappe.db.rollback(save_point="link_token_atividade")
		return {"ok": False, "mensagem": cobranca._mensagem_da_excecao(erro)}
	return {"ok": True, "link": resultado["link"]}


@frappe.whitelist(allow_guest=True, methods=["GET"])  # nosemgrep
@rate_limit(key="token", limit=40, seconds=60)
def status_pelo_token(token: str, participante: str) -> dict:
	"""Status de uma participação da família do código, para o "Confirmando pagamento…"."""
	return situacao(_participante_do_token(token, participante))


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=40, seconds=60)
def status_do_pagamento(participante: str) -> dict:
	"""O mesmo, para as páginas com login: quem paga por aquela pessoa ou quem gere."""
	permissoes.exigir_login()
	p = frappe.db.get_value(
		cobranca.PARTICIPANTE,
		cstr(participante),
		["name", "atividade", "tipo_pessoa", "pessoa"],
		as_dict=True,
	)
	if not p:
		frappe.throw(_("Participante não encontrado."), frappe.DoesNotExistError)
	if not (permissoes.pode_gerir_atividade(p.atividade) or cobranca.eh_destinatario(p)):
		frappe.throw(_("Você não pode ver este pagamento."), frappe.PermissionError)
	return situacao(p.name)


@rate_limit(limit=30, seconds=60)
def limitar_pagina() -> None:
	"""Rate limit da página pública por IP (chamado no ``get_context``)."""


def proteger_resposta(response, request) -> None:
	"""Hook ``after_request``: o código não vaza no Referer nem vai para buscador."""
	if response is None or request is None:
		return
	if not (request.path or "").startswith(f"{ROTA_PUBLICA}/"):
		return
	response.headers["Referrer-Policy"] = "no-referrer"
	response.headers["X-Robots-Tag"] = "noindex, nofollow"
	response.headers["Cache-Control"] = "no-store"
