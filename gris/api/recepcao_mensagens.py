# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Mensagens WhatsApp do fluxo de integração de novos associados.

Dois tipos de disparo convivem aqui:

- **Orientado a evento** — chamado pelos controllers quando uma etapa vira: dados de registro
  preenchidos, recepção realizada e registro de associado criado. Cada um grava um carimbo
  em ``Novo Associado`` para nunca repetir.
- **Recorrente** — jobs diários que cobram o que ainda está pendente (dados de registro,
  pesquisa de novos associados, ficha médica, id@escoteiros e acolhida). A cadência de cada
  tipo vem de ``Configuracoes de Recepcao`` e o último envio fica carimbado no próprio jovem,
  de modo que uma execução perdida não atrasa nem duplica a série.

Todos os lembretes param sozinhos: ``finalizar_processo_recepcao`` apaga o ``Novo Associado``
ao encerrar a integração, e uma desistência apaga o registro pelo mesmo caminho.

Cada mensagem tem um interruptor próprio em ``Configuracoes de Recepcao`` (``msg_*``), lido
por ``_mensagem_habilitada``: desmarcar suspende só aquela mensagem, sem tocar nas demais nem
na integração de WhatsApp como um todo.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable

import frappe
from frappe.utils import add_days, cint, date_diff, get_url, getdate, today

from gris.api.recepcao import formatar_idade
from gris.api.recepcao_funil import (
	RAMO_FILHOTES,
	RAMOS,
	dias_de_acolhida_filhotes,
	dias_de_dados_filhotes,
	id_escoteiros_obrigatorio,
)
from gris.utils import genero
from gris.utils import notificacoes_usuarios as usuarios
from gris.utils.chefes import buscar_contatos_chefes_por_ramo
from gris.utils.job_logger import definir_resumo, metrica, obter_logger
from gris.utils.notificacoes import notificar
from gris.utils.whatsapp import (
	adicionar_participantes_no_grupo,
	enviar_para_grupo,
)

SETTINGS_DOCTYPE = "Configuracoes de Recepcao"
STATUS_IGNORADOS = ["Fila de espera", "Concluído"]
STATUS_AGUARDAR_DADOS = "Aguardar Dados"
ASSINATURA = "_Esta é uma mensagem automática_"
MENSAGEM_DESATIVADA = "Mensagem desativada nas configurações de recepção."

# Interruptores por mensagem em ``Configuracoes de Recepcao``. A lista existe para o patch
# que os liga em sites já criados (``gris.patches.ligar_interruptores_de_mensagens_da_recepcao``);
# cada disparo cita o seu campo diretamente, para o grep achar quem usa o quê.
CAMPOS_DE_INTERRUPTOR = (
	"msg_nova_manifestacao",
	"msg_visita_agendada",
	"msg_lembrete_visita",
	"msg_visitas_do_dia",
	"msg_recepcao_realizada",
	"msg_orientacao_pos_visita",
	"msg_lembrete_dados",
	"msg_dados_preenchidos",
	"msg_registro_criado",
	"msg_seguimento_provisorio",
	"msg_lembrete_ficha_medica",
	"msg_lembrete_id_escoteiros",
	"msg_lembrete_pesquisa",
	"msg_acolhida",
	"msg_desistencia",
)

DIAS_INICIAIS_PADRAO = (4, 6, 8)
INTERVALO_DADOS_PADRAO = 5
INTERVALO_PESQUISA_PADRAO = 3
INTERVALO_FICHA_MEDICA_PADRAO = 3
INTERVALO_ID_ESCOTEIROS_PADRAO = 5
INTERVALO_ACOLHIDA_PADRAO = 7

TUTORIAL_LOGIN = (
	"https://outline.gepim.com.br/s/f2ffe755-12d2-4b1b-85f0-c52ddc131a50/doc/"
	"acesso-ao-portal-do-responsavel-mLXmETL3X1"
)
TUTORIAL_DADOS_REGISTRO = (
	"https://outline.gepim.com.br/s/f2ffe755-12d2-4b1b-85f0-c52ddc131a50/doc/"
	"preenchimento-dos-dados-para-registro-Po5tDAZ3C7"
)
TUTORIAL_PESQUISA = (
	"https://outline.gepim.com.br/s/f2ffe755-12d2-4b1b-85f0-c52ddc131a50/doc/"
	"respondendo-pesquisa-de-novos-associados-8vH3Z5QchB"
)
TUTORIAL_FICHA_MEDICA = (
	"https://outline.gepim.com.br/s/f2ffe755-12d2-4b1b-85f0-c52ddc131a50/doc/"
	"alteracao-de-ficha-medica-oGSZcBwr2N"
)
PAXTU_BASE = "https://paxtu100.escoteiros.org.br"
PAXTU_PRIMEIRO_ACESSO = f"{PAXTU_BASE}/primeiro_acesso"
AJUDA_ID_ESCOTEIROS = "https://id.escoteiros.org.br/pages/ajuda.php"

# Landing do responsável no Gris: é de onde ele escolhe o filho e cai no formulário de
# registro, e é para onde o login já redireciona (ver ``gris.www.responsavel.registro``).
CAMINHO_GRIS_REGISTRO = "/responsavel/beneficiarios"


# ─── Contatos ─────────────────────────────────────────────────────────────────


def _extrair_primeiro_nome(nome_completo: str | None) -> str:
	nome = (nome_completo or "").strip()
	if not nome:
		return "amigo"
	return nome.split()[0]


def _buscar_contatos_responsaveis(novo_associado_names: list[str]) -> dict[str, frappe._dict]:
	"""Retorna o responsável prioritário de cada Novo Associado.

	Prioridade: guardião legal > primeiro responsável. Usa ``celular`` com fallback em
	``telefone_secundario``. Consultas agregadas para evitar N+1.
	"""
	if not novo_associado_names:
		return {}

	links = frappe.get_all(
		"Responsavel Vinculo",
		filters={"beneficiario_novo_associado": ["in", novo_associado_names]},
		fields=["beneficiario_novo_associado", "responsavel", "é_guardiao_legal", "primeiro_responsavel"],
	)

	links_por_associado: dict[str, list[frappe._dict]] = defaultdict(list)
	responsavel_names: set[str] = set()
	for link in links:
		associado_name = link.get("beneficiario_novo_associado")
		responsavel_name = link.get("responsavel")
		if not associado_name or not responsavel_name:
			continue
		links_por_associado[str(associado_name)].append(link)
		responsavel_names.add(str(responsavel_name))

	if not responsavel_names:
		return {}

	responsaveis = frappe.get_all(
		"Responsavel",
		filters={"name": ["in", list(responsavel_names)]},
		fields=["name", "nome_completo", "sexo", "celular", "telefone_secundario"],
	)
	responsavel_por_name = {str(row.get("name")): row for row in responsaveis if row.get("name")}

	contatos: dict[str, frappe._dict] = {}
	for associado_name, associado_links in links_por_associado.items():
		links_ordenados = sorted(
			associado_links,
			key=lambda lnk: (
				1 if lnk.get("é_guardiao_legal") else 0,
				1 if lnk.get("primeiro_responsavel") else 0,
			),
			reverse=True,
		)

		for link in links_ordenados:
			responsavel = responsavel_por_name.get(str(link.get("responsavel")))
			if not responsavel:
				continue

			telefone = (responsavel.get("celular") or responsavel.get("telefone_secundario") or "").strip()
			contato = frappe._dict(
				{
					"nome": (responsavel.get("nome_completo") or "").strip(),
					"sexo": (responsavel.get("sexo") or "").strip(),
					"telefone": telefone,
					"responsavel": str(responsavel.get("name")),
				}
			)

			# Prefere o primeiro responsável com telefone; senão mantém o de maior prioridade.
			if telefone or associado_name not in contatos:
				contatos[associado_name] = contato
			if telefone:
				break

	return contatos


def _buscar_contato_do_recepcionista(user_id: str | None) -> frappe._dict | None:
	"""Nome, sexo e telefone do usuário que acompanha a recepção do jovem.

	``Novo Associado.responsavel_recepcao`` é um Link para ``User``: o telefone sai de
	``User.mobile_no``, com fallback no ``Associado`` casado pelo ``id@escoteiros`` — mesma
	resolução usada em ``gris.utils.gestores``.

	O sexo vem sempre do ``Associado``: ``User.gender`` não é preenchido neste site, e é o
	sexo que decide entre "avisar a Ana" e "avisar ao João".
	"""
	if not user_id:
		return None

	user = frappe.db.get_value("User", user_id, ["name", "full_name", "mobile_no"], as_dict=True)
	if not user:
		return None

	associado = (
		frappe.db.get_value("Associado", {"id_escoteiros": user.name}, ["sexo", "telefone"], as_dict=True)
		or {}
	)

	telefone = (user.get("mobile_no") or "").strip() or (associado.get("telefone") or "").strip()
	nome = (user.get("full_name") or "").strip()
	if not nome and not telefone:
		return None

	return frappe._dict({"nome": nome, "sexo": (associado.get("sexo") or "").strip(), "telefone": telefone})


def _buscar_responsavel_administrativo() -> frappe._dict | None:
	"""Associado configurado como responsável administrativo em Configurações de Recepção.

	É quem sabe responder sobre número de registro — a dúvida que o responsável tem quando
	recebe um pedido de ficha médica ou de id@escoteiros e não faz ideia de qual registro usar.
	"""
	associado_name = frappe.db.get_single_value(SETTINGS_DOCTYPE, "responsavel_administrativo")
	if not associado_name:
		return None

	return frappe.db.get_value(
		"Associado",
		associado_name,
		["name", "nome_completo", "sexo", "telefone"],
		as_dict=True,
	)


# ─── Configuração ─────────────────────────────────────────────────────────────


def _grupo(fieldname: str) -> str:
	return (frappe.db.get_single_value(SETTINGS_DOCTYPE, fieldname) or "").strip()


def _valor_bruto_do_single(fieldname: str):
	"""Valor cru do campo em ``tabSingles`` — ``None`` quando a linha ainda não existe.

	``frappe.db.get_single_value`` converte pelo fieldtype, e num Check isso transforma
	"linha inexistente" em ``0``, indistinguível de um Check desmarcado de propósito. A linha
	só nasce quando alguém salva o Single, então pela via convertida um deploy silenciaria
	todas as mensagens até alguém abrir a tela de configurações. Lendo cru, ausência continua
	sendo ausência.
	"""
	# ``order_by=None`` é obrigatório: ``tabSingles`` não tem coluna ``modified``, que é a
	# ordenação padrão do ``get_value``.
	return frappe.db.get_value(
		"Singles",
		{"doctype": SETTINGS_DOCTYPE, "field": fieldname},
		"value",
		order_by=None,
	)


def _mensagem_habilitada(fieldname: str) -> bool:
	"""Interruptor da mensagem em Configurações de Recepção; ausente conta como ligado."""
	valor = _valor_bruto_do_single(fieldname)
	return True if valor is None else bool(cint(valor))


# Rótulos do campo ``destinatario_tipo`` do ``Log de Mensagem``.
DESTINATARIO_RESPONSAVEL = "Responsável"
DESTINATARIO_CHEFES = "Grupo de chefes de seção"
DESTINATARIO_RECEPCAO = "Grupo da recepção"
DESTINATARIO_RECADOS = "Grupo de recados gerais"


def _contexto_de_log(
	*,
	assunto: str,
	tipo: str,
	novo_associado: str | None = None,
	nome: str | None = None,
) -> dict:
	"""O que o transporte não sabe e a ficha de registro mostra.

	``novo_associado`` é o que amarra a mensagem ao jovem: sem ele a linha do log existe, mas
	não aparece na ficha de ninguém — é o caso dos resumos que falam de vários jovens.
	"""
	return {
		"assunto": assunto,
		"destinatario_tipo": tipo,
		"novo_associado": novo_associado,
		"destinatario_nome": nome,
	}


def _filtro_registro_ja_comunicado() -> dict:
	"""Filtro que segura as cobranças até o responsável ter recebido o número de registro.

	Cobrar a ficha médica ou o id@escoteiros de quem ainda não sabe o número manda a família
	para um Paxtu em que ela não consegue entrar. O carimbo de ``notificar_registro_criado``
	é a prova de que o número já foi entregue.

	Com a mensagem do registro desligada nas configurações o carimbo nunca é gravado: aí a
	recepção avisa por fora e travar as cobranças para sempre seria pior do que soltá-las.
	"""
	if not _mensagem_habilitada("msg_registro_criado"):
		return {}

	return {"data_mensagem_registro_criado": ["is", "set"]}


def _intervalo(fieldname: str, padrao: int) -> int:
	"""Intervalo configurado em dias; cai no padrão quando ausente ou não positivo."""
	try:
		dias = int(frappe.db.get_single_value(SETTINGS_DOCTYPE, fieldname))
	except (TypeError, ValueError):
		return padrao
	return dias if dias > 0 else padrao


def _dias_iniciais_lembrete_dados() -> tuple[int, ...]:
	"""Lê a lista "4,6,8" das configurações, ignorando entradas inválidas."""
	bruto = frappe.db.get_single_value(SETTINGS_DOCTYPE, "lembrete_dados_dias_iniciais")
	dias: list[int] = []
	for parte in str(bruto or "").split(","):
		parte = parte.strip()
		if not parte:
			continue
		try:
			valor = int(parte)
		except ValueError:
			continue
		if valor > 0:
			dias.append(valor)

	return tuple(sorted(set(dias))) if dias else DIAS_INICIAIS_PADRAO


def _degraus_do_lembrete_de_dados(dias_decorridos: int, ramo: str | None = None) -> list[int]:
	"""Dias de envio já vencidos: os iniciais e, depois deles, um a cada N dias.

	Nos Filhotes os dados têm prazo próprio (``dias_de_dados_filhotes``, padrão 30): ele toma
	o lugar dos dias iniciais, então o primeiro lembrete só sai quando o prazo vence e os
	seguintes mantêm o intervalo configurado.
	"""
	if dias_decorridos < 0:
		return []

	iniciais = (dias_de_dados_filhotes(),) if ramo == RAMO_FILHOTES else _dias_iniciais_lembrete_dados()
	intervalo = _intervalo("lembrete_dados_intervalo_dias", INTERVALO_DADOS_PADRAO)

	degraus = [dia for dia in iniciais if dia <= dias_decorridos]
	proximo = iniciais[-1] + intervalo
	while proximo <= dias_decorridos:
		degraus.append(proximo)
		proximo += intervalo

	return degraus


def _passou_o_intervalo(ultimo_envio, hoje, intervalo: int) -> bool:
	"""True no primeiro envio ou quando já se passaram ``intervalo`` dias desde o último."""
	if not ultimo_envio:
		return True
	return date_diff(hoje, getdate(ultimo_envio)) >= intervalo


def _carimbar(novo_associado_name: str, fieldname: str, valor) -> None:
	frappe.db.set_value("Novo Associado", novo_associado_name, fieldname, valor, update_modified=False)


# ─── Montagem das mensagens ───────────────────────────────────────────────────


def _mencao(telefone: str | None) -> str:
	"""Trecho ``@<dígitos>`` que o WhatsApp transforma em menção."""
	digitos = "".join(ch for ch in str(telefone or "") if ch.isdigit())
	if not digitos:
		return ""
	if not digitos.startswith("55"):
		digitos = f"55{digitos}"
	return f"@{digitos}"


def _filiacao(sexo: str | None) -> str:
	return genero.flexionar(sexo, "filha de", "filho de", "filho(a) de")


def _ficha_do_jovem(jovem: frappe._dict, contato: frappe._dict | None) -> str:
	"""Bloco de dados repetido nas mensagens dirigidas aos chefes de seção."""
	idade = formatar_idade(jovem.get("data_de_nascimento")) or "não informada"
	nome_responsavel = (contato or {}).get("nome") or "não cadastrado"
	telefone_responsavel = (contato or {}).get("telefone") or "não cadastrado"
	# Sem responsável vinculado não há pessoa com quem concordar: a forma dupla só faz
	# sentido quando existe alguém e o sexo é que está faltando.
	de_responsavel = genero.de(contato.get("sexo")) if contato else "do"

	return (
		f"*Jovem*: {jovem.get('nome_completo') or jovem.get('name')}\n"
		f"*Idade*: {idade}\n"
		f"*Ramo*: {jovem.get('ramo') or 'não definido'}\n"
		f"*Responsável*: {nome_responsavel}\n"
		f"*Telefone {de_responsavel} responsável*: {telefone_responsavel}"
	)


def _paragrafo_duvidas_administrativo() -> str:
	"""Convite a falar com o administrativo sobre registro; vazio quando não há quem contatar.

	Serve o aviso de registro criado, que entrega o número e precisa dizer a quem recorrer
	quando ele não bate ou não é entendido. As cobranças recorrentes usam o parágrafo
	combinado de ``_paragrafo_administrativo_das_cobrancas``, que já cobre esta dúvida.

	Sem responsável administrativo configurado, ou sem telefone dele, o parágrafo some em vez
	de mandar a família procurar alguém inexistente.
	"""
	administrativo = _buscar_responsavel_administrativo()
	if not administrativo:
		return ""

	nome = (administrativo.get("nome_completo") or "").strip()
	telefone = (administrativo.get("telefone") or "").strip()
	if not nome or not telefone:
		return ""

	para_administrativo = genero.para(administrativo.get("sexo"))
	return (
		f"Ficou em dúvida sobre o número de registro? Fale {para_administrativo} {nome}, "
		f"do administrativo, pelo telefone {telefone}."
	)


def _bloco_duvidas_administrativo() -> str:
	"""``_paragrafo_duvidas_administrativo`` já com a quebra de linha para entrar no corpo."""
	paragrafo = _paragrafo_duvidas_administrativo()
	return f"{paragrafo}\n\n" if paragrafo else ""


def _paragrafo_administrativo_das_cobrancas() -> str:
	"""Fecha as cobranças recorrentes: saída para quem já fez, e a quem perguntar.

	As cobranças de ficha médica e id@escoteiros só param quando alguém marca a etapa no
	Gris, então a família que já fez a sua parte precisa saber para quem avisar. E as duas
	dependem do número de registro, que o responsável frequentemente não sabe qual é.

	As duas coisas levam à mesma pessoa, então viram um parágrafo só: citar nome e telefone
	do administrativo duas vezes seguidas soava repetitivo na mensagem real.

	Diferente de ``_paragrafo_duvidas_administrativo``, nunca volta vazio — o pedido de
	desconsiderar vale mesmo sem responsável administrativo cadastrado.
	"""
	desconsidere = "Se você já fez esta ação, por favor desconsidere esta mensagem."

	administrativo = _buscar_responsavel_administrativo()
	nome = ((administrativo or {}).get("nome_completo") or "").strip()
	telefone = ((administrativo or {}).get("telefone") or "").strip()
	if not nome or not telefone:
		return f"{desconsidere} Neste caso, avise o responsável pelo administrativo do grupo."

	para_administrativo = genero.para(administrativo.get("sexo"))
	return (
		f"{desconsidere} Para avisar que já fez, ou tirar dúvida sobre o número de registro, "
		f"fale {para_administrativo} {nome}, do administrativo, pelo telefone {telefone}."
	)


def _montar_dados_preenchidos(nome_jovem: str, nome_responsavel: str, sexo_jovem: str | None) -> str:
	novo_associado = genero.flexionar(
		sexo_jovem, "da nova associada", "do novo associado", "do(a) novo(a) associado(a)"
	)
	return (
		"@todos\n\n"
		"📋 Dados de registro preenchidos!\n\n"
		f"*Jovem*: {nome_jovem}\n"
		f"*Responsável*: {nome_responsavel}\n\n"
		f"Já é possível criar o registro {novo_associado} no PAXTU.\n\n"
		f"Acompanhe na Visão Geral: {get_url('/recepcao/visao_geral')}\n\n"
		f"{ASSINATURA}"
	)


def _montar_visitas_do_dia(data_visita, visitas_por_ramo: dict[str, list[str]]) -> str:
	linhas = [f"*Visitas do dia {getdate(data_visita).strftime('%d/%m/%Y')}*"]

	for ramo in RAMOS:
		linhas.append("")
		linhas.append(f"_Ramo {ramo}_")
		itens = visitas_por_ramo.get(ramo) or []
		if itens:
			linhas.extend(f"- {item}" for item in itens)
		else:
			linhas.append("- Nenhuma visita")

	linhas.append("")
	linhas.append(ASSINATURA)
	return "\n".join(linhas)


def _montar_lembrete_dados(
	*,
	primeiro_nome_responsavel: str,
	primeiro_nome_jovem: str,
	sexo_jovem: str | None,
	recepcionista: frappe._dict | None,
) -> str:
	# Cada parágrafo é nomeado antes de entrar na lista: strings concatenadas implicitamente
	# dentro de um literal de lista escondem uma vírgula esquecida (semgrep string-concat-in-list).
	abertura = f"Olá, {primeiro_nome_responsavel}!\n"
	cobranca = (
		f"Vi que ainda não preencheu os dados para fazer o registro "
		f"{genero.de(sexo_jovem)} {primeiro_nome_jovem}. "
		"Esta etapa é essencial para seguirmos com a integração!"
	)
	link_gris = (
		f"Os dados devem ser preenchidos no Gris, o link é este aqui:\n{get_url(CAMINHO_GRIS_REGISTRO)}\n"
	)
	chamada_tutoriais = "Se estiver com dificuldades, aqui estão alguns tutoriais que podem ajudar:\n"
	tutorial_login = f"*Como fazer login no Gris*\n{TUTORIAL_LOGIN}\n"
	tutorial_dados = f"*Como preencher os dados para registro*\n{TUTORIAL_DADOS_REGISTRO}\n"

	partes = [abertura, cobranca, link_gris, chamada_tutoriais, tutorial_login, tutorial_dados]

	if recepcionista and recepcionista.get("nome"):
		para_recepcionista = genero.para(recepcionista.get("sexo"))
		contato = f"{para_recepcionista} {recepcionista.get('nome')}, que está acompanhando sua recepção!"
		if recepcionista.get("telefone"):
			contato += f" O telefone é: {recepcionista.get('telefone')}"
		partes.append(
			f"Se ainda tiver dificuldades ou se mudaram de ideia e não forem continuar, só avisar {contato}\n"
		)

	partes.append("Grande abraço!\n")
	partes.append(ASSINATURA)
	return "\n".join(partes)


def _montar_orientacao_pos_visita(
	*,
	primeiro_nome_responsavel: str,
	primeiro_nome_jovem: str,
	sexo_jovem: str | None,
	recepcionista: frappe._dict | None,
) -> str:
	"""Orientação enviada à família logo depois da visita ao grupo.

	Mesma informação do lembrete de dados, em tom de próximo passo: a família acabou de sair
	daqui e ainda não deve nada. A cobrança propriamente dita continua com
	``enviar_lembretes_dados_registro``, que só começa no quarto dia.
	"""
	# Cada parágrafo é nomeado antes de entrar na lista: strings concatenadas implicitamente
	# dentro de um literal de lista escondem uma vírgula esquecida (semgrep string-concat-in-list).
	abertura = f"Olá, {primeiro_nome_responsavel}!\n"
	agradecimento = "Foi muito bom receber vocês no Grupo Escoteiro hoje! 🙂\n"
	proximo_passo = (
		f"O próximo passo é preencher os dados {genero.de(sexo_jovem)} {primeiro_nome_jovem} "
		f"para que possamos fazer o registro {genero.dele(sexo_jovem)}. "
		"É essa etapa que nos permite seguir com a integração!\n"
	)
	link_gris = f"Os dados são preenchidos no Gris, o link é este aqui:\n{get_url(CAMINHO_GRIS_REGISTRO)}\n"
	chamada_tutoriais = "Para te ajudar, aqui estão dois tutoriais:\n"
	tutorial_login = f"*Como fazer login no Gris*\n{TUTORIAL_LOGIN}\n"
	tutorial_dados = f"*Como preencher os dados para registro*\n{TUTORIAL_DADOS_REGISTRO}\n"

	partes = [
		abertura,
		agradecimento,
		proximo_passo,
		link_gris,
		chamada_tutoriais,
		tutorial_login,
		tutorial_dados,
	]

	if recepcionista and recepcionista.get("nome"):
		contato = f"com {genero.artigo(recepcionista.get('sexo'))} {recepcionista.get('nome')}"
		frase = f"Qualquer dúvida, é só falar {contato}, que está acompanhando sua recepção!"
		if recepcionista.get("telefone"):
			frase += f" O telefone é: {recepcionista.get('telefone')}"
		partes.append(f"{frase}\n")

	partes.append("Grande abraço!\n")
	partes.append(ASSINATURA)
	return "\n".join(partes)


def _montar_recepcao_realizada(
	*,
	primeiro_nome_jovem: str,
	sexo_jovem: str | None,
	mencao: str,
	ficha: str,
) -> str:
	chamada = f"{mencao} não" if mencao else "Chefe de seção, não"
	return (
		"Olá!\n\n"
		f"Passando para informar que {genero.artigo(sexo_jovem)} {primeiro_nome_jovem} "
		"fez a visita hoje!\n"
		f"{chamada} esqueça de incluir seus responsáveis no grupo de recados gerais e no grupo "
		"de responsáveis da seção. Aqui estão os dados:\n\n"
		f"{ficha}\n\n"
		f"{ASSINATURA}"
	)


def _montar_registro_criado(
	*,
	primeiro_nome_responsavel: str,
	primeiro_nome_jovem: str,
	sexo_jovem: str | None,
	sexo_responsavel: str | None,
	tipo_registro: str,
	numero_registro: str,
) -> str:
	tipo = "definitivo" if (tipo_registro or "").strip() == "Definitivo" else "provisório"
	de_jovem = genero.de(sexo_jovem)
	# "a jovem pela qual você é responsável" concorda com o jovem, não com quem lê.
	por_jovem = genero.por(sexo_jovem)
	de_responsavel = genero.de(sexo_responsavel)

	# Sem administrativo configurado a mensagem não pode ficar sem saída: o texto antigo
	# (escotista da seção / diretoria) continua valendo como alternativa.
	saida_para_duvidas = _bloco_duvidas_administrativo() or (
		"Outra opção é perguntar para algum escotista da seção ou para a diretoria qual é o seu registro!\n\n"
	)

	return (
		f"Olá, {primeiro_nome_responsavel}!\n\n"
		f"Venho trazer ótimas notícias, o registro {tipo} de {primeiro_nome_jovem} já foi criado!\n\n"
		"O número de registro é:\n"
		f"{numero_registro}\n\n"
		f"O próximo passo é fazer o primeiro acesso {de_jovem} jovem no Paxtu, que é o sistema "
		f"oficial dos Escoteiros do Brasil, através do link {PAXTU_PRIMEIRO_ACESSO}. Ao acessar, "
		f"informe o número do registro acima e o CPF {de_jovem} jovem. Depois desse primeiro "
		f"acesso, o Paxtu fica em {PAXTU_BASE}.\n\n"
		"Você também deve fazer o seu primeiro acesso como responsável no Paxtu! O link é o mesmo "
		f"({PAXTU_PRIMEIRO_ACESSO}), mas o registro é diferente, é o seu registro como responsável. "
		f"Para saber qual é este registro, entre com o acesso do Paxtu 100 {de_jovem} jovem "
		f"{por_jovem} qual você é responsável, navegue até a aba de responsáveis e lá você vai "
		f"encontrar o número de registro {de_responsavel} responsável.\n\n"
		f"{saida_para_duvidas}"
		f"{ASSINATURA}"
	)


def _montar_lembrete_pesquisa(primeiro_nome_responsavel: str) -> str:
	return (
		f"Olá, {primeiro_nome_responsavel}!\n\n"
		"Estamos sempre tentando melhorar, e por isso gostaríamos da sua opinião! Dentro do Gris, "
		"aquele sistema onde você preencheu os dados para registro, temos uma pesquisa de novos "
		"associados. Poderia responder, por favor? É super rapidinho e nos ajuda muito a melhorar "
		"constantemente!\n\n"
		"Para te ajudar, aqui está um tutorial de como responder a pesquisa, caso precise:\n"
		f"{TUTORIAL_PESQUISA}\n\n"
		"Grande abraço!\n"
		f"{ASSINATURA}"
	)


def _montar_lembrete_ficha_medica(
	*, primeiro_nome_responsavel: str, primeiro_nome_jovem: str, sexo_jovem: str | None
) -> str:
	return (
		f"Olá, {primeiro_nome_responsavel}!\n\n"
		f"Agora que o registro {genero.de(sexo_jovem)} {primeiro_nome_jovem} já foi processado, "
		f"precisamos preencher os dados da ficha médica {genero.dele(sexo_jovem)}! Estes dados são "
		"essenciais para zelarmos pela segurança dos jovens. O preenchimento é pelo Paxtu, o link "
		f"é este aqui:\n{PAXTU_BASE}\n\n"
		"Para te ajudar, aqui está um tutorial de como fazer isso:\n"
		f"{TUTORIAL_FICHA_MEDICA}\n\n"
		f"{_paragrafo_administrativo_das_cobrancas()}\n\n"
		"Grande abraço!\n"
		f"{ASSINATURA}"
	)


def _montar_lembrete_id_escoteiros(primeiro_nome_responsavel: str) -> str:
	return (
		f"Olá, {primeiro_nome_responsavel}!\n\n"
		"Todos os associados dos Escoteiros do Brasil têm direito a um e-mail institucional, e ele é "
		"super importante! Para criar, acesse o site id.escoteiros.org.br.\n"
		"Para te ajudar, aqui está um passo a passo de como fazer a criação:\n"
		f"{AJUDA_ID_ESCOTEIROS}\n\n"
		f"{_paragrafo_administrativo_das_cobrancas()}\n\n"
		"Grande abraço!\n"
		f"{ASSINATURA}"
	)


def _montar_acolhida(
	*,
	primeiro_nome_jovem: str,
	sexo_jovem: str | None,
	ficha: str,
	mencao: str,
	repeticao: bool = False,
) -> str:
	"""Aviso de acolhida ao grupo de chefes, em duas versões.

	O primeiro envio anuncia que a hora chegou. A partir da segunda passada o registro
	definitivo já saiu faz tempo e o anúncio não cabe mais: o texto passa a dizer que a etapa
	continua pendente e pede que ela seja marcada no Gris quando já tiver acontecido — sem
	isso a série se repete indefinidamente para uma acolhida que já foi feita.
	"""
	cabecalho = f"{mencao}\n\n" if mencao else ""
	de_jovem = genero.de(sexo_jovem)

	if repeticao:
		situacao = (
			f"A acolhida {de_jovem} jovem {primeiro_nome_jovem} ainda não foi realizada.\n"
			"O registro definitivo já está efetivado, então é hora de combinar a acolhida e a "
			"entrega do lenço!\n\n"
			"Se a acolhida já aconteceu, por favor marque a etapa como concluída no Gris."
		)
	else:
		situacao = (
			f"O registro definitivo {de_jovem} jovem {primeiro_nome_jovem} foi efetivado!\n"
			"Isso significa que chegou a hora de fazer sua acolhida e entrega do lenço."
		)

	return f"Olá!\n\n{cabecalho}{situacao}\n\nAqui estão os dados {de_jovem} jovem:\n{ficha}\n\n{ASSINATURA}"


def _montar_desistencia(*, nome_completo: str, sexo: str | None, mencao: str) -> str:
	"""Aviso ao grupo de chefes de que alguém não segue no grupo.

	Vale tanto para o jovem que desiste no funil quanto para o beneficiário afastado: para
	o chefe de seção é a mesma notícia, e é a única forma de ele saber sem esperar a ausência
	aparecer na reunião.
	"""
	cabecalho = f"{mencao}\n\n" if mencao else ""
	desligado = genero.flexionar(sexo, "desligada", "desligado", "desligado(a)")
	return (
		"Olá!\n\n"
		f"{cabecalho}"
		f"Passando para informar que {nome_completo} não continuará as atividades e será "
		f"{desligado} da UEL.\n\n"
		f"{ASSINATURA}"
	)


# ─── Disparos orientados a evento ─────────────────────────────────────────────


def _logger_de_evento():
	return frappe.logger("recepcao_mensagens", allow_site=True)


def notificar_dados_preenchidos_no_grupo_recepcao(novo_associado_name: str) -> None:
	"""Avisa o grupo da recepção, com menção geral, que os dados de registro chegaram.

	Chamado ao final de ``gris.www.responsavel.registro.update_novo_associado``.
	Falha silenciosa com log: o cadastro do responsável não pode cair por causa do aviso.
	"""
	logger = _logger_de_evento()

	if not _mensagem_habilitada("msg_dados_preenchidos"):
		return

	grupo_jid = _grupo("grupo_recepcao_whatsapp")
	if not grupo_jid:
		logger.warning(
			"Aviso de dados preenchidos não enviado: grupo de recepção não configurado "
			f"({novo_associado_name})."
		)
		return

	try:
		jovem = (
			frappe.db.get_value(
				"Novo Associado", novo_associado_name, ["nome_completo", "sexo"], as_dict=True
			)
			or {}
		)
		contato = _buscar_contatos_responsaveis([novo_associado_name]).get(novo_associado_name)
		mensagem = _montar_dados_preenchidos(
			nome_jovem=jovem.get("nome_completo") or novo_associado_name,
			nome_responsavel=(contato or {}).get("nome") or "não cadastrado",
			sexo_jovem=jovem.get("sexo"),
		)
		enviar_para_grupo(
			grupo_jid,
			mensagem,
			mencionar_todos=True,
			contexto=_contexto_de_log(
				assunto="Dados de registro preenchidos",
				tipo=DESTINATARIO_RECEPCAO,
				novo_associado=novo_associado_name,
			),
		)
	except Exception:
		frappe.log_error(
			frappe.get_traceback(),
			f"Aviso de dados preenchidos (grupo recepção): {novo_associado_name}",
		)


def notificar_recepcao_realizada(novo_associado_name: str) -> None:
	"""Avisa o grupo de chefes que a visita aconteceu e inclui o responsável no grupo geral.

	Disparado na virada de ``primeira_visita_realizada`` para 1. O chefe do ramo do jovem é
	mencionado quando existe cadastro com telefone; sem chefe, a mensagem vai mesmo assim.
	"""
	logger = _logger_de_evento()

	jovem = frappe.db.get_value(
		"Novo Associado",
		novo_associado_name,
		[
			"name",
			"nome_completo",
			"sexo",
			"data_de_nascimento",
			"ramo",
			"data_mensagem_visita_realizada",
		],
		as_dict=True,
	)
	if not jovem or jovem.get("data_mensagem_visita_realizada"):
		return

	contato = _buscar_contatos_responsaveis([novo_associado_name]).get(novo_associado_name)

	# A inclusão no grupo de recados gerais fica fora do interruptor: desligar o aviso aos
	# chefes não deve desligar a entrada do responsável no grupo, que é outra coisa.
	if _mensagem_habilitada("msg_recepcao_realizada"):
		_avisar_chefes_da_recepcao(novo_associado_name, jovem, contato, logger)

	_incluir_responsavel_no_grupo_geral(novo_associado_name, contato)


def _avisar_chefes_da_recepcao(
	novo_associado_name: str,
	jovem: frappe._dict,
	contato: frappe._dict | None,
	logger,
) -> None:
	grupo_jid = _grupo("grupo_chefes_secao_whatsapp")
	if not grupo_jid:
		logger.warning(
			"Aviso de recepção realizada não enviado: grupo de chefes de seção não configurado "
			f"({novo_associado_name})."
		)
		return

	try:
		chefes = buscar_contatos_chefes_por_ramo([jovem.get("ramo")]) if jovem.get("ramo") else {}
		telefones_chefes = [
			chefe.get("telefone") for chefe in chefes.get(jovem.get("ramo"), []) if chefe.get("telefone")
		]
		mencoes = " ".join(_mencao(telefone) for telefone in telefones_chefes).strip()

		enviar_para_grupo(
			grupo_jid,
			_montar_recepcao_realizada(
				primeiro_nome_jovem=_extrair_primeiro_nome(jovem.get("nome_completo")),
				sexo_jovem=jovem.get("sexo"),
				mencao=mencoes,
				ficha=_ficha_do_jovem(jovem, contato),
			),
			mencionar=telefones_chefes or None,
			contexto=_contexto_de_log(
				assunto="Recepção realizada",
				tipo=DESTINATARIO_CHEFES,
				novo_associado=novo_associado_name,
			),
		)
		_carimbar(novo_associado_name, "data_mensagem_visita_realizada", getdate(today()))
	except Exception:
		frappe.log_error(
			frappe.get_traceback(),
			f"Aviso de recepção realizada (grupo chefes): {novo_associado_name}",
		)


def avisar_responsavel(
	contato: dict,
	novo_associado: str,
	tipo: str,
	*,
	titulo: str,
	resumo: str,
	mensagem: str,
	contexto: dict,
	link: str | None = None,
	rotulo_acao: str | None = None,
) -> None:
	"""Mensagem pessoal ao responsável do jovem do funil, pela central de notificações.

	A notificação é do ``Novo Associado``: sai com ele do funil (``on_trash``), como o Log.
	"""
	telefone = contato.get("telefone")
	usuario = usuarios.usuario_do_responsavel(contato.get("responsavel")) or usuarios.usuario_por_telefone(
		telefone
	)
	notificar(
		usuario,
		tipo,
		titulo=titulo,
		resumo=resumo,
		link=link,
		rotulo_acao=rotulo_acao,
		referencia=("Novo Associado", novo_associado),
		whatsapp={"numero": telefone, "mensagem": mensagem, "contexto": contexto},
	)


def notificar_orientacao_pos_visita(novo_associado_name: str) -> None:
	"""Orienta o responsável, logo após a visita, sobre o preenchimento dos dados.

	Disparado no mesmo evento do aviso aos chefes, mas com carimbo próprio: os dois têm
	interruptores independentes e um pode estar ligado sem o outro.
	"""
	logger = _logger_de_evento()

	if not _mensagem_habilitada("msg_orientacao_pos_visita"):
		return

	jovem = frappe.db.get_value(
		"Novo Associado",
		novo_associado_name,
		["name", "nome_completo", "sexo", "responsavel_recepcao", "data_mensagem_orientacao_visita"],
		as_dict=True,
	)
	if not jovem or jovem.get("data_mensagem_orientacao_visita"):
		return

	contato = _buscar_contatos_responsaveis([novo_associado_name]).get(novo_associado_name)
	telefone = (contato or {}).get("telefone")
	if not telefone:
		logger.warning(f"Orientação pós-visita não enviada: nenhum telefone para {novo_associado_name}.")
		return

	try:
		avisar_responsavel(
			contato,
			novo_associado_name,
			"recepcao.orientacao_pos_visita",
			titulo="Próximos passos depois da visita",
			resumo=(
				f"Veja como preencher os dados de {_extrair_primeiro_nome(jovem.get('nome_completo'))} "
				"para o registro."
			),
			mensagem=_montar_orientacao_pos_visita(
				primeiro_nome_responsavel=_extrair_primeiro_nome(contato.get("nome")),
				primeiro_nome_jovem=_extrair_primeiro_nome(jovem.get("nome_completo")),
				sexo_jovem=jovem.get("sexo"),
				recepcionista=_buscar_contato_do_recepcionista(jovem.get("responsavel_recepcao")),
			),
			contexto=_contexto_de_log(
				assunto="Orientação após a visita",
				tipo=DESTINATARIO_RESPONSAVEL,
				novo_associado=novo_associado_name,
				nome=contato.get("nome"),
			),
		)
		_carimbar(novo_associado_name, "data_mensagem_orientacao_visita", getdate(today()))
	except Exception:
		frappe.log_error(
			frappe.get_traceback(),
			f"Orientação pós-visita: {novo_associado_name}",
		)


def notificar_desistencia(nome_completo: str, sexo: str | None = None, ramo: str | None = None) -> None:
	"""Avisa o grupo de chefes que alguém não segue no grupo.

	Recebe os dados soltos, e não um docname, de propósito: nos dois caminhos que chamam
	(desistência no funil e afastamento de beneficiário) o registro é apagado ou anonimizado
	logo em seguida, e reler pelo nome traria "ANONIMIZADO" no lugar da pessoa.
	"""
	logger = _logger_de_evento()

	if not _mensagem_habilitada("msg_desistencia"):
		return

	nome = (nome_completo or "").strip()
	if not nome:
		return

	grupo_jid = _grupo("grupo_chefes_secao_whatsapp")
	if not grupo_jid:
		logger.warning(f"Aviso de desistência não enviado: grupo de chefes não configurado ({nome}).")
		return

	try:
		chefes = buscar_contatos_chefes_por_ramo([ramo]) if ramo else {}
		telefones_chefes = [chefe.get("telefone") for chefe in chefes.get(ramo, []) if chefe.get("telefone")]
		mencoes = " ".join(_mencao(telefone) for telefone in telefones_chefes).strip()

		enviar_para_grupo(
			grupo_jid,
			_montar_desistencia(nome_completo=nome, sexo=sexo, mencao=mencoes),
			mencionar=telefones_chefes or None,
			# Sem ``novo_associado``: o registro do funil é apagado logo depois do aviso,
			# e um Link para documento inexistente quebraria a leitura da ficha.
			contexto=_contexto_de_log(assunto="Desistência", tipo=DESTINATARIO_CHEFES),
		)
	except Exception:
		frappe.log_error(frappe.get_traceback(), f"Aviso de desistência (grupo chefes): {nome}")


def _incluir_responsavel_no_grupo_geral(novo_associado_name: str, contato: frappe._dict | None) -> None:
	"""Adiciona o responsável ao grupo de recados gerais, se o grupo estiver configurado.

	A adição pode ser recusada pela privacidade de quem seria adicionado — nesse caso o
	chefe de seção ainda tem o pedido manual na mensagem anterior.
	"""
	grupo_geral = _grupo("grupo_recados_gerais_whatsapp")
	telefone = (contato or {}).get("telefone")
	if not grupo_geral or not telefone:
		return

	try:
		adicionar_participantes_no_grupo(grupo_geral, [telefone])
	except Exception:
		frappe.log_error(
			frappe.get_traceback(),
			f"Inclusão no grupo de recados gerais: {novo_associado_name}",
		)


def notificar_registro_criado(associado_name: str) -> None:
	"""Avisa o responsável que o registro do jovem saiu, com o número para o Paxtu.

	Chamado pelo controller de ``Associado`` e pela virada de ``numero_de_registro`` no funil
	(ver ``on_novo_associado_atualizado``). ``Associado`` e ``Novo Associado`` compartilham o
	nome (md5 do CPF), então ``associado_name`` também identifica o jovem no funil.

	É esta mensagem que destrava as cobranças de ficha médica e id@escoteiros — ver
	``_filtro_registro_ja_comunicado``.
	"""
	logger = _logger_de_evento()

	if not _mensagem_habilitada("msg_registro_criado"):
		return

	jovem = frappe.db.get_value(
		"Novo Associado",
		associado_name,
		[
			"name",
			"nome_completo",
			"sexo",
			"numero_de_registro",
			"tipo_de_registro",
			"data_mensagem_registro_criado",
		],
		as_dict=True,
	)
	if not jovem or jovem.get("data_mensagem_registro_criado"):
		return

	# O número chega por dois caminhos: o cadastro do ``Associado`` e o campo do próprio
	# funil, que a recepção preenche no diálogo de números de registro. O do ``Associado``
	# tem precedência por ser o registro oficial; o do funil é o que faz a mensagem sair
	# assim que a recepção informa o número, sem esperar o ``Associado`` existir no Gris.
	associado = frappe.db.get_value("Associado", associado_name, ["registro", "tipo_registro"], as_dict=True)
	numero_registro = ((associado or {}).get("registro") or jovem.get("numero_de_registro") or "").strip()
	if not numero_registro:
		return

	tipo_registro = (associado or {}).get("tipo_registro") or jovem.get("tipo_de_registro") or ""

	contato = _buscar_contatos_responsaveis([associado_name]).get(associado_name)
	telefone = (contato or {}).get("telefone")
	if not telefone:
		logger.warning(f"Aviso de registro criado não enviado: nenhum telefone para {associado_name}.")
		return

	try:
		avisar_responsavel(
			contato,
			associado_name,
			"recepcao.registro_criado",
			titulo="Registro escoteiro criado",
			resumo=(
				f"O registro de {_extrair_primeiro_nome(jovem.get('nome_completo'))} foi criado. "
				"Veja os próximos passos na mensagem."
			),
			mensagem=_montar_registro_criado(
				primeiro_nome_responsavel=_extrair_primeiro_nome(contato.get("nome")),
				primeiro_nome_jovem=_extrair_primeiro_nome(jovem.get("nome_completo")),
				sexo_jovem=jovem.get("sexo"),
				sexo_responsavel=contato.get("sexo"),
				tipo_registro=tipo_registro,
				numero_registro=numero_registro,
			),
			contexto=_contexto_de_log(
				assunto="Registro criado",
				tipo=DESTINATARIO_RESPONSAVEL,
				novo_associado=associado_name,
				nome=contato.get("nome"),
			),
			link="/responsavel/beneficiarios",
			rotulo_acao="Ver beneficiários",
		)
		_carimbar(associado_name, "data_mensagem_registro_criado", getdate(today()))
	except Exception:
		frappe.log_error(frappe.get_traceback(), f"Aviso de registro criado: {associado_name}")


def on_novo_associado_atualizado(doc, method=None) -> None:
	"""``doc_events`` de ``Novo Associado``: dispara as mensagens da visita e do registro.

	Cobre todos os caminhos de escrita (portal da recepção, MCP e Desk) porque todos passam
	por ``doc.save()``.
	"""
	if frappe.flags.in_install or frappe.flags.in_patch or frappe.flags.in_migrate:
		return
	if doc.flags.get("ignore_notificacoes"):
		return

	anterior = doc.get_doc_before_save()
	if not anterior:
		return

	if doc.primeira_visita_realizada and not anterior.primeira_visita_realizada:
		notificar_recepcao_realizada(doc.name)
		notificar_orientacao_pos_visita(doc.name)

	# O número de registro informado no funil é o gatilho do aviso que entrega o número ao
	# responsável — e é esse aviso que destrava as cobranças de ficha médica e id@escoteiros.
	# Antes, a mensagem dependia do cadastro do ``Associado``, que costuma chegar bem depois.
	# Enfileirado como no controller de ``Associado``: o envio não pode segurar o save.
	if (doc.numero_de_registro or "").strip() and not (anterior.numero_de_registro or "").strip():
		frappe.enqueue(
			"gris.api.recepcao_mensagens.notificar_registro_criado",
			queue="short",
			timeout=120,
			job_name=f"notificar_registro_criado:{doc.name}",
			associado_name=doc.name,
			enqueue_after_commit=True,
		)


# ─── Jobs agendados ───────────────────────────────────────────────────────────


def notificar_visitas_do_dia() -> None:
	"""Sábado de manhã: publica no grupo de chefes as visitas marcadas para hoje.

	A mensagem sai mesmo sem nenhuma visita — os chefes contam com ela para saber que o dia
	está livre, e um silêncio seria indistinguível de uma falha do robô.
	"""
	logger = obter_logger("recepcao_mensagens")
	data_hoje = getdate(today())

	if not _mensagem_habilitada("msg_visitas_do_dia"):
		definir_resumo(MENSAGEM_DESATIVADA)
		return

	grupo_jid = _grupo("grupo_chefes_secao_whatsapp")
	if not grupo_jid:
		logger.warning("Visitas do dia não enviadas: grupo de chefes de seção não configurado.")
		definir_resumo("Grupo de chefes de seção não configurado — nada enviado.")
		return

	visitas = frappe.get_all(
		"Agenda de Visitas",
		filters={"data_da_visita": data_hoje},
		fields=["name", "jovem", "visita_confirmada", "ramo"],
	)
	metrica("visitas_encontradas", len(visitas), incrementar=False)

	jovens_names = [str(visita.jovem) for visita in visitas if visita.jovem]
	jovens = (
		frappe.get_all(
			"Novo Associado",
			filters={"name": ["in", jovens_names]},
			fields=["name", "nome_completo", "data_de_nascimento", "sexo", "ramo"],
		)
		if jovens_names
		else []
	)
	jovem_por_name = {str(row.get("name")): row for row in jovens}
	contatos = _buscar_contatos_responsaveis(jovens_names)

	visitas_por_ramo: dict[str, list[str]] = defaultdict(list)
	# Cinto de segurança: cada jovem tem uma visita só (ver ``gris.api.recepcao_visitas``),
	# mas um registro duplicado de legado não pode listar a mesma criança duas vezes.
	ja_listados: set[str] = set()
	for visita in visitas:
		if str(visita.jovem) in ja_listados:
			logger.warning(f"Visita {visita.name} ignorada: {visita.jovem} já está na lista do dia.")
			metrica("visitas_duplicadas")
			continue

		jovem = jovem_por_name.get(str(visita.jovem)) or {}
		# O ramo do jovem é recalculado diariamente pela idade; o da visita pode estar velho.
		ramo = (jovem.get("ramo") or visita.get("ramo") or "").strip()
		if ramo not in RAMOS:
			logger.warning(f"Visita {visita.name} sem ramo reconhecido ({ramo or '—'}) — fora da lista.")
			metrica("visitas_sem_ramo")
			continue

		nome = jovem.get("nome_completo") or str(visita.jovem)
		idade = formatar_idade(jovem.get("data_de_nascimento")) or "idade não informada"
		contato = contatos.get(str(visita.jovem))
		responsavel = (contato or {}).get("nome") or "responsável não cadastrado"
		confirmacao = "confirmado" if visita.get("visita_confirmada") else "não confirmado"
		visitas_por_ramo[ramo].append(
			f"{nome} - {idade} - {_filiacao(jovem.get('sexo'))} {responsavel} ({confirmacao})"
		)
		ja_listados.add(str(visita.jovem))

	listadas = sum(len(itens) for itens in visitas_por_ramo.values())
	try:
		enviar_para_grupo(
			grupo_jid,
			_montar_visitas_do_dia(data_hoje, visitas_por_ramo),
			# Sem ``novo_associado``: a mensagem lista as visitas do dia inteiro, então não
			# é a mensagem de um jovem só e não entra na ficha de nenhum deles.
			contexto=_contexto_de_log(assunto="Visitas do dia", tipo=DESTINATARIO_CHEFES),
		)
	except Exception:
		logger.exception("Falha ao enviar as visitas do dia para o grupo de chefes de seção.")
		metrica("falhas_no_envio")
		frappe.log_error(frappe.get_traceback(), f"Visitas do dia: {data_hoje}")
		definir_resumo("Falha ao enviar as visitas do dia — veja o Error Log.")
		return

	metrica("visitas_listadas", listadas, incrementar=False)
	logger.info(f"{listadas} visita(s) listada(s) para {data_hoje} no grupo de chefes de seção.")
	definir_resumo(f"{listadas} visita(s) de {data_hoje} publicada(s) no grupo de chefes de seção.")


def enviar_lembretes_dados_registro() -> None:
	"""Cobra do responsável o preenchimento dos dados enquanto o jovem espera por eles.

	Os primeiros lembretes seguem os dias configurados (padrão 4, 6 e 8 dias após o status
	virar "Aguardar Dados") e depois se repetem a cada N dias. O degrau vencido é recalculado
	a cada execução a partir da data do status, então uma execução perdida não desloca a série.

	Nos Filhotes o primeiro lembrete espera o prazo de envio dos dados do ramo — ver
	``_degraus_do_lembrete_de_dados``.
	"""
	logger = obter_logger("recepcao_mensagens")
	data_hoje = getdate(today())

	if not _mensagem_habilitada("msg_lembrete_dados"):
		definir_resumo(MENSAGEM_DESATIVADA)
		return

	pendentes = frappe.get_all(
		"Novo Associado",
		filters={
			"status": STATUS_AGUARDAR_DADOS,
			"dados_para_registro_enviados": 0,
			"data_status_aguardar_dados": ["is", "set"],
		},
		fields=[
			"name",
			"nome_completo",
			"sexo",
			"ramo",
			"responsavel_recepcao",
			"data_status_aguardar_dados",
			"data_lembrete_dados",
		],
	)

	if not pendentes:
		logger.info("Nenhum novo associado aguardando o preenchimento dos dados.")
		definir_resumo("Nenhum novo associado aguardando dados — nada a cobrar.")
		return

	metrica("aguardando_dados", len(pendentes), incrementar=False)
	contatos = _buscar_contatos_responsaveis([str(jovem.name) for jovem in pendentes])

	enviados = 0
	for jovem in pendentes:
		try:
			inicio = getdate(jovem.data_status_aguardar_dados)
			degraus = _degraus_do_lembrete_de_dados(date_diff(data_hoje, inicio), jovem.get("ramo"))
			if not degraus:
				continue

			alvo = getdate(add_days(inicio, degraus[-1]))
			if jovem.data_lembrete_dados and getdate(jovem.data_lembrete_dados) >= alvo:
				continue

			contato = contatos.get(str(jovem.name))
			telefone = (contato or {}).get("telefone")
			if not telefone:
				logger.warning(f"Lembrete de dados não enviado: nenhum telefone para {jovem.name}.")
				metrica("sem_telefone")
				continue

			avisar_responsavel(
				contato,
				str(jovem.name),
				"recepcao.pendencia",
				titulo="Faltam os dados para o registro",
				resumo=(
					f"Os dados de {_extrair_primeiro_nome(jovem.nome_completo)} ainda não foram "
					"preenchidos. O link está na mensagem."
				),
				mensagem=_montar_lembrete_dados(
					primeiro_nome_responsavel=_extrair_primeiro_nome(contato.get("nome")),
					primeiro_nome_jovem=_extrair_primeiro_nome(jovem.nome_completo),
					sexo_jovem=jovem.get("sexo"),
					recepcionista=_buscar_contato_do_recepcionista(jovem.responsavel_recepcao),
				),
				contexto=_contexto_de_log(
					assunto="Lembrete de dados para registro",
					tipo=DESTINATARIO_RESPONSAVEL,
					novo_associado=str(jovem.name),
					nome=contato.get("nome"),
				),
			)
			_carimbar(str(jovem.name), "data_lembrete_dados", data_hoje)
			enviados += 1
			logger.info(
				f"Lembrete de dados enviado para o responsável de "
				f"{jovem.nome_completo or jovem.name} (degrau de {degraus[-1]} dia(s))."
			)
		except Exception:
			logger.exception(f"Falha ao cobrar os dados de registro de {jovem.name}.")
			metrica("falhas_no_envio")
			frappe.log_error(frappe.get_traceback(), f"Lembrete de dados de registro: {jovem.name}")

	metrica("enviados", enviados, incrementar=False)
	definir_resumo(f"{enviados} de {len(pendentes)} lembrete(s) de preenchimento de dados enviado(s).")


def _enviar_lembretes_para_responsavel(
	*,
	rotulo: str,
	filtros: dict,
	campo_carimbo: str,
	intervalo: int,
	montar_mensagem,
	campos_extras: list[str] | None = None,
	resumir: bool = True,
	elegivel: Callable[[frappe._dict], bool] | None = None,
) -> tuple[int, int]:
	"""Motor comum dos lembretes recorrentes dirigidos ao responsável.

	``montar_mensagem(jovem, contato)`` devolve o texto; ``filtros`` define quem ainda está
	pendente. O carimbo em ``campo_carimbo`` segura o próximo envio por ``intervalo`` dias.
	``elegivel(jovem)`` descarta quem o SQL não consegue filtrar sozinho (os campos que ele lê
	vão em ``campos_extras``).

	Devolve ``(enviados, elegíveis)``. Quem roda o motor mais de uma vez no mesmo job passa
	``resumir=False`` e consolida os números, senão a última passada apaga a anterior.
	"""
	logger = obter_logger("recepcao_mensagens")
	data_hoje = getdate(today())

	campos = ["name", "nome_completo", "sexo", campo_carimbo, *(campos_extras or [])]
	pendentes = frappe.get_all(
		"Novo Associado",
		filters={**filtros, "status": ["not in", STATUS_IGNORADOS]},
		fields=list(dict.fromkeys(campos)),
	)

	elegiveis = [
		jovem
		for jovem in pendentes
		if (elegivel is None or elegivel(jovem))
		and _passou_o_intervalo(jovem.get(campo_carimbo), data_hoje, intervalo)
	]

	if not elegiveis:
		logger.info(f"Nenhum lembrete de {rotulo} a enviar hoje.")
		if resumir:
			definir_resumo(f"Nenhum lembrete de {rotulo} a enviar hoje.")
		return 0, 0

	if resumir:
		metrica("elegiveis", len(elegiveis), incrementar=False)
	contatos = _buscar_contatos_responsaveis([str(jovem.name) for jovem in elegiveis])

	enviados = 0
	for jovem in elegiveis:
		try:
			contato = contatos.get(str(jovem.name))
			telefone = (contato or {}).get("telefone")
			if not telefone:
				logger.warning(f"Lembrete de {rotulo} não enviado: nenhum telefone para {jovem.name}.")
				metrica("sem_telefone")
				continue

			avisar_responsavel(
				contato,
				str(jovem.name),
				"recepcao.pendencia",
				# Genérico de propósito: o rótulo pode ser "ficha médica", e o título vai para a
				# tela bloqueada.
				titulo="Pendência no cadastro",
				resumo=(
					f"Falta um passo no cadastro de {_extrair_primeiro_nome(jovem.nome_completo)}. "
					"Os detalhes estão na mensagem."
				),
				mensagem=montar_mensagem(jovem, contato),
				contexto=_contexto_de_log(
					assunto=f"Lembrete de {rotulo}",
					tipo=DESTINATARIO_RESPONSAVEL,
					novo_associado=str(jovem.name),
					nome=(contato or {}).get("nome"),
				),
			)
			_carimbar(str(jovem.name), campo_carimbo, data_hoje)
			enviados += 1
			logger.info(f"Lembrete de {rotulo} enviado sobre {jovem.nome_completo or jovem.name}.")
		except Exception:
			logger.exception(f"Falha ao enviar o lembrete de {rotulo} de {jovem.name}.")
			metrica("falhas_no_envio")
			frappe.log_error(frappe.get_traceback(), f"Lembrete de {rotulo}: {jovem.name}")

	if resumir:
		metrica("enviados", enviados, incrementar=False)
		definir_resumo(f"{enviados} de {len(elegiveis)} lembrete(s) de {rotulo} enviado(s).")

	return enviados, len(elegiveis)


def enviar_lembretes_pesquisa_novos_associados() -> None:
	"""Pede a resposta da pesquisa de novos associados a quem já enviou os dados de registro."""
	if not _mensagem_habilitada("msg_lembrete_pesquisa"):
		definir_resumo(MENSAGEM_DESATIVADA)
		return

	_enviar_lembretes_para_responsavel(
		rotulo="pesquisa de novos associados",
		filtros={
			"dados_para_registro_enviados": 1,
			"pesquisa_de_novos_associados_respondida": 0,
		},
		campo_carimbo="data_lembrete_pesquisa",
		intervalo=_intervalo("lembrete_pesquisa_intervalo_dias", INTERVALO_PESQUISA_PADRAO),
		montar_mensagem=lambda jovem, contato: _montar_lembrete_pesquisa(
			_extrair_primeiro_nome(contato.get("nome"))
		),
	)


def enviar_lembretes_ficha_medica() -> None:
	"""Cobra a ficha médica no Paxtu de quem já teve o registro escolhido efetivado.

	Registro provisório e definitivo têm etapas de efetivação distintas: cada tipo é filtrado
	pela sua, mantendo a seleção no SQL.

	A etapa de efetivação sozinha não basta: ela é marcada pela recepção e pode acontecer
	antes de o responsável saber o número de registro. Ver ``_filtro_registro_ja_comunicado``.
	"""
	if not _mensagem_habilitada("msg_lembrete_ficha_medica"):
		definir_resumo(MENSAGEM_DESATIVADA)
		return

	intervalo = _intervalo("lembrete_ficha_medica_intervalo_dias", INTERVALO_FICHA_MEDICA_PADRAO)
	base = {"ficha_medica_preenchida": 0, **_filtro_registro_ja_comunicado()}

	enviados = 0
	elegiveis = 0
	for tipo, campo_efetivado in (
		("Provisório", "registro_provisorio_efetivado"),
		("Definitivo", "registro_definitivo_efetivado"),
	):
		parciais = _enviar_lembretes_para_responsavel(
			rotulo=f"ficha médica ({tipo.lower()})",
			filtros={**base, "tipo_de_registro": tipo, campo_efetivado: 1},
			campo_carimbo="data_lembrete_ficha_medica",
			intervalo=intervalo,
			montar_mensagem=lambda jovem, contato: _montar_lembrete_ficha_medica(
				primeiro_nome_responsavel=_extrair_primeiro_nome(contato.get("nome")),
				primeiro_nome_jovem=_extrair_primeiro_nome(jovem.nome_completo),
				sexo_jovem=jovem.get("sexo"),
			),
			resumir=False,
		)
		enviados += parciais[0]
		elegiveis += parciais[1]

	# Consolidado das duas passadas: o resumo de uma apagaria o da outra.
	metrica("elegiveis", elegiveis, incrementar=False)
	metrica("enviados", enviados, incrementar=False)
	definir_resumo(f"{enviados} de {elegiveis} lembrete(s) de ficha médica enviado(s).")


def enviar_lembretes_id_escoteiros() -> None:
	"""Cobra a criação do id@escoteiros de quem já preencheu a ficha médica.

	Também espera o aviso do número de registro: a ficha médica pode ter sido marcada à mão
	pela recepção, sem o responsável ter recebido nada. Ver ``_filtro_registro_ja_comunicado``.

	Só cobra quem tem 15 anos ou mais: abaixo disso o id@escoteiros é opcional e a família não
	recebe mensagem nenhuma (ver ``id_escoteiros_obrigatorio``).
	"""
	if not _mensagem_habilitada("msg_lembrete_id_escoteiros"):
		definir_resumo(MENSAGEM_DESATIVADA)
		return

	_enviar_lembretes_para_responsavel(
		rotulo="id@escoteiros",
		filtros={
			"ficha_medica_preenchida": 1,
			"id_escoteiros_criado": 0,
			**_filtro_registro_ja_comunicado(),
		},
		campo_carimbo="data_lembrete_id_escoteiros",
		intervalo=_intervalo("lembrete_id_escoteiros_intervalo_dias", INTERVALO_ID_ESCOTEIROS_PADRAO),
		montar_mensagem=lambda jovem, contato: _montar_lembrete_id_escoteiros(
			_extrair_primeiro_nome(contato.get("nome"))
		),
		campos_extras=["data_de_nascimento"],
		elegivel=lambda jovem: id_escoteiros_obrigatorio(jovem, today()),
	)


def _acolhida_dos_filhotes_ainda_no_prazo(jovens: list, data_hoje) -> set[str]:
	"""Filhotes cujo primeiro aviso de acolhida ainda não venceu.

	O prazo (``dias_de_acolhida_filhotes``) conta da efetivação do registro definitivo, lida
	do histórico de etapas numa consulta só. Quem já recebeu um aviso segue a cadência normal,
	e quem não tem a data no histórico (etapa marcada antes de o histórico existir) não é
	segurado — sem data, segurar seria silenciar o aviso para sempre.
	"""
	candidatos = [
		str(jovem.name)
		for jovem in jovens
		if jovem.get("ramo") == RAMO_FILHOTES and not jovem.get("data_lembrete_acolhida")
	]
	if not candidatos:
		return set()

	efetivados_em = {
		linha.parent: linha.concluida_em
		for linha in frappe.get_all(
			"Etapa do Fluxo Concluida",
			filters={
				"parenttype": "Novo Associado",
				"parent": ["in", candidatos],
				"etapa": "registro_definitivo_efetivado",
			},
			fields=["parent", "concluida_em"],
		)
		if linha.concluida_em
	}

	prazo = dias_de_acolhida_filhotes()
	return {
		nome
		for nome, efetivado_em in efetivados_em.items()
		if date_diff(data_hoje, getdate(efetivado_em)) < prazo
	}


def enviar_lembretes_acolhida_lenco() -> None:
	"""Lembra o grupo de chefes da acolhida e da entrega do lenço após o registro definitivo.

	Diferente dos outros lembretes, o destinatário é o grupo — o carimbo continua no jovem
	porque a cadência é por jovem, não por grupo.

	Nos Filhotes a acolhida acontece mais tarde: o primeiro aviso espera o prazo de acolhida
	do ramo, contado da efetivação do definitivo. Ver ``_acolhida_dos_filhotes_ainda_no_prazo``.
	"""
	logger = obter_logger("recepcao_mensagens")
	data_hoje = getdate(today())
	intervalo = _intervalo("lembrete_acolhida_intervalo_dias", INTERVALO_ACOLHIDA_PADRAO)

	if not _mensagem_habilitada("msg_acolhida"):
		definir_resumo(MENSAGEM_DESATIVADA)
		return

	grupo_jid = _grupo("grupo_chefes_secao_whatsapp")
	if not grupo_jid:
		logger.warning("Avisos de acolhida não enviados: grupo de chefes de seção não configurado.")
		definir_resumo("Grupo de chefes de seção não configurado — nada enviado.")
		return

	pendentes = frappe.get_all(
		"Novo Associado",
		filters={
			"registro_definitivo_efetivado": 1,
			"reuniao_de_acolhida_realizada": 0,
			"status": ["not in", STATUS_IGNORADOS],
		},
		fields=["name", "nome_completo", "sexo", "data_de_nascimento", "ramo", "data_lembrete_acolhida"],
	)
	elegiveis = [
		jovem
		for jovem in pendentes
		if _passou_o_intervalo(jovem.get("data_lembrete_acolhida"), data_hoje, intervalo)
	]
	no_prazo = _acolhida_dos_filhotes_ainda_no_prazo(elegiveis, data_hoje)
	elegiveis = [jovem for jovem in elegiveis if str(jovem.name) not in no_prazo]

	if not elegiveis:
		logger.info("Nenhum aviso de acolhida a enviar hoje.")
		definir_resumo("Nenhum aviso de acolhida a enviar hoje.")
		return

	metrica("elegiveis", len(elegiveis), incrementar=False)
	contatos = _buscar_contatos_responsaveis([str(jovem.name) for jovem in elegiveis])
	chefes_por_ramo = buscar_contatos_chefes_por_ramo(
		[jovem.get("ramo") for jovem in elegiveis if jovem.get("ramo")]
	)

	enviados = 0
	for jovem in elegiveis:
		try:
			telefones_chefes = [
				chefe.get("telefone")
				for chefe in chefes_por_ramo.get(jovem.get("ramo"), [])
				if chefe.get("telefone")
			]
			mencoes = " ".join(_mencao(telefone) for telefone in telefones_chefes).strip()

			enviar_para_grupo(
				grupo_jid,
				_montar_acolhida(
					primeiro_nome_jovem=_extrair_primeiro_nome(jovem.nome_completo),
					sexo_jovem=jovem.get("sexo"),
					ficha=_ficha_do_jovem(jovem, contatos.get(str(jovem.name))),
					mencao=mencoes,
					# Já houve um envio antes: o anúncio "chegou a hora" vira cobrança.
					repeticao=bool(jovem.get("data_lembrete_acolhida")),
				),
				mencionar=telefones_chefes or None,
				contexto=_contexto_de_log(
					assunto="Acolhida e entrega do lenço",
					tipo=DESTINATARIO_CHEFES,
					novo_associado=str(jovem.name),
				),
			)
			_carimbar(str(jovem.name), "data_lembrete_acolhida", data_hoje)
			enviados += 1
			logger.info(f"Aviso de acolhida enviado sobre {jovem.nome_completo or jovem.name}.")
		except Exception:
			logger.exception(f"Falha ao enviar o aviso de acolhida de {jovem.name}.")
			metrica("falhas_no_envio")
			frappe.log_error(frappe.get_traceback(), f"Aviso de acolhida: {jovem.name}")

	metrica("enviados", enviados, incrementar=False)
	definir_resumo(f"{enviados} de {len(elegiveis)} aviso(s) de acolhida enviado(s).")
