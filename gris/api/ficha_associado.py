"""Montagem da ficha do Associado para as páginas do portal.

A mesma ficha aparece em dois lugares: `/associados/detalhe`, onde a gestão e o
responsável vinculado a abrem (e editam), e `/meu_painel/minha_ficha`, onde o próprio
associado vê o cadastro dele. Quem pode abrir cada uma é problema da página; aqui só se
decide o que a ficha mostra e o que fica editável.

A ficha é de leitura (rótulo e valor). Só os anos de afastamento e a guarda se editam,
cada um pelo seu lápis. Cada campo sai daqui com o texto de leitura (`display`), o link
quando há um (`href`), o número do WhatsApp (`whatsapp`) e o tipo de controle (`kind`).
"""

from urllib.parse import quote

import frappe
from frappe.utils import getdate, today

from gris.api.members_portal import GESTOR_ALLOWED_UPDATE_FIELDS, RESPONSAVEL_ALLOWED_UPDATE_FIELDS
from gris.api.pessoas import associado_do_responsavel
from gris.utils.contato import format_phone

#: Funções do SIGUE em que "Eleito" faz sentido; nas outras o campo nem aparece.
FUNCOES_COM_ELEICAO = {"Diretor", "Diretor Presidente"}

#: A partir de quantos dias para o fim da validade o cabeçalho avisa.
DIAS_AVISO_VALIDADE = 60

#: Rótulos curtos: dentro do bloco "1º responsável" o rótulo do DocType ("Nome Primeiro
#: Responsável") repete o que o título do bloco já disse.
ROTULOS = {
	"data_de_nascimento": "Nascimento",
	"email": "E-mail",
	"id_escoteiros": "id@escoteiros",
	"registro_isento": "Registro isento",
	"anos_afastamento": "Afastamento",
	"nome_responsavel_1": "Nome",
	"telefone_responsavel_1": "Telefone",
	"email_responsavel_1": "E-mail",
	"estado_civil_responsavel_1": "Estado civil",
	"nome_responsavel_2": "Nome",
	"telefone_responsavel_2": "Telefone",
	"email_responsavel_2": "E-mail",
	"estado_civil_responsavel_2": "Estado civil",
	"pais_divorciados": "Pais divorciados",
	"tipo_guarda": "Tipo de guarda",
	"guardiao_legal_responsavel_1": "1º responsável é guardião legal",
	"guardiao_legal_responsavel_2": "2º responsável é guardião legal",
}

#: Contato e nascimento. Endereço, sexo, etnia, religião e estado civil ficam fora da
#: ficha do portal por decisão do produto (2026-12-04).
CAMPOS_CONTATO = ["data_de_nascimento", "email", "telefone", "id_escoteiros"]

#: O que sobra do registro depois que ramo, categoria, seção, número, tipo, status e
#: validade sobem para o cabeçalho.
CAMPOS_REGISTRO = ["equipe", "funcao", "registro_isento", "anos_afastamento", "eleito"]

CAMPOS_RESPONSAVEL = {
	1: ["nome_responsavel_1", "telefone_responsavel_1", "email_responsavel_1", "estado_civil_responsavel_1"],
	2: ["nome_responsavel_2", "telefone_responsavel_2", "email_responsavel_2", "estado_civil_responsavel_2"],
}
CAMPOS_GUARDA = [
	"pais_divorciados",
	"tipo_guarda",
	"guardiao_legal_responsavel_1",
	"guardiao_legal_responsavel_2",
]
CAMPOS_GUARDIAO = {"guardiao_legal_responsavel_1", "guardiao_legal_responsavel_2"}

#: O que cada papel edita vem de `members_portal`, que é quem de fato barra no salvar.
EDITAVEIS_GESTOR = GESTOR_ALLOWED_UPDATE_FIELDS
EDITAVEIS_RESPONSAVEL = RESPONSAVEL_ALLOWED_UPDATE_FIELDS

#: Ícone Lucide de cada linha da ficha (cinza, antes do rótulo).
ICONES = {
	"data_de_nascimento": "cake",
	"email": "mail",
	"telefone": "phone",
	"id_escoteiros": "at-sign",
	"equipe": "users-round",
	"funcao": "id-card",
	"registro_isento": "shield-check",
	"anos_afastamento": "pause",
	"eleito": "square-check",
}

RAMOS_COM_COR = {
	"Filhotes": "filhotes",
	"Lobinho": "lobinho",
	"Escoteiro": "escoteiro",
	"Sênior": "senior",
	"Pioneiro": "pioneiro",
}


def montar_ficha(
	context,
	doc,
	user_roles: set,
	*,
	can_manage_member_admin: bool = False,
	is_linked_responsavel: bool = False,
	ficha_propria: bool = False,
):
	"""Preenche o contexto da ficha a partir do `Associado` já carregado.

	``ficha_propria`` é a ficha vista pelo próprio associado: só leitura, sem as ações
	da gestão e sem o link para a página dos responsáveis (que é da gestão). O
	``update_member`` também recusa a edição — a trava aqui é de apresentação.
	"""
	if ficha_propria:
		can_manage_member_admin = False
		is_linked_responsavel = False
	context.ficha_propria = ficha_propria
	hoje = getdate(today())
	context.hoje_iso = str(hoje)

	# Cabeçalho: quem é, de que ramo e seção, e se o registro está em dia.
	context.head_nome = doc.nome_completo or doc.name
	context.head_iniciais = _iniciais(context.head_nome)
	context.head_registro = doc.registro or ""
	context.head_tipo_registro = doc.tipo_registro or ""
	context.head_status = doc.status or "Desconhecido"
	context.head_status_tom = _tom_do_status(doc.status)
	context.head_validade = _data(doc.validade_registro)
	context.head_validade_aviso, context.head_validade_tom = _aviso_de_validade(
		doc.status, doc.validade_registro, hoje
	)
	# O status vem da importação do SIGUE e envelhece entre uma e outra; com a validade
	# já passada, "Válido" ao lado de "venceu há 30 dias" seria contradição.
	if context.head_validade_tom == "danger":
		context.head_status = "Vencido"
		context.head_status_tom = "danger"
	ramo = (doc.ramo or "").strip()
	context.head_ramo = ramo if ramo and ramo != "Não se aplica" else ""
	context.head_ramo_chave = RAMOS_COM_COR.get(ramo, "")
	# Recorte do emblema oficial (logos_ramos/Logo_ramo_*_principal.png), sem a palavra.
	context.head_emblema = (
		f"/assets/gris/images/logos_ramos/emblema-{context.head_ramo_chave}.webp"
		if context.head_ramo_chave
		else ""
	)
	context.head_categoria = doc.categoria or ""
	context.head_secao = doc.secao or ""

	meta = frappe.get_meta("Associado")
	df_map = {d.fieldname: d for d in meta.fields}

	is_beneficiario = (doc.categoria or "").strip().lower().startswith("benef")  # cobre Beneficiário
	context.is_beneficiario = is_beneficiario

	if can_manage_member_admin:
		editaveis = EDITAVEIS_GESTOR
	elif is_linked_responsavel:
		editaveis = EDITAVEIS_RESPONSAVEL
	else:
		editaveis = set()

	def campo(fieldname):
		df = df_map.get(fieldname)
		if not df:
			return None
		value = doc.get(fieldname)
		# "-" é o "sem valor" do Select de tipo de guarda.
		vazio = value in (None, "", "-") or (df.fieldtype == "Int" and not value)
		editable = fieldname in editaveis
		item = {
			"fieldname": fieldname,
			"label": ROTULOS.get(fieldname) or df.label or fieldname,
			"value": "" if value is None else value,
			"display": "",
			"detalhe": "",
			"href": "",
			"whatsapp": "",
			"kind": _tipo_de_controle(fieldname, df.fieldtype),
			"icone": ICONES.get(fieldname, ""),
			"options_items": [],
			"editable": editable,
		}

		if df.fieldtype == "Select":
			opcoes = [o for o in (df.options or "").split("\n") if o]
			# Valor gravado fora da lista (importação antiga) continua escolhível; senão o
			# select abriria em "Não informado" e contaria como alteração.
			if value and value not in opcoes:
				opcoes.append(value)
			# Sem item vazio no topo o select do Basecoat grava a primeira opção sozinho.
			item["options_items"] = [{"value": "", "label": "Não informado"}] + [
				{"value": o, "label": o} for o in opcoes
			]
		if df.fieldtype == "Check":
			item["value"] = 1 if value else 0
			item["display"] = "Sim" if value else "Não"
		elif not vazio:
			item["display"] = _texto(fieldname, df, value, hoje, item)

		# Sem anos de afastamento é zero, não falta de informação.
		if fieldname == "anos_afastamento":
			item["display"] = anos_de_afastamento(value)
		item["copiavel"] = item["kind"] in ("email", "phone") and bool(item["display"])

		# Vazio e somente leitura é só ruído: não há o que ver nem o que fazer ali.
		item["oculto"] = not editable and not item["display"]
		return item

	def grupo(fieldnames):
		return [c for c in (campo(f) for f in fieldnames) if c]

	context.group_contato = grupo(CAMPOS_CONTATO)
	registro = CAMPOS_REGISTRO if (doc.funcao or "") in FUNCOES_COM_ELEICAO else CAMPOS_REGISTRO[:-1]
	context.group_registro = grupo(registro)

	# Responsáveis como estão no registro (campos achatados do SIGUE), em blocos.
	if is_beneficiario:
		context.blocos_responsavel = [
			{
				"titulo": f"{n}º responsável",
				"campos": grupo(CAMPOS_RESPONSAVEL[n]),
			}
			for n in (1, 2)
		]
		for bloco in context.blocos_responsavel:
			bloco["vazio"] = not any(c["display"] for c in bloco["campos"])
		context.group_guarda = grupo(CAMPOS_GUARDA)
	else:
		context.blocos_responsavel = []
		context.group_guarda = []
	context.group_responsaveis = [c for b in context.blocos_responsavel for c in b["campos"]] + list(
		context.group_guarda
	)

	# Hobbies e habilidades saem do laço genérico: `habilidades` é uma Table MultiSelect e
	# `frappe.format_value` não tem o que fazer com ela.
	context.hobbies_texto = (doc.o_que_gosta_de_fazer_no_dia_a_dia or "").strip()
	context.habilidades_list = [linha.habilidade for linha in (doc.habilidades or [])]
	context.e_responsavel_legal = bool(doc.e_responsavel_legal)

	# Os cards de responsável vêm do vínculo, não dos campos achatados acima: é o vínculo
	# que sabe quem é a pessoa de verdade e para qual ficha mandar.
	if ficha_propria:
		# O próprio associado vê quem são os responsáveis dele, sem o link para a página
		# de detalhes de cada um, que é da gestão.
		context.responsaveis_vinculados = [
			{**pessoa, "url": None} for pessoa in _responsaveis_vinculados(doc.name)
		]
	else:
		context.responsaveis_vinculados = (
			_responsaveis_vinculados(doc.name) if _pode_ver_responsaveis(user_roles) else []
		)

	# Os toggles de guardião só fazem sentido com pais divorciados e guarda unilateral.
	pais_div = (doc.pais_divorciados or "").strip() == "Sim"
	tipo_guarda = (doc.tipo_guarda or "").strip()
	context.show_guard_block = is_beneficiario
	context.show_guardian_toggles = bool(pais_div and tipo_guarda and tipo_guarda.lower() == "unilateral")
	context.campos_guardiao = CAMPOS_GUARDIAO

	# Histórico: o mais recente primeiro, que é o que se procura ao abrir a ficha.
	historico_rows = []
	has_open_historico = False
	for row in doc.historico_no_grupo or []:
		if not row.data_de_desligamento:
			has_open_historico = True
		historico_rows.append(
			{
				"ingresso": _data(row.data_de_ingresso),
				"desligamento": _data(row.data_de_desligamento),
				"em_aberto": not row.data_de_desligamento,
				"duracao": _duracao(row.data_de_ingresso, row.data_de_desligamento or hoje),
				"_ordem": getdate(row.data_de_ingresso) if row.data_de_ingresso else hoje,
			}
		)
	historico_rows.sort(key=lambda r: r.pop("_ordem"), reverse=True)
	context.historico_no_grupo_rows = historico_rows
	context.has_open_historico = has_open_historico
	# "No grupo desde" é o período em andamento: com uma saída no meio, a data do primeiro
	# ingresso diria mais tempo do que a pessoa tem de fato.
	abertos = [
		getdate(r.data_de_ingresso)
		for r in (doc.historico_no_grupo or [])
		if r.data_de_ingresso and not r.data_de_desligamento
	]
	desde = max(abertos) if abertos else None
	context.no_grupo_desde = _data(desde) if desde else ""
	context.no_grupo_ha = _duracao(desde, hoje) if desde else ""

	context.can_edit_member = bool(editaveis)
	context.can_manage_member_admin = can_manage_member_admin

	id_escoteiros = (doc.id_escoteiros or "").strip().lower()
	has_desk_access = "Acesso ao Desk" in user_roles
	is_valid_registration = (doc.status or "").strip().lower() in {"válido", "valido"}
	has_valid_id_escoteiros = bool(id_escoteiros) and id_escoteiros.endswith("@escoteiros.org.br")
	user_already_exists = bool(has_valid_id_escoteiros and frappe.db.exists("User", id_escoteiros))
	context.can_create_associate_user = bool(
		not ficha_propria
		and has_desk_access
		and is_valid_registration
		and has_valid_id_escoteiros
		and not user_already_exists
	)

	# Funções no organograma: permissão própria, separada da edição da ficha. O
	# `Gestor de Adultos` abre a página mas não edita nada nela — as funções internas
	# são justamente o que ele administra.
	from gris.api.gestao_adultos.atribuicoes import (
		listar_areas_com_funcoes,
		listar_funcoes_do_associado,
		pode_gerenciar_funcoes,
	)

	context.pode_gerenciar_funcoes = not ficha_propria and pode_gerenciar_funcoes()
	if context.pode_gerenciar_funcoes:
		context.funcoes_internas_rows = listar_funcoes_do_associado(doc.name)
		context.areas_com_funcoes = listar_areas_com_funcoes()
	else:
		context.funcoes_internas_rows = []
		context.areas_com_funcoes = []

	context.associado = doc


def _tipo_de_controle(fieldname: str, fieldtype: str) -> str:
	if fieldtype == "Date":
		return "date"
	if fieldtype == "Select":
		return "select"
	if fieldtype == "Check":
		return "check"
	if fieldtype == "Int":
		return "int"
	if fieldtype == "Phone" or fieldname.startswith("telefone"):
		return "phone"
	if fieldname.startswith("email") or fieldname == "id_escoteiros":
		return "email"
	return "text"


def _texto(fieldname, df, value, hoje, item) -> str:
	"""Texto de leitura do campo; preenche `href` e `detalhe` de passagem."""
	if df.fieldtype == "Date":
		if fieldname == "data_de_nascimento":
			anos = _anos_completos(value, hoje)
			if anos is not None and anos >= 0:
				item["detalhe"] = "1 ano" if anos == 1 else f"{anos} anos"
		return _data(value)
	if item["kind"] == "phone":
		numero = _numero_do_whatsapp(value)
		if numero:
			item["href"] = f"tel:+{numero}"
			item["whatsapp"] = f"https://wa.me/{numero}"
		return telefone_legivel(value)
	if item["kind"] == "email":
		item["href"] = f"mailto:{value}"
		return str(value)
	if df.fieldtype == "Int":
		return str(value)
	return str(value).strip()


def anos_de_afastamento(valor) -> str:
	anos = int(valor or 0)
	if anos <= 0:
		return "Nenhum"
	return "1 ano" if anos == 1 else f"{anos} anos"


def telefone_legivel(telefone) -> str:
	"""`+5511954252317` → `(11) 95425-2317`. Fora do padrão brasileiro, volta como veio."""
	normalizado = str(format_phone(telefone) or "")
	digitos = "".join(c for c in normalizado if c.isdigit())
	if normalizado.startswith("+55") and len(digitos) in (12, 13):
		ddd, numero = digitos[2:4], digitos[4:]
		return f"({ddd}) {numero[:-4]}-{numero[-4:]}"
	return str(telefone or "")


def _numero_do_whatsapp(telefone) -> str | None:
	normalizado = str(format_phone(telefone) or "")
	if not normalizado.startswith("+"):
		return None
	return "".join(c for c in normalizado if c.isdigit()) or None


def _data(valor) -> str:
	return frappe.format_value(valor, {"fieldtype": "Date"}) if valor else ""


def _anos_completos(nascimento, referencia) -> int | None:
	if not nascimento:
		return None
	nascimento = getdate(nascimento)
	anos = referencia.year - nascimento.year
	if (referencia.month, referencia.day) < (nascimento.month, nascimento.day):
		anos -= 1
	return anos


def _duracao(inicio, fim) -> str:
	"""Tempo do período em anos e meses completos ("6 anos e 2 meses")."""
	if not inicio:
		return ""
	inicio, fim = getdate(inicio), getdate(fim)
	meses = (fim.year - inicio.year) * 12 + (fim.month - inicio.month)
	if fim.day < inicio.day:
		meses -= 1
	if meses < 1:
		return "menos de 1 mês"
	anos, meses = divmod(meses, 12)
	partes = []
	if anos:
		partes.append("1 ano" if anos == 1 else f"{anos} anos")
	if meses:
		partes.append("1 mês" if meses == 1 else f"{meses} meses")
	return " e ".join(partes)


def _aviso_de_validade(status, validade, hoje) -> tuple[str, str]:
	"""Texto curto ao lado da validade e o tom dele (`ok`, `warn`, `danger` ou vazio)."""
	if not validade:
		return "", ""
	dias = (getdate(validade) - hoje).days
	if dias < 0:
		passados = -dias
		return ("venceu ontem" if passados == 1 else f"venceu há {passados} dias"), "danger"
	if (status or "").strip().lower() in {"válido", "valido"} and dias <= DIAS_AVISO_VALIDADE:
		if dias == 0:
			return "vence hoje", "warn"
		return ("vence amanhã" if dias == 1 else f"vence em {dias} dias"), "warn"
	if (status or "").strip().lower() in {"válido", "valido"}:
		return "em dia", "ok"
	return "", ""


def _tom_do_status(status) -> str:
	status = (status or "").strip().lower()
	if status in {"válido", "valido"}:
		return "ok"
	if status == "vencido":
		return "danger"
	return "neutro"


def _iniciais(nome: str) -> str:
	partes = [p for p in (nome or "").split() if p[:1].isalpha()]
	if not partes:
		return "?"
	if len(partes) == 1:
		return partes[0][:2].upper()
	return (partes[0][0] + partes[-1][0]).upper()


#: Quem pode abrir a página de detalhes do responsável a partir da ficha do jovem. É a
#: mesma lista de `/associados/responsavel` em `PAGE_ROLES` — a página confere de novo, mas
#: mostrar um botão que leva a "acesso negado" seria pior que não mostrar.
ROLES_QUE_VEEM_RESPONSAVEIS = ("Gestor de Associados", "Visualizador Associados", "Gestor de Adultos")


def _pode_ver_responsaveis(user_roles: set) -> bool:
	return bool(user_roles.intersection(ROLES_QUE_VEEM_RESPONSAVEIS)) or "System Manager" in user_roles


def _responsaveis_vinculados(associado_name: str) -> list[dict]:
	"""Responsáveis legais do jovem, com a rota da ficha de cada um.

	Quem também é associado vai direto para a ficha completa; quem não é, para a página de
	detalhes do responsável. O redirect de lá cobre o caso de a ponte ser criada depois.
	"""
	vinculos = frappe.get_all(
		"Responsavel Vinculo",
		filters={"beneficiario_associado": associado_name},
		fields=["responsavel", "é_guardiao_legal", "primeiro_responsavel"],
		order_by="primeiro_responsavel desc, creation asc",
	)

	pessoas = []
	for vinculo in vinculos:
		if not vinculo.responsavel:
			continue

		nome = frappe.db.get_value("Responsavel", vinculo.responsavel, "nome_completo")
		associado = associado_do_responsavel(vinculo.responsavel)
		destino = (
			f"/associados/detalhe?name={quote(associado)}"
			if associado
			else f"/associados/responsavel?name={quote(vinculo.responsavel)}"
		)
		primeiro = bool(vinculo.get("primeiro_responsavel"))
		guardiao = bool(vinculo.get("é_guardiao_legal"))
		# Papel em texto cinza, não em selo: é dado descritivo, não estado.
		papel = [
			rotulo
			for rotulo, ligado in (
				("1º responsável", primeiro),
				("Guardião legal", guardiao),
				("Também é associado", bool(associado)),
			)
			if ligado
		]
		pessoas.append(
			{
				"nome": nome or vinculo.responsavel,
				"iniciais": _iniciais(nome or ""),
				"papel": " · ".join(papel),
				"url": destino,
				"e_associado": bool(associado),
				"guardiao_legal": guardiao,
				"primeiro": primeiro,
			}
		)

	return pessoas
