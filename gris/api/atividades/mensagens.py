"""Mensagens de WhatsApp da cobrança de atividades e a virada da janela de pagamento.

Três mensagens (textos padrão em ``MODELOS``; editáveis em ``Configuracoes de Atividades``):

- **abertura**: quando o pagamento abre, uma mensagem por destinatário (o responsável junta os
  irmãos; o adulto recebe a dele), sempre com o link do Gris (``/atividade/pagar/<código>``),
  nunca o da InfinitePay. Se todos os jovens dele estão isentos, não sai;
- **inclusão**: alguém incluído à mão com o pagamento já aberto recebe o aviso dele;
- **encerramento**: passada a data-limite, os links pendentes são cancelados e o grupo do
  financeiro recebe o resumo (arrecadado, pagos de cobrados, isentos).

Também "Reenviar link" (RF-48): a mensagem de abertura de novo, só para um destinatário, no
máximo uma vez a cada 12 h.

O job ``processar_janelas`` (de hora em hora) e ``processar_atividade`` (enfileirado logo
depois de uma gravação que abre ou fecha a janela) fazem a mesma coisa e são idempotentes:
cada atividade é tratada com a linha do ``Financeiro da Atividade`` travada (``FOR UPDATE``) e
os carimbos ``abertura_avisada_em``/``encerramento_avisado_em`` dizem que aquele passo já foi
feito. Rodar duas vezes, ou duas ao mesmo tempo, não manda nada de novo. O carimbo é gravado
mesmo quando a mensagem está desligada: ligar as mensagens depois não dispara uma abertura
atrasada. "Estender prazo" (``cobranca._mudar_status`` de Encerrado para Recebendo) zera o
carimbo do encerramento, que então avisa de novo quando fechar.

Interruptores: cada mensagem tem o seu em duas camadas, e só sai com as duas ligadas.
Na atividade, ``msg_abertura``, ``msg_inclusao`` e ``msg_encerramento`` do ``Financeiro da
Atividade`` (aba Pagamentos); para todas, ``msg_abertura_pagamento``,
``msg_participante_incluido`` e ``msg_encerramento_financeiro`` (Check do Single, lidos com
``get_singles_dict``). Nas duas, campo ausente vale ligado. O reenvio segue a abertura. As mensagens entram na fila do WhatsApp
(``gris.utils.whatsapp``) e ficam no ``Log de Mensagem`` com a referência da atividade.
"""

from __future__ import annotations

import re
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, cstr, get_datetime, get_url, now_datetime

from gris.api.atividades import cobranca, permissoes

SINGLE = "Configuracoes de Atividades"

ABERTURA = "abertura"
INCLUSAO = "inclusao"
ENCERRAMENTO = "encerramento"

INTERRUPTOR = {
	ABERTURA: "msg_abertura_pagamento",
	INCLUSAO: "msg_participante_incluido",
	ENCERRAMENTO: "msg_encerramento_financeiro",
}
CAMPO_DA_ATIVIDADE = {
	ABERTURA: "msg_abertura",
	INCLUSAO: "msg_inclusao",
	ENCERRAMENTO: "msg_encerramento",
}
CAMPO_DO_MODELO = {
	ABERTURA: "modelo_msg_abertura",
	INCLUSAO: "modelo_msg_incluido",
	ENCERRAMENTO: "modelo_msg_encerramento",
}
ASSUNTO = {
	ABERTURA: "Atividade — abertura do pagamento",
	INCLUSAO: "Atividade — inclusão",
	ENCERRAMENTO: "Atividade — encerramento",
}
ASSUNTO_REENVIO = "Atividade — reenvio do link"

TIPO_RESPONSAVEL_DO_ASSOCIADO = "Responsável do associado"
TIPO_ASSOCIADO = "Associado"
TIPO_PARTICIPANTE = "Participante de atividade"
TIPO_GRUPO_FINANCEIRO = "Grupo do financeiro"

INTERVALO_DO_REENVIO = timedelta(hours=12)
# Encerramento muito antigo (cobrança fechada antes de existir o job) não vira mensagem.
ENCERRAMENTO_RECENTE = timedelta(days=7)

MODELOS = {
	ABERTURA: (
		"Olá, {nome_destinatario}! 👋\n\n"
		"O pagamento da atividade *{atividade}* já está liberado no Gris.\n\n"
		"📅 {quando}\n"
		"📍 {local}\n\n"
		"{lista_participantes}\n\n"
		"Pague até *{limite}* por este link:\n"
		"{link}\n\n"
		"Qualquer dúvida, fale com {coordenador} ({telefone_coordenador})."
	),
	INCLUSAO: (
		"Olá, {nome_destinatario}!\n\n"
		"{nome_participante} foi incluído(a) na atividade *{atividade}* ({quando}).\n\n"
		"Valor: R$ {valor}. Pague até *{limite}* por este link:\n"
		"{link}"
	),
	ENCERRAMENTO: (
		"💰 *Pagamentos encerrados — {atividade}*\n\n"
		"Período: {inicio_pagamento} a {limite}\n"
		"Arrecadado: *R$ {arrecadado}*\n"
		"Pagaram: {pagos} de {cobrados} ({isentos} isentos)\n\n"
		"Valor a disponibilizar para a atividade: *R$ {arrecadado}*\n"
		"Coordenação: {coordenadores}\n\n"
		"Registrar repasse e finalizar: {link_financeiro}"
	),
}

_VARIAVEL = re.compile(r"\{(\w+)\}")


# ------------------------------------------------------------------ funções puras


def aplicar_modelo(modelo: str, valores: dict) -> str:
	"""Troca ``{variável}`` pelo valor. Variável desconhecida fica como está (dicionário fechado).

	A linha cujas variáveis estão todas vazias sai inteira (ex.: "fale com" sem coordenação),
	e o "()" de um telefone vazio também.
	"""
	linhas = []
	for linha in cstr(modelo).split("\n"):
		nomes = [n for n in _VARIAVEL.findall(linha) if n in valores]
		if nomes and all(not cstr(valores[n]).strip() for n in nomes):
			continue
		linhas.append(
			_VARIAVEL.sub(lambda m: cstr(valores[m.group(1)]) if m.group(1) in valores else m.group(0), linha)
		)
	texto = "\n".join(linhas).replace(" ()", "")
	return re.sub(r"\n{3,}", "\n\n", texto).strip()


def valor_br(valor) -> str:
	"""180,00 / 1.234,50 (sem o "R$", que o modelo já traz)."""
	return cobranca.moeda(valor)[3:]


def primeiro_nome(nome: str) -> str:
	partes = cstr(nome).split()
	return partes[0].title() if partes else ""


def lista_de_nomes(nomes: list[str]) -> str:
	nomes = [n for n in nomes if n]
	if len(nomes) <= 1:
		return "".join(nomes)
	return f"{', '.join(nomes[:-1])} e {nomes[-1]}"


def mensagens_de_abertura(participantes, vinculos: dict) -> list[dict]:
	"""Uma entrada por destinatário, com os jovens dele, na ordem em que aparecem.

	Entram as linhas não removidas aguardando pagamento ou isentas; o destinatário cujos jovens
	estão todos isentos fica de fora (nada a pagar). ``de_menor`` marca quem recebe por um
	jovem (o responsável, ou o cadastro do jovem sem responsável vinculado).
	"""
	grupos: dict[tuple, dict] = {}
	for p in participantes:
		if cint(p.get("removido")) or p.get("status_pagamento") not in (cobranca.AGUARDANDO, cobranca.ISENTO):
			continue
		chave = cobranca.destinatario_do_participante(p, vinculos)
		grupo = grupos.setdefault(chave, {"destinatario": chave, "jovens": [], "de_menor": False})
		grupo["de_menor"] = grupo["de_menor"] or cobranca.eh_jovem(p)
		grupo["jovens"].append(
			{
				"participante": p.get("name"),
				"pessoa": p.get("pessoa") if p.get("tipo_pessoa") == "Associado" else None,
				"nome": cstr(p.get("nome")).strip(),
				"valor": cobranca.arredondar(p.get("valor_final")),
				"isento": p.get("status_pagamento") == cobranca.ISENTO,
			}
		)
	saida = []
	for grupo in grupos.values():
		if all(j["isento"] for j in grupo["jovens"]):
			continue
		grupo["jovens"].sort(key=lambda j: j["nome"].casefold())
		saida.append(grupo)
	return saida


def lista_participantes(jovens: list[dict]) -> str:
	return "\n".join(
		f"• {j['nome']} — isento" if j["isento"] else f"• {j['nome']} — R$ {valor_br(j['valor'])}"
		for j in jovens
	)


def tipo_do_log(destinatario: tuple[str, str], de_menor: bool) -> str:
	if de_menor:
		return TIPO_RESPONSAVEL_DO_ASSOCIADO
	return TIPO_ASSOCIADO if destinatario[0] == "Associado" else TIPO_PARTICIPANTE


# ------------------------------------------------------------------ configuração


def configuracoes() -> dict:
	return frappe.db.get_singles_dict(SINGLE) or {}


def ligada(config: dict, tipo: str) -> bool:
	"""Interruptor global da mensagem. Campo que nunca foi gravado vale ligado."""
	valor = config.get(INTERRUPTOR[tipo])
	return True if valor is None or valor == "" else bool(cint(valor))


def ligada_na_atividade(fin, tipo: str) -> bool:
	"""Interruptor da mensagem nesta atividade (``Financeiro da Atividade``). Ausente vale ligado."""
	valor = fin.get(CAMPO_DA_ATIVIDADE[tipo]) if fin else None
	return True if valor is None or valor == "" else bool(cint(valor))


def modelo(config: dict, tipo: str) -> str:
	return cstr(config.get(CAMPO_DO_MODELO[tipo])).strip() or MODELOS[tipo]


# ------------------------------------------------------------------ dados da atividade


def _coordenacao(atividade: str) -> list[frappe._dict]:
	nomes = frappe.get_all(
		"Calendario Coordenador",
		filters={"parenttype": "Calendario", "parent": atividade},
		pluck="associado",
		order_by="idx asc",
	)
	if not nomes:
		return []
	dados = {
		a.name: a
		for a in frappe.get_all(
			"Associado", filters={"name": ["in", nomes]}, fields=["name", "nome_completo", "telefone"]
		)
	}
	return [dados[n] for n in nomes if n in dados]


def valores_da_atividade(atividade: str) -> dict:
	from gris.api.calendario.atividades import quando

	atv = frappe.db.get_value(
		"Calendario", atividade, ["atividade", "inicio", "termino", "local", "cidade"], as_dict=True
	)
	fin = cobranca.financeiro(atividade) or frappe._dict()
	coordenacao = _coordenacao(atividade)
	primeiro = coordenacao[0] if coordenacao else frappe._dict()
	return {
		"atividade": cstr(atv.atividade),
		"quando": quando(atv.inicio, atv.termino),
		"local": ", ".join(x for x in (cstr(atv.local).strip(), cstr(atv.cidade).strip()) if x),
		"limite": cobranca.quando(fin.get("limite_vendas")),
		"inicio_pagamento": cobranca.quando(fin.get("inicio_pagamento")),
		"coordenador": cstr(primeiro.get("nome_completo")).strip(),
		"telefone_coordenador": cstr(primeiro.get("telefone")).strip(),
		"coordenadores": lista_de_nomes([cstr(c.nome_completo).strip() for c in coordenacao]),
	}


def textos_de_exemplo(atividade: str, config: dict | None = None) -> dict[str, str]:
	"""Como cada mensagem sai nesta atividade, para o "Ver texto" da aba Pagamentos.

	Os dados são os da atividade; o destinatário e o participante são de exemplo. O
	encerramento sai com os totais de agora.
	"""
	config = configuracoes() if config is None else config
	valores = {
		**valores_da_atividade(atividade),
		"nome_destinatario": "Ana",
		"link": f"{get_url()}/atividade/pagar/…",
	}
	return {
		ABERTURA: aplicar_modelo(
			modelo(config, ABERTURA),
			{**valores, "lista_participantes": "• Pedro — R$ 180,00\n• Laura — R$ 180,00"},
		),
		INCLUSAO: aplicar_modelo(
			modelo(config, INCLUSAO), {**valores, "nome_participante": "Pedro", "valor": "180,00"}
		),
		ENCERRAMENTO: texto_de_encerramento(atividade, config),
	}


def contatos(grupos: list[dict]) -> dict[tuple, dict]:
	"""Nome e telefone de cada destinatário, em duas consultas.

	Responsável: celular (ou o secundário). Adulto: o telefone dele. Jovem sem responsável
	vinculado: o responsável que o cadastro guarda.
	"""
	responsaveis = sorted({g["destinatario"][1] for g in grupos if g["destinatario"][0] == "Responsavel"})
	associados = sorted({g["destinatario"][1] for g in grupos if g["destinatario"][0] == "Associado"})
	saida: dict[tuple, dict] = {}
	if responsaveis:
		for r in frappe.get_all(
			"Responsavel",
			filters={"name": ["in", responsaveis]},
			fields=["name", "nome_completo", "celular", "telefone_secundario"],
		):
			saida[("Responsavel", r.name)] = {
				"nome": cstr(r.nome_completo),
				"telefone": cstr(r.celular or r.telefone_secundario).strip(),
			}
	if associados:
		de_menor = {
			g["destinatario"][1] for g in grupos if g["destinatario"][0] == "Associado" and g["de_menor"]
		}
		for a in frappe.get_all(
			"Associado",
			filters={"name": ["in", associados]},
			fields=[
				"name",
				"nome_completo",
				"telefone",
				"telefone_cobranca",
				"nome_responsavel_1",
				"telefone_responsavel_1",
			],
		):
			if a.name in de_menor:
				saida[("Associado", a.name)] = {
					"nome": cstr(a.nome_responsavel_1 or a.nome_completo),
					"telefone": cstr(a.telefone_responsavel_1 or a.telefone_cobranca or a.telefone).strip(),
				}
			else:
				saida[("Associado", a.name)] = {
					"nome": cstr(a.nome_completo),
					"telefone": cstr(a.telefone or a.telefone_cobranca).strip(),
				}
	return saida


def _participantes_da_atividade(atividade: str) -> list[frappe._dict]:
	return frappe.get_all(
		cobranca.PARTICIPANTE,
		filters={"atividade": atividade, "removido": 0},
		fields=list(cobranca.CAMPOS_DO_PARTICIPANTE),
		order_by="nome asc",
	)


# ------------------------------------------------------------------ envio


def _enviar_para(
	atividade: str, grupo: dict, contato: dict, texto: str, assunto: str, chave: str
) -> str | None:
	"""Põe a mensagem na fila do WhatsApp. Sem telefone, registra a falha no Log de Mensagem."""
	from gris.utils import whatsapp
	from gris.utils.notificacoes import caminho, notificar

	jovem = next((j["pessoa"] for j in grupo["jovens"] if j.get("pessoa")), None)
	contexto = {
		"assunto": assunto,
		"destinatario_tipo": tipo_do_log(grupo["destinatario"], grupo["de_menor"]),
		"destinatario_nome": cstr(contato.get("nome"))[:140],
		"associado": jovem,
	}
	telefone = cstr(contato.get("telefone")).strip()
	if not telefone:
		whatsapp._registrar_log(
			contexto,
			numero="",
			conteudo=texto,
			status=whatsapp.STATUS_FALHOU,
			erro="Sem telefone cadastrado para quem paga por esta participação.",
		)
		return None
	return notificar(
		_usuario_do_destinatario(grupo, telefone),
		"atividade.pagamento",
		titulo=f"Pagamento: {_nome_da_atividade(atividade)}",
		resumo=RESUMO_DA_CENTRAL.get(assunto, RESUMO_DA_CENTRAL[ASSUNTO[ABERTURA]]),
		link=caminho(_link(*grupo["destinatario"])),
		rotulo_acao="Pagar",
		referencia=("Calendario", atividade),
		whatsapp={
			"numero": telefone,
			"mensagem": texto,
			"contexto": contexto,
			"fila": {"chave_agrupamento": chave, "referencia": (cobranca.DOCTYPE, atividade)},
		},
	).log_whatsapp


# Resumo da central (e da tela bloqueada): sem valor nem nome de participante.
RESUMO_DA_CENTRAL = {
	ASSUNTO[ABERTURA]: "O pagamento já está liberado no Gris.",
	ASSUNTO[INCLUSAO]: "Há uma nova participação para pagar no Gris.",
	ASSUNTO_REENVIO: "Aqui está de novo o link para pagar no Gris.",
}


def _nome_da_atividade(atividade: str) -> str:
	return cstr(frappe.db.get_value("Calendario", atividade, "atividade")).strip() or "atividade"


def _usuario_do_destinatario(grupo: dict, telefone: str) -> str | None:
	"""Quem lê a central: o responsável, o associado adulto ou o dono único do telefone."""
	from gris.utils import notificacoes_usuarios as usuarios

	tipo, nome = grupo["destinatario"]
	if tipo == "Responsavel":
		return usuarios.usuario_do_responsavel(nome) or usuarios.usuario_por_telefone(telefone)
	if tipo == "Associado" and not grupo.get("de_menor"):
		return usuarios.usuario_do_associado(nome) or usuarios.usuario_por_telefone(telefone)
	return usuarios.usuario_por_telefone(telefone)


def _texto_de_abertura(config: dict, valores: dict, grupo: dict, contato: dict) -> str:
	tipo, nome = grupo["destinatario"]
	return aplicar_modelo(
		modelo(config, ABERTURA),
		{
			**valores,
			"nome_destinatario": primeiro_nome(contato.get("nome")),
			"lista_participantes": lista_participantes(grupo["jovens"]),
			"link": _link(tipo, nome),
		},
	)


def _link(tipo: str, nome: str) -> str:
	from gris.api.atividades.pagamento_publico import url_publica

	return url_publica(tipo, nome)


def enviar_abertura(atividade: str, config: dict | None = None) -> int:
	"""Uma mensagem por destinatário com pagamento a fazer. Devolve quantas foram para a fila."""
	config = configuracoes() if config is None else config
	linhas = _participantes_da_atividade(atividade)
	grupos = mensagens_de_abertura(linhas, cobranca._vinculos(linhas))
	if not grupos:
		return 0
	valores = valores_da_atividade(atividade)
	agenda = contatos(grupos)
	enviadas = 0
	for grupo in grupos:
		contato = agenda.get(grupo["destinatario"], {})
		texto = _texto_de_abertura(config, valores, grupo, contato)
		tipo, nome = grupo["destinatario"]
		if _enviar_para(
			atividade,
			grupo,
			contato,
			texto,
			ASSUNTO[ABERTURA],
			f"atividade-abertura:{atividade}:{tipo}:{nome}",
		):
			enviadas += 1
	return enviadas


def _contagem_final(atividade: str) -> frappe._dict:
	return frappe.db.sql(
		"""
		SELECT
			COALESCE(SUM(CASE WHEN status_pagamento = %(pago)s THEN valor_final ELSE 0 END), 0) AS arrecadado,
			COALESCE(SUM(CASE WHEN status_pagamento = %(pago)s THEN 1 ELSE 0 END), 0) AS pagos,
			COALESCE(SUM(CASE WHEN status_pagamento = %(pago)s
				OR (removido = 0 AND status_pagamento IN (%(aguardando)s, %(cancelado)s)) THEN 1 ELSE 0 END), 0) AS cobrados,
			COALESCE(SUM(CASE WHEN removido = 0 AND status_pagamento = %(isento)s THEN 1 ELSE 0 END), 0) AS isentos
		FROM `tabParticipante da Atividade`
		WHERE atividade = %(atividade)s
		""",
		{
			"pago": cobranca.PAGO,
			"aguardando": cobranca.AGUARDANDO,
			"cancelado": cobranca.CANCELADO,
			"isento": cobranca.ISENTO,
			"atividade": atividade,
		},
		as_dict=True,
	)[0]


def texto_de_encerramento(atividade: str, config: dict | None = None) -> str:
	config = configuracoes() if config is None else config
	contagem = _contagem_final(atividade)
	return aplicar_modelo(
		modelo(config, ENCERRAMENTO),
		{
			**valores_da_atividade(atividade),
			"arrecadado": valor_br(contagem.arrecadado),
			"pagos": cint(contagem.pagos),
			"cobrados": cint(contagem.cobrados),
			"isentos": cint(contagem.isentos),
			"link_financeiro": get_url("/financeiro/atividades"),
		},
	)


def enviar_encerramento(atividade: str, config: dict | None = None) -> str | None:
	"""Resumo ao grupo do financeiro. Sem grupo configurado, não envia."""
	from gris.utils import whatsapp

	config = configuracoes() if config is None else config
	grupo = cstr(config.get("grupo_financeiro_whatsapp")).strip()
	if not grupo:
		return None
	return whatsapp.enviar_para_grupo(
		grupo,
		texto_de_encerramento(atividade, config),
		contexto={"assunto": ASSUNTO[ENCERRAMENTO], "destinatario_tipo": TIPO_GRUPO_FINANCEIRO},
		chave_agrupamento=f"atividade-encerramento:{atividade}",
		referencia=(cobranca.DOCTYPE, atividade),
	)


# ------------------------------------------------------------------ janela


def processar_atividade(atividade: str, agora=None) -> dict:
	"""Vira a janela pelo relógio e manda o que falta (abertura, encerramento), uma vez só.

	A linha do ``Financeiro da Atividade`` fica travada até o fim da transação: outra execução
	ao mesmo tempo espera e, ao entrar, já encontra os carimbos.
	"""
	agora = get_datetime(agora) if agora else now_datetime()
	feito = {"abertura": 0, "encerramento": False}
	fin = cobranca.financeiro(atividade, for_update=True)
	if not fin or not cint(fin.cobrar):
		return feito
	if not cint(frappe.db.get_value("Calendario", atividade, "tem_cobranca")):
		return feito
	cobranca.atualizar_pelo_relogio(atividade, agora, avisar=False)
	fin = cobranca.financeiro(atividade, for_update=True)
	config = configuracoes()

	if fin.status == cobranca.RECEBENDO and not fin.abertura_avisada_em:
		if ligada_na_atividade(fin, ABERTURA) and ligada(config, ABERTURA):
			feito["abertura"] = enviar_abertura(atividade, config)
		frappe.db.set_value(cobranca.DOCTYPE, atividade, "abertura_avisada_em", agora, update_modified=False)

	if fin.status == cobranca.ENCERRADO and not fin.encerramento_avisado_em:
		recente = fin.limite_vendas and get_datetime(fin.limite_vendas) >= agora - ENCERRAMENTO_RECENTE
		if ligada_na_atividade(fin, ENCERRAMENTO) and ligada(config, ENCERRAMENTO) and recente:
			feito["encerramento"] = bool(enviar_encerramento(atividade, config))
		frappe.db.set_value(
			cobranca.DOCTYPE, atividade, "encerramento_avisado_em", agora, update_modified=False
		)
	return feito


def atividades_a_processar(agora) -> list[str]:
	"""Quem tem passo a dar: abrir, avisar a abertura, fechar ou avisar o encerramento."""
	base = {"cobrar": 1}
	nomes = set(
		frappe.get_all(
			cobranca.DOCTYPE,
			filters={**base, "status": cobranca.AGENDADO, "inicio_pagamento": ["<=", agora]},
			pluck="name",
		)
	)
	nomes |= set(
		frappe.get_all(
			cobranca.DOCTYPE,
			filters={**base, "status": cobranca.RECEBENDO, "abertura_avisada_em": ["is", "not set"]},
			pluck="name",
		)
	)
	nomes |= set(
		frappe.get_all(
			cobranca.DOCTYPE,
			filters={**base, "status": cobranca.RECEBENDO, "limite_vendas": ["<=", agora]},
			pluck="name",
		)
	)
	nomes |= set(
		frappe.get_all(
			cobranca.DOCTYPE,
			filters={**base, "status": cobranca.ENCERRADO, "encerramento_avisado_em": ["is", "not set"]},
			pluck="name",
		)
	)
	return sorted(nomes)


def processar_janelas() -> dict:
	"""Job de hora em hora. Uma atividade que falha não impede as outras."""
	from gris.utils.job_logger import definir_resumo

	agora = now_datetime()
	resumo = {"atividades": 0, "aberturas": 0, "encerramentos": 0, "falhas": 0}
	for atividade in atividades_a_processar(agora):
		frappe.db.savepoint("janela_atividade")
		try:
			feito = processar_atividade(atividade, agora)
		except Exception:
			frappe.db.rollback(save_point="janela_atividade")
			resumo["falhas"] += 1
			frappe.log_error(
				title="Janela de pagamento da atividade não processada",
				message=f"atividade={atividade}\n{frappe.get_traceback()}",
			)
			continue
		resumo["atividades"] += 1
		resumo["aberturas"] += feito["abertura"]
		resumo["encerramentos"] += 1 if feito["encerramento"] else 0
	definir_resumo(
		f"{resumo['atividades']} atividade(s): {resumo['aberturas']} mensagem(ns) de abertura, "
		f"{resumo['encerramentos']} encerramento(s), {resumo['falhas']} falha(s)."
	)
	return resumo


def agendar_processamento(atividade: str) -> None:
	"""Depois do commit de quem abriu ou fechou a janela, manda as mensagens sem esperar o job."""
	frappe.enqueue(
		"gris.api.atividades.mensagens.processar_atividade",
		queue="short",
		atividade=atividade,
		enqueue_after_commit=True,
	)


# ------------------------------------------------------------------ inclusão e reenvio


def _janela_aberta_com_mensagens(atividade: str, tipo: str, config: dict) -> frappe._dict | None:
	"""O financeiro da atividade se as mensagens daquele tipo podem sair agora; senão None."""
	if not cint(frappe.db.get_value("Calendario", atividade, "tem_cobranca")):
		return None
	fin = cobranca.financeiro(atividade)
	if not fin or not cint(fin.cobrar) or not ligada_na_atividade(fin, tipo) or not ligada(config, tipo):
		return None
	status = cobranca.status_pelo_relogio(fin.status, fin.inicio_pagamento, fin.limite_vendas, now_datetime())
	return fin if status == cobranca.RECEBENDO else None


def avisar_inclusao(participante: str) -> str | None:
	"""Aviso a quem paga por alguém incluído à mão com o pagamento já aberto (RF-36).

	Antes de a abertura ser avisada, nada: a mensagem de abertura já vai incluir a pessoa.
	"""
	p = frappe.db.get_value(
		cobranca.PARTICIPANTE, participante, [*cobranca.CAMPOS_DO_PARTICIPANTE, "atividade"], as_dict=True
	)
	if not p or cint(p.removido) or p.status_pagamento != cobranca.AGUARDANDO:
		return None
	config = configuracoes()
	fin = _janela_aberta_com_mensagens(p.atividade, INCLUSAO, config)
	if not fin or not fin.abertura_avisada_em or cobranca.arredondar(p.valor_final) <= 0:
		return None
	destinatario = cobranca.destinatario_do_participante(p, cobranca._vinculos([p]))
	grupo = {
		"destinatario": destinatario,
		"de_menor": cobranca.eh_jovem(p),
		"jovens": [{"pessoa": p.pessoa if p.tipo_pessoa == "Associado" else None}],
	}
	contato = contatos([grupo]).get(destinatario, {})
	valores = valores_da_atividade(p.atividade)
	texto = aplicar_modelo(
		modelo(config, INCLUSAO),
		{
			**valores,
			"nome_destinatario": primeiro_nome(contato.get("nome")),
			"nome_participante": cstr(p.nome).strip(),
			"valor": valor_br(p.valor_final),
			"link": _link(*destinatario),
		},
	)
	return _enviar_para(p.atividade, grupo, contato, texto, ASSUNTO[INCLUSAO], f"atividade-inclusao:{p.name}")


def ultimo_reenvio(atividade: str, destinatario: tuple[str, str], desde) -> frappe._dict | None:
	"""Reenvio que conta para o limite (na fila ou enviado) desde ``desde``."""
	return frappe.db.get_value(
		"Log de Mensagem",
		{
			"chave_agrupamento": _chave_do_reenvio(atividade, destinatario),
			"enviada_em": [">=", desde],
			"status": ["in", ["Na fila", "Enviada"]],
		},
		["name", "enviada_em"],
		as_dict=True,
		order_by="enviada_em desc",
	)


def _chave_do_reenvio(atividade: str, destinatario: tuple[str, str]) -> str:
	return f"atividade-reenvio:{atividade}:{destinatario[0]}:{destinatario[1]}"


@frappe.whitelist(methods=["POST"])
def reenviar_link(participante: str) -> dict:
	"""Reenvia a mensagem de abertura só para quem paga por este participante (RF-48).

	Mesmo texto e mesmo link do Gris. No máximo um reenvio por destinatário a cada 12 h; a
	linha do ``Financeiro da Atividade`` fica travada para dois cliques não passarem juntos.
	"""
	p = frappe.db.get_value(cobranca.PARTICIPANTE, cstr(participante), ["name", "atividade"], as_dict=True)
	if not p:
		frappe.throw(_("Participante não encontrado."), frappe.DoesNotExistError)
	permissoes.exigir_gerir(p.atividade)
	cobranca.financeiro(p.atividade, for_update=True)
	linha = frappe.db.get_value(
		cobranca.PARTICIPANTE, p.name, [*cobranca.CAMPOS_DO_PARTICIPANTE, "atividade"], as_dict=True
	)
	if cint(linha.removido) or linha.status_pagamento != cobranca.AGUARDANDO:
		return {"ok": False, "mensagem": _("{0} não tem pagamento pendente.").format(linha.nome)}
	config = configuracoes()
	if not _janela_aberta_com_mensagens(p.atividade, ABERTURA, config):
		return {
			"ok": False,
			"mensagem": _("As mensagens estão desligadas ou o pagamento não está aberto."),
		}
	linhas = _participantes_da_atividade(p.atividade)
	vinculos = cobranca._vinculos(linhas)
	destinatario = cobranca.destinatario_do_participante(linha, vinculos)
	agora = now_datetime()
	anterior = ultimo_reenvio(p.atividade, destinatario, agora - INTERVALO_DO_REENVIO)
	if anterior:
		liberado = get_datetime(anterior.enviada_em) + INTERVALO_DO_REENVIO
		return {
			"ok": False,
			"mensagem": _("O link já foi reenviado às {0}. Dá para reenviar de novo a partir de {1}.").format(
				get_datetime(anterior.enviada_em).strftime("%H:%M"), cobranca.quando(liberado)
			),
		}
	do_destinatario = [
		x for x in linhas if cobranca.destinatario_do_participante(x, vinculos) == destinatario
	]
	grupos = mensagens_de_abertura(do_destinatario, vinculos)
	if not grupos:
		return {"ok": False, "mensagem": _("Não há pagamento pendente para reenviar.")}
	grupo = grupos[0]
	contato = contatos([grupo]).get(destinatario, {})
	texto = _texto_de_abertura(config, valores_da_atividade(p.atividade), grupo, contato)
	if not cstr(contato.get("telefone")).strip():
		_enviar_para(
			p.atividade, grupo, contato, texto, ASSUNTO_REENVIO, _chave_do_reenvio(p.atividade, destinatario)
		)
		return {
			"ok": False,
			"mensagem": _("{0} não tem telefone no cadastro. Atualize o cadastro e tente de novo.").format(
				contato.get("nome") or linha.nome
			),
		}
	if not _enviar_para(
		p.atividade, grupo, contato, texto, ASSUNTO_REENVIO, _chave_do_reenvio(p.atividade, destinatario)
	):
		return {"ok": False, "mensagem": _("O WhatsApp do Gris está desligado: a mensagem não saiu.")}
	return {
		"ok": True,
		"mensagem": _("Link reenviado para {0}.").format(primeiro_nome(contato.get("nome")) or linha.nome),
	}
