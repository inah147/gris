# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Participantes da atividade e página: regras puras, endpoints e consultas agregadas."""

import random
from unittest import TestCase
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api.atividades import pagina, participantes
from gris.api.calendario import atividades as cal_atividades

DOMINIO = "example.com"
COORDENADORA = f"zz-part-coordenadora@{DOMINIO}"
VISUALIZADOR = f"zz-part-visualizador@{DOMINIO}"
FINANCEIRO = f"zz-part-financeiro@{DOMINIO}"
SEM_PAPEL = f"zz-part-sem-papel@{DOMINIO}"
SECAO = "ZZ Tropa Teste"


def _associado(nome, **campos):
	return {
		"name": nome,
		"nome_completo": nome.title(),
		"secao": SECAO,
		"categoria": "Beneficiário",
		"status_no_grupo": "Ativo",
		"data_de_nascimento": "2014-05-01",
		"telefone": "",
		**campos,
	}


class TestParticipantesEsperados(TestCase):
	"""Funções puras: nada de banco."""

	def test_secao_comparada_sem_acento_e_sem_caixa(self):
		esperados = participantes.participantes_esperados(
			["Tropa Sênior"],
			[_associado("a1", secao="tropa senior"), _associado("a2", secao="Clã Pioneiro")],
			config={"data_inicio": "2027-03-13"},
		)

		self.assertEqual([e["pessoa"] for e in esperados], ["a1"])
		self.assertEqual(esperados[0]["categoria"], "Beneficiário")

	def test_diretoria_sao_os_dirigentes(self):
		esperados = participantes.participantes_esperados(
			["Diretoria"],
			[
				_associado("dir", secao="", categoria="Dirigente", data_de_nascimento="1980-01-01"),
				_associado("esc", secao="Alcateia", categoria="Escotista", data_de_nascimento="1990-01-01"),
			],
			config={"data_inicio": "2027-03-13"},
		)

		self.assertEqual(
			[(e["pessoa"], e["secao"], e["categoria"]) for e in esperados],
			[("dir", "Diretoria", "Escotista")],
		)

	def test_beneficiario_inativo_fica_fora(self):
		esperados = participantes.participantes_esperados(
			[SECAO],
			[_associado("ativo"), _associado("inativo", status_no_grupo="Inativo")],
			config={"data_inicio": "2027-03-13"},
		)

		self.assertEqual([e["pessoa"] for e in esperados], ["ativo"])

	def test_adulto_e_quem_nao_e_beneficiario_qualquer_que_seja_a_idade(self):
		pioneiro = _associado("pio", data_de_nascimento="2005-01-01")  # 22 anos em 2027
		escotista = _associado("esc", categoria="Escotista", data_de_nascimento="2010-06-01")  # 16
		sem_categoria = _associado("sem", categoria="", data_de_nascimento="2014-05-01")

		esperados = participantes.participantes_esperados(
			[SECAO], [pioneiro, escotista, sem_categoria], config={"data_inicio": "2027-03-13"}
		)

		self.assertEqual({e["pessoa"]: e["adulto"] for e in esperados}, {"pio": 0, "esc": 1, "sem": 1})

	def test_escotista_entra_como_escotista_e_adulto(self):
		esperados = participantes.participantes_esperados(
			[SECAO],
			[_associado("e", categoria="Escotista", data_de_nascimento="1990-01-01")],
			config={"data_inicio": "2027-03-13"},
		)

		self.assertEqual((esperados[0]["categoria"], esperados[0]["adulto"]), ("Escotista", 1))

	def test_todo_o_grupo_pega_quem_tem_secao_e_a_diretoria(self):
		esperados = participantes.participantes_esperados(
			[],
			[
				_associado("com-secao", secao="Alcateia"),
				_associado("sem-secao", secao="", categoria="Contribuinte"),
				_associado("dirigente", secao="", categoria="Dirigente"),
			],
			config={"data_inicio": "2027-03-13", "todo_o_grupo": 1},
		)

		self.assertEqual({e["pessoa"] for e in esperados}, {"com-secao", "dirigente"})

	def test_dirigente_da_secao_nao_entra_duas_vezes(self):
		esperados = participantes.participantes_esperados(
			[SECAO, "Diretoria"],
			[_associado("d", categoria="Dirigente", data_de_nascimento="1980-01-01")],
			config={"data_inicio": "2027-03-13"},
		)

		self.assertEqual(len(esperados), 1)
		self.assertEqual(esperados[0]["secao"], SECAO)

	def test_responsaveis_participam_traz_o_primeiro_responsavel(self):
		vinculos = {
			"j": [
				{"responsavel": "r2", "nome": "Resp Dois", "telefone": "2", "primeiro_responsavel": 0},
				{"responsavel": "r1", "nome": "Resp Um", "telefone": "1", "primeiro_responsavel": 1},
			]
		}
		config = {"data_inicio": "2027-03-13", "responsaveis_participam": 1}

		esperados = participantes.participantes_esperados([SECAO], [_associado("j")], vinculos, config)

		self.assertEqual(
			[(e["tipo_pessoa"], e["pessoa"], e["categoria"]) for e in esperados],
			[("Associado", "j", "Beneficiário"), ("Responsavel", "r1", "Responsável")],
		)

	def test_irmaos_trazem_o_responsavel_uma_vez_e_jovem_removido_nao_traz(self):
		vinculos = {
			"a": [{"responsavel": "r1", "nome": "Resp Um", "telefone": "1", "primeiro_responsavel": 1}],
			"b": [{"responsavel": "r1", "nome": "Resp Um", "telefone": "1", "primeiro_responsavel": 1}],
			"c": [{"responsavel": "r3", "nome": "Resp Tres", "telefone": "3", "primeiro_responsavel": 1}],
		}
		jovens = [_associado("a"), _associado("b"), _associado("c")]

		todos = participantes.participantes_esperados(
			[SECAO], jovens, vinculos, {"responsaveis_participam": 1}
		)
		sem_c = participantes.participantes_esperados(
			[SECAO], jovens, vinculos, {"responsaveis_participam": 1, "removidos": ["c"]}
		)

		def responsaveis(lista):
			return [e["pessoa"] for e in lista if e["tipo_pessoa"] == "Responsavel"]

		self.assertEqual(responsaveis(todos), ["r1", "r3"])
		self.assertEqual(responsaveis(sem_c), ["r1"])

	def test_atividade_para_adultos_nao_traz_jovens_nem_responsaveis(self):
		vinculos = {"j": [{"responsavel": "r1", "nome": "Resp", "telefone": "1", "primeiro_responsavel": 1}]}
		config = {"data_inicio": "2027-03-13", "responsaveis_participam": 1, "so_adultos": 1}

		esperados = participantes.participantes_esperados(
			[SECAO, "Diretoria"],
			[
				_associado("j"),
				_associado("e", categoria="Escotista", data_de_nascimento="1990-01-01"),
				_associado("d", secao="", categoria="Dirigente", data_de_nascimento="1980-01-01"),
			],
			vinculos,
			config,
		)

		self.assertEqual([(e["pessoa"], e["adulto"]) for e in esperados], [("e", 1), ("d", 1)])

	def test_atividade_para_adultos_traz_todo_adulto_ativo_sem_olhar_secao(self):
		"""Em produção a maioria dos adultos não tem seção: a lista "Para adultos" saía vazia."""
		esperados = participantes.participantes_esperados(
			["Bagheera"],
			[
				_associado("jovem", secao="Bagheera"),
				_associado("contrib", secao="", categoria="Contribuinte", ramo="Não se aplica"),
				_associado("pais", secao="", categoria="Pais/Responsáveis"),
				_associado("esc", secao="Alcateia", categoria="Escotista", ramo="Lobinho"),
				_associado("dir", secao="", categoria="Dirigente"),
				_associado("inativo", secao="", categoria="Escotista", status_no_grupo="Inativo"),
			],
			config={"so_adultos": 1},
		)

		self.assertEqual(
			{e["pessoa"]: e["secao"] for e in esperados},
			{"contrib": "Adultos", "pais": "Adultos", "esc": "Alcateia", "dir": "Diretoria"},
		)
		self.assertTrue(all(e["adulto"] for e in esperados))

	def test_adulto_entra_pelo_ramo_da_secao(self):
		"""Escotista "Alcateia" (Lobinho) entra na atividade da "Bagheera", cujos jovens são lobinhos."""
		associados = [
			_associado("lobo1", secao="Bagheera", ramo="Lobinho"),
			_associado("lobo2", secao="Bagheera", ramo="Lobinho"),
			_associado("perdido", secao="Bagheera", ramo="Escoteiro"),
			_associado("esc", secao="Alcateia", categoria="Escotista", ramo="Lobinho"),
			_associado("sem-secao", secao="", categoria="Escotista", ramo="lobinho"),
			_associado("outro-ramo", secao="Tropa Sênior", categoria="Escotista", ramo="Sênior"),
			_associado("nao-se-aplica", secao="", categoria="Contribuinte", ramo="Não se aplica"),
			_associado("jovem-de-fora", secao="Alcateia", ramo="Lobinho"),
		]

		esperados = participantes.participantes_esperados(["Bagheera"], associados, config={})

		self.assertEqual(
			{e["pessoa"]: e["secao"] for e in esperados},
			{
				"lobo1": "Bagheera",
				"lobo2": "Bagheera",
				"perdido": "Bagheera",
				"esc": "Bagheera",
				"sem-secao": "Bagheera",
			},
		)
		self.assertEqual(
			participantes.contagem_por_secao(["Bagheera"], esperados), [{"secao": "Bagheera", "membros": 5}]
		)

	def test_ramo_da_secao_e_o_mais_comum_entre_os_jovens(self):
		ramos = participantes.ramos_das_secoes(
			[
				_associado("a", secao="Tropa Sênior Briante", ramo="Sênior"),
				_associado("b", secao="Tropa Sênior Briante", ramo="Sênior"),
				_associado("c", secao="Tropa Sênior Briante", ramo="Pioneiro"),
				_associado("d", secao="Anhanguera", ramo="Não se aplica"),
				_associado("e", secao="Anhanguera", categoria="Escotista", ramo="Escoteiro"),
			]
		)

		self.assertEqual(ramos, {"tropa senior briante": "senior"})

	def test_contagem_por_secao_vazia_na_atividade_para_adultos(self):
		self.assertEqual(participantes.contagem_por_secao(["Bagheera"], [], so_adultos=True), [])

	def test_segunda_geracao_nao_duplica_nem_desfaz_remocao(self):
		esperados = participantes.participantes_esperados(
			[SECAO], [_associado("a"), _associado("b"), _associado("c")], config={"data_inicio": "2027-03-13"}
		)
		existentes = [
			{"tipo_pessoa": "Associado", "pessoa": "a", "removido": 0},
			{"tipo_pessoa": "Associado", "pessoa": "b", "removido": 1},
		]

		self.assertEqual([n["pessoa"] for n in participantes.aplicar(existentes, esperados)], ["c"])

	def test_resumo_ignora_removidos(self):
		r = participantes.resumo(
			[
				{"adulto": 1, "removido": 0, "status_pagamento": "Não liberado"},
				{"adulto": 0, "removido": 0, "status_pagamento": "Não liberado"},
				{"adulto": 0, "removido": 1, "status_pagamento": "Cancelado"},
			]
		)

		self.assertEqual((r["total"], r["adultos"], r["jovens"], r["removidos"]), (2, 1, 1, 1))

	def test_contagem_por_secao_aponta_secao_sem_ninguem(self):
		esperados = participantes.participantes_esperados(
			[SECAO, "Tropa Que Nao Existe"], [_associado("a")], config={"data_inicio": "2027-03-13"}
		)

		self.assertEqual(
			participantes.contagem_por_secao([SECAO, "Tropa Que Nao Existe"], esperados),
			[{"secao": SECAO, "membros": 1}, {"secao": "Tropa Que Nao Existe", "membros": 0}],
		)


class TestRegistroAutoriza(TestCase):
	"""Registro ativo em todos os dias da atividade = autorizado a participar."""

	ULTIMO_DIA = "2027-03-15"
	HOJE = "2027-03-01"

	def situacao(self, validade, tipo="Associado"):
		return participantes.situacao_do_registro(tipo, validade, self.ULTIMO_DIA, self.HOJE)

	def test_validade_depois_do_ultimo_dia_cobre(self):
		r = self.situacao("2027-03-16")

		self.assertEqual((r["estado"], r["autorizado"]), ("cobre", True))
		self.assertEqual(r["texto"], "Válido até 16/03/2027")

	def test_validade_no_ultimo_dia_nao_cobre(self):
		# No dia da validade o registro já conta como vencido (regra da régua).
		r = self.situacao("2027-03-15")

		self.assertEqual((r["estado"], r["autorizado"]), ("vence_antes", False))

	def test_vence_no_meio_da_atividade_nao_autoriza(self):
		r = self.situacao("2027-03-14")

		self.assertEqual((r["estado"], r["autorizado"]), ("vence_antes", False))
		self.assertEqual(r["texto"], "Vence em 14/03/2027, antes do fim")

	def test_ja_vencido(self):
		r = self.situacao("2026-11-30")

		self.assertEqual((r["estado"], r["autorizado"]), ("vencido", False))
		self.assertEqual(r["texto"], "Vencido desde 30/11/2026")

	def test_sem_validade_nao_autoriza(self):
		r = self.situacao(None)

		self.assertEqual((r["estado"], r["autorizado"]), ("sem_validade", False))

	def test_responsavel_nao_tem_registro(self):
		r = self.situacao(None, tipo="Responsavel")

		self.assertEqual((r["estado"], r["autorizado"]), ("nao_se_aplica", True))

	def test_ultimo_dia_e_o_do_termino(self):
		self.assertEqual(
			str(participantes.ultimo_dia_da_atividade("2027-03-13 08:00:00", "2027-03-15 16:00:00")),
			"2027-03-15",
		)
		self.assertEqual(
			str(participantes.ultimo_dia_da_atividade("2027-03-13 08:00:00", None)), "2027-03-13"
		)

	def test_resumo_conta_nao_autorizados_sem_os_removidos(self):
		r = participantes.resumo(
			[
				{"adulto": 0, "autorizado": False},
				{"adulto": 1, "autorizado": True},
				{"adulto": 0, "autorizado": False, "removido": 1},
			]
		)

		self.assertEqual(r["nao_autorizados"], 1)


class TestRegrasDaPagina(TestCase):
	def test_abertura_geral_so_tem_dados_e_seguranca(self):
		self.assertEqual(pagina.abas_visiveis("abr", 1, 1, True, True), ["dados", "seguranca"])

	def test_sem_lista_nao_mostra_participantes_e_sem_cobranca_nao_mostra_pagamentos(self):
		self.assertEqual(pagina.abas_visiveis("atv", 0, 0, True, True), ["dados", "seguranca"])
		self.assertEqual(
			pagina.abas_visiveis("atv", 1, 0, True, True), ["dados", "participantes", "seguranca"]
		)
		self.assertEqual(
			pagina.abas_visiveis("atv", 1, 1, True, True),
			["dados", "participantes", "seguranca", "pagamentos"],
		)

	def test_visualizador_nao_ve_participantes_nem_pagamentos(self):
		self.assertEqual(pagina.abas_visiveis("atv", 1, 1, False, False), ["dados", "seguranca"])

	def test_oficios_so_em_atividade_e_para_quem_gere(self):
		self.assertEqual(
			pagina.abas_visiveis("atv", 1, 1, True, True, ve_oficios=True),
			["dados", "participantes", "seguranca", "oficios", "pagamentos"],
		)
		self.assertEqual(
			pagina.abas_visiveis("abr", 0, 0, True, True, ve_oficios=True), ["dados", "seguranca"]
		)
		self.assertNotIn("oficios", pagina.abas_visiveis("atv", 1, 1, True, True, ve_oficios=False))

	def test_sem_atividade_so_tem_dados(self):
		self.assertEqual(pagina.abas_visiveis("sem", 1, 1, True, True), ["dados"])

	def test_preparacao_lista_so_o_que_se_aplica(self):
		atividade = {"endereco": {"texto": "Rua X", "lat": None}}

		itens = pagina.preparacao(atividade, ["dados", "seguranca"], 0)

		self.assertEqual([i["chave"] for i in itens], ["endereco", "seguranca"])
		self.assertEqual(itens[0]["estado"], "parcial")

	def test_preparacao_conta_participantes(self):
		itens = pagina.preparacao({"endereco": {}}, ["dados", "participantes"], 34)

		self.assertEqual(itens[0]["estado"], "pendente")
		self.assertEqual((itens[1]["estado"], itens[1]["texto"]), ("ok", "34 na lista"))

	def test_whatsapp_da_coordenacao_so_com_numero_valido(self):
		self.assertEqual(pagina.numero_do_whatsapp("(11) 98765-4321"), "5511987654321")
		self.assertEqual(pagina.numero_do_whatsapp(""), "")
		self.assertEqual(pagina.numero_do_whatsapp("ramal 12"), "")

	def test_preparacao_avisa_quem_nao_esta_autorizado(self):
		itens = pagina.preparacao({"endereco": {}}, ["dados", "participantes"], 34, 2)

		self.assertEqual(
			(itens[1]["estado"], itens[1]["texto"]),
			("parcial", "34 na lista · 2 não autorizados (registro)"),
		)

	def test_endereco_da_preparacao_abre_so_o_endereco(self):
		itens = pagina.preparacao({"endereco": {}}, ["dados"], 0)

		self.assertEqual(itens[0]["acao"], "editar-endereco")

	def test_mapa_sem_chave_nao_monta_url(self):
		self.assertIsNone(pagina.mapa_embutido({"texto": "Rua X", "lat": -23.5, "lng": -46.6}, "", None))

	def test_mapa_com_sede_tem_modo_rota(self):
		mapa = pagina.mapa_embutido(
			{"texto": "Rua X", "lat": -23.5, "lng": -46.6, "place_id": ""}, "chave-navegador", (-23.4, -46.5)
		)

		self.assertIn("/place?", mapa["lugar"])
		self.assertIn("origin=-23.4%2C-46.5", mapa["rota"])

	def test_texto_da_rota(self):
		self.assertEqual(pagina.texto_da_rota({"km": 38.2, "min": 52}), "38 km · 52 min")
		self.assertEqual(pagina.texto_da_rota({"km": 4.25, "min": 70}), "4,2 km · 1h10")
		self.assertEqual(pagina.texto_da_rota(None), "")

	def test_texto_da_duracao(self):
		self.assertEqual(pagina.texto_da_duracao("2026-05-02", "2026-05-02"), "")
		self.assertEqual(pagina.texto_da_duracao("2026-05-02", "2026-05-03"), "2 dias · 1 noite fora")
		self.assertEqual(pagina.texto_da_duracao("2026-05-01", "2026-05-03"), "3 dias · 2 noites fora")
		self.assertEqual(pagina.texto_da_duracao("2026-05-02", None), "")


def _usuario(email: str, papeis: tuple[str, ...] = ()) -> str:
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "ZZ Teste", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	user.set("roles", [])
	for papel in papeis:
		user.append("roles", {"role": papel})
	user.save(ignore_permissions=True)
	return email


def _cpf() -> str:
	base = [random.randint(0, 9) for _ in range(9)]
	for _ in range(2):
		soma = sum(d * p for d, p in zip(base, range(len(base) + 1, 1, -1), strict=False))
		resto = (soma * 10) % 11
		base.append(0 if resto == 10 else resto)
	return "".join(map(str, base))


class TestParticipantesNoBanco(FrappeTestCase):
	def setUp(self):
		patcher = patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario")
		self.addCleanup(patcher.stop)
		patcher.start()
		frappe.set_user("Administrator")
		_usuario(COORDENADORA)
		_usuario(SEM_PAPEL)
		_usuario(VISUALIZADOR, ("Visualizador Calendario",))
		_usuario(FINANCEIRO, ("Gestor Financeiro",))

		self.coordenadora = self._associado("ZZ Coordenadora", "Escotista", "1985-01-01", secao="")
		frappe.db.set_value(
			"Associado", self.coordenadora, "id_escoteiros", COORDENADORA, update_modified=False
		)
		self.jovem = self._associado("ZZ Jovem Um", "Beneficiário", "2014-01-01")
		self.jovem2 = self._associado("ZZ Jovem Dois", "Beneficiário", "2013-06-01")
		self.chefe = self._associado("ZZ Chefe", "Escotista", "1990-01-01")
		self.inativo = self._associado("ZZ Jovem Inativo", "Beneficiário", "2014-01-01")
		frappe.db.set_value("Associado", self.inativo, "status_no_grupo", "Inativo")

		self.atividade = self._atividade(
			"ZZ Acampamento",
			secoes=[{"secao": SECAO}],
			coordenadores=[{"associado": self.coordenadora}],
		)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _associado(self, nome, categoria, nascimento, secao=SECAO) -> str:
		return (
			frappe.get_doc(
				{
					"doctype": "Associado",
					"nome_completo": nome,
					"cpf": frappe.generate_hash(length=32),
					"data_de_nascimento": nascimento,
					"categoria": categoria,
					"secao": secao,
					"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def _atividade(self, nome, **campos) -> str:
		return (
			frappe.get_doc(
				{
					"doctype": "Calendario",
					"atividade": nome,
					"inicio": "2027-03-13 08:00:00",
					"termino": "2027-03-14 18:00:00",
					"tem_participantes": 1,
					**campos,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def _lista(self, **filtros):
		return frappe.get_all(
			"Participante da Atividade",
			filters={"atividade": self.atividade, **filtros},
			fields=["pessoa", "categoria", "adulto", "origem", "removido"],
		)

	def test_previa_conta_sem_gravar_e_gerar_grava(self):
		frappe.set_user(COORDENADORA)

		previa = participantes.gerar_participantes(self.atividade, previa=1)
		self.assertEqual((previa["novos"], previa["jovens"], previa["adultos"]), (3, 2, 1))
		self.assertEqual(self._lista(), [])

		participantes.gerar_participantes(self.atividade, previa=0)
		pessoas = {p.pessoa: p for p in self._lista()}
		self.assertEqual(set(pessoas), {self.jovem, self.jovem2, self.chefe})
		self.assertEqual(pessoas[self.chefe].categoria, "Escotista")
		self.assertEqual(pessoas[self.jovem].origem, "Seção")

	def test_atividade_para_adultos_gera_todos_os_adultos_ativos(self):
		frappe.db.set_value("Calendario", self.atividade, "publico", "Adultos")
		adultos_ativos = frappe.db.count(
			"Associado", {"status_no_grupo": "Ativo", "categoria": ["!=", "Beneficiário"]}
		)
		frappe.set_user(COORDENADORA)

		previa = participantes.gerar_participantes(self.atividade, previa=1)
		self.assertEqual(
			(previa["novos"], previa["jovens"], previa["adultos"]), (adultos_ativos, 0, adultos_ativos)
		)
		self.assertEqual((previa["secoes"], previa["so_adultos"]), ([], 1))

		participantes.gerar_participantes(self.atividade, previa=0)
		pessoas = {p.pessoa for p in self._lista()}
		self.assertIn(self.chefe, pessoas)
		self.assertNotIn(self.jovem, pessoas)
		self.assertEqual(len(pessoas), adultos_ativos)

	def test_lista_de_atividades_nao_mostra_abertura_nem_sem_atividade(self):
		abertura = self._atividade("ZZ Abertura", abertura_geral=1, todo_o_grupo=1, tem_participantes=0)
		sem = self._atividade("ZZ Recesso", sem_atividade=1, secoes=[{"secao": SECAO}], tem_participantes=0)

		nomes = {a["name"] for a in pagina.atividades_abertas()["atividades"]}

		self.assertIn(self.atividade, nomes)
		self.assertNotIn(abertura, nomes)
		self.assertNotIn(sem, nomes)

	def test_gerar_de_novo_nao_duplica_nem_traz_removido(self):
		frappe.set_user(COORDENADORA)
		participantes.gerar_participantes(self.atividade, previa=0)
		nome_jovem = frappe.db.get_value(
			"Participante da Atividade", {"atividade": self.atividade, "pessoa": self.jovem}
		)
		participantes.remover_participante(nome_jovem, "Viagem da família")

		segunda = participantes.gerar_participantes(self.atividade, previa=0)

		self.assertEqual(segunda["novos"], 0)
		self.assertEqual(len(self._lista()), 3)
		self.assertEqual(len(self._lista(removido=1)), 1)

	def test_remover_exige_motivo_e_recusa_quem_pagou(self):
		participantes.gerar_participantes(self.atividade, previa=0)
		nome = frappe.db.get_value(
			"Participante da Atividade", {"atividade": self.atividade, "pessoa": self.jovem}
		)
		frappe.set_user(COORDENADORA)

		with self.assertRaises(frappe.ValidationError):
			participantes.remover_participante(nome, "  ")
		frappe.db.set_value("Participante da Atividade", nome, "status_pagamento", "Pago")
		with self.assertRaises(frappe.ValidationError):
			participantes.remover_participante(nome, "Desistiu")

	def test_remover_grava_quem_quando_e_motivo(self):
		participantes.gerar_participantes(self.atividade, previa=0)
		nome = frappe.db.get_value(
			"Participante da Atividade", {"atividade": self.atividade, "pessoa": self.jovem}
		)
		frappe.set_user(COORDENADORA)

		participantes.remover_participante(nome, "Desistiu")

		dados = frappe.db.get_value(
			"Participante da Atividade",
			nome,
			["removido", "motivo_remocao", "removido_por", "removido_em", "status_pagamento"],
			as_dict=True,
		)
		self.assertEqual(
			(dados.removido, dados.motivo_remocao, dados.removido_por), (1, "Desistiu", COORDENADORA)
		)
		self.assertIsNotNone(dados.removido_em)
		self.assertEqual(dados.status_pagamento, "Cancelado")

	def test_adicionar_responsavel_a_mao(self):
		responsavel = (
			frappe.get_doc({"doctype": "Responsavel", "nome_completo": "ZZ Resp Teste", "cpf": _cpf()})
			.insert(ignore_permissions=True)
			.name
		)
		frappe.set_user(COORDENADORA)

		r = participantes.adicionar_participante(self.atividade, "Responsavel", responsavel)

		linha = frappe.db.get_value(
			"Participante da Atividade",
			r["participante"],
			["tipo_pessoa", "categoria", "origem", "adulto"],
			as_dict=True,
		)
		self.assertEqual(
			(linha.tipo_pessoa, linha.categoria, linha.origem, linha.adulto),
			("Responsavel", "Responsável", "Manual", 1),
		)
		with self.assertRaises(frappe.ValidationError):
			participantes.adicionar_participante(self.atividade, "Responsavel", responsavel)

	def test_incluir_de_novo_reativa_a_linha(self):
		participantes.gerar_participantes(self.atividade, previa=0)
		nome = frappe.db.get_value(
			"Participante da Atividade", {"atividade": self.atividade, "pessoa": self.jovem}
		)
		participantes.remover_participante(nome, "Desistiu")

		r = participantes.adicionar_participante(self.atividade, "Associado", self.jovem)

		self.assertTrue(r["voltou"])
		self.assertEqual(r["participante"], nome)
		self.assertEqual(frappe.db.get_value("Participante da Atividade", nome, "removido"), 0)

	def test_adicionar_a_mao_segue_a_categoria_e_nao_a_idade(self):
		pioneiro = self._associado("ZZ Pioneiro Maior", "Beneficiário", "2005-01-01", secao="")
		escotista = self._associado("ZZ Escotista Novo", "Escotista", "2010-06-01", secao="")

		for pessoa in (pioneiro, escotista):
			participantes.adicionar_participante(self.atividade, "Associado", pessoa)
		linhas = {
			p.pessoa: (p.adulto, p.acompanha)
			for p in frappe.get_all(
				"Participante da Atividade",
				filters={"atividade": self.atividade},
				fields=["pessoa", "adulto", "acompanha"],
			)
		}

		self.assertEqual(linhas[pioneiro], (0, 0))
		self.assertEqual(linhas[escotista], (1, 1))
		busca = {
			p["pessoa"]: p["adulto"]
			for p in participantes.buscar_pessoas(self.atividade, "ZZ")
			if p["tipo_pessoa"] == "Associado"
		}
		self.assertEqual((busca[pioneiro], busca[escotista]), (0, 1))

	def test_patch_corrige_a_marca_pela_categoria(self):
		from gris.patches import participantes_adulto_pela_categoria

		participantes.gerar_participantes(self.atividade, previa=0)

		def linha(pessoa):
			return frappe.db.get_value(
				"Participante da Atividade",
				{"atividade": self.atividade, "pessoa": pessoa},
				["name", "adulto", "acompanha"],
				as_dict=True,
			)

		# Como a regra antiga gravava: o jovem "maior de idade" adulto, o chefe "menor".
		frappe.db.set_value(
			"Participante da Atividade", linha(self.jovem).name, {"adulto": 1, "acompanha": 1}
		)
		frappe.db.set_value(
			"Participante da Atividade", linha(self.chefe).name, {"adulto": 0, "acompanha": 0}
		)

		participantes_adulto_pela_categoria.execute()

		self.assertEqual((linha(self.jovem).adulto, linha(self.jovem).acompanha), (0, 0))
		self.assertEqual((linha(self.chefe).adulto, linha(self.chefe).acompanha), (1, 1))
		self.assertEqual(linha(self.jovem2).adulto, 0)

	def test_quem_nao_gere_nao_mexe_na_lista(self):
		for usuario in (SEM_PAPEL, VISUALIZADOR, FINANCEIRO):
			frappe.set_user(usuario)
			with self.assertRaises(frappe.PermissionError):
				participantes.gerar_participantes(self.atividade, previa=0)
			with self.assertRaises(frappe.PermissionError):
				participantes.adicionar_participante(self.atividade, "Associado", self.jovem)

	def test_visualizador_nao_lista_e_financeiro_so_com_cobranca(self):
		frappe.set_user(VISUALIZADOR)
		with self.assertRaises(frappe.PermissionError):
			participantes.listar_participantes(self.atividade)
		frappe.set_user(FINANCEIRO)
		with self.assertRaises(frappe.PermissionError):
			participantes.listar_participantes(self.atividade)

		frappe.set_user("Administrator")
		frappe.db.set_value("Calendario", self.atividade, "tem_cobranca", 1)
		frappe.set_user(FINANCEIRO)
		self.assertEqual(participantes.listar_participantes(self.atividade)["resumo"]["total"], 0)

	def test_coordenadora_de_outra_atividade_recebe_403(self):
		outra = self._atividade("ZZ Outra", secoes=[{"secao": SECAO}])
		frappe.set_user(COORDENADORA)

		with self.assertRaises(frappe.PermissionError):
			participantes.listar_participantes(outra)

	def test_marcar_acompanha_so_para_adulto(self):
		participantes.gerar_participantes(self.atividade, previa=0)
		chefe = frappe.db.get_value(
			"Participante da Atividade", {"atividade": self.atividade, "pessoa": self.chefe}
		)
		jovem = frappe.db.get_value(
			"Participante da Atividade", {"atividade": self.atividade, "pessoa": self.jovem}
		)
		frappe.set_user(COORDENADORA)

		self.assertEqual(participantes.marcar_acompanha(chefe, 0)["acompanha"], 0)
		with self.assertRaises(frappe.ValidationError):
			participantes.marcar_acompanha(jovem, 1)

	def test_lista_desligada_recusa_gerar(self):
		frappe.db.set_value("Calendario", self.atividade, "tem_participantes", 0)

		with self.assertRaises(frappe.ValidationError):
			participantes.gerar_participantes(self.atividade, previa=1)

	def test_excluir_a_atividade_leva_a_lista_junto(self):
		participantes.gerar_participantes(self.atividade, previa=0)

		frappe.delete_doc("Calendario", self.atividade, ignore_permissions=True)

		self.assertFalse(frappe.db.exists("Participante da Atividade", {"atividade": self.atividade}))

	def test_cobranca_nao_desliga_com_alguem_pago(self):
		frappe.db.set_value("Calendario", self.atividade, "tem_cobranca", 1)
		participantes.gerar_participantes(self.atividade, previa=0)
		frappe.db.set_value(
			"Participante da Atividade",
			{"atividade": self.atividade, "pessoa": self.jovem},
			"status_pagamento",
			"Pago",
		)
		doc = frappe.get_doc("Calendario", self.atividade)
		doc.tem_cobranca = 0

		with self.assertRaises(frappe.ValidationError):
			doc.save(ignore_permissions=True)

	def test_atividade_com_tres_secoes_aparece_uma_vez_na_lista(self):
		tres = self._atividade(
			"ZZ Tres Secoes",
			inicio="2099-01-10 08:00:00",
			termino="2099-01-10 18:00:00",
			secoes=[{"secao": SECAO}, {"secao": "ZZ Alcateia"}, {"secao": "ZZ Cla"}],
		)

		dados = pagina.atividades_abertas("Administrator")

		linhas = [a for a in dados["atividades"] if a["name"] == tres]
		self.assertEqual(len(linhas), 1)
		self.assertEqual([s["secao"] for s in linhas[0]["secoes"]], [SECAO, "ZZ Alcateia", "ZZ Cla"])

	def test_lista_do_coordenador_sem_papel_so_tem_as_dele(self):
		self._atividade(
			"ZZ Alheia", inicio="2099-01-10 08:00:00", termino="2099-01-10 18:00:00", todo_o_grupo=1
		)
		frappe.set_user(COORDENADORA)

		dados = pagina.atividades_abertas()

		self.assertEqual([a["name"] for a in dados["atividades"]], [self.atividade])
		self.assertTrue(dados["atividades"][0]["coordeno"])
		self.assertTrue(dados["coordena_alguma"])

	def test_lista_sem_consulta_por_atividade(self):
		def contar() -> int:
			original = frappe.db.sql
			chamadas = []

			def sql(*args, **kwargs):
				chamadas.append(args[0])
				return original(*args, **kwargs)

			with patch.object(frappe.db, "sql", side_effect=sql):
				pagina.atividades_abertas("Administrator")
			return len(chamadas)

		participantes.gerar_participantes(self.atividade, previa=0)
		contar()  # a primeira chamada ainda carrega a meta dos DocTypes
		antes = contar()
		for i in range(3):
			self._atividade(
				f"ZZ Mais {i}",
				inicio="2099-02-10 08:00:00",
				termino="2099-02-10 18:00:00",
				secoes=[{"secao": SECAO}],
			)

		contar()
		self.assertEqual(contar(), antes)

	def test_lista_diz_o_registro_e_quem_esta_autorizado(self):
		# Atividade de 13 a 14/03/2027: o registro precisa valer depois do dia 14.
		frappe.db.set_value("Associado", self.jovem, "validade_registro", "2027-06-30")
		frappe.db.set_value("Associado", self.jovem2, "validade_registro", "2027-03-14")
		frappe.db.set_value("Associado", self.chefe, "validade_registro", None)
		frappe.set_user(COORDENADORA)
		participantes.gerar_participantes(self.atividade, previa=0)

		lista = participantes.listar_participantes(self.atividade)

		por_pessoa = {p["pessoa"]: p for p in lista["participantes"]}
		self.assertEqual(lista["ultimo_dia"], "2027-03-14")
		self.assertEqual(
			(por_pessoa[self.jovem]["registro"]["estado"], por_pessoa[self.jovem]["autorizado"]),
			("cobre", True),
		)
		self.assertFalse(por_pessoa[self.jovem2]["autorizado"])
		self.assertEqual(por_pessoa[self.chefe]["registro"]["estado"], "sem_validade")
		self.assertEqual(lista["resumo"]["nao_autorizados"], 2)
		self.assertEqual(participantes.nao_autorizados(self.atividade, "2027-03-14"), 2)

		dados = pagina.contexto_da_atividade(self.atividade, "participantes")
		item = next(i for i in dados["preparacao"] if i["chave"] == "participantes")
		self.assertEqual(item["estado"], "parcial")

	def test_listar_le_a_validade_numa_consulta_so(self):
		frappe.set_user(COORDENADORA)
		participantes.gerar_participantes(self.atividade, previa=0)

		def contar() -> int:
			original = frappe.db.sql
			chamadas = []

			def sql(*args, **kwargs):
				chamadas.append(args[0])
				return original(*args, **kwargs)

			with patch.object(frappe.db, "sql", side_effect=sql):
				participantes.listar_participantes(self.atividade)
			return len(chamadas)

		contar()
		antes = contar()
		participantes.adicionar_participante(self.atividade, "Associado", self.coordenadora)
		self.assertEqual(contar(), antes)

	def test_contexto_da_pagina_para_o_visualizador(self):
		frappe.set_user(VISUALIZADOR)

		dados = pagina.contexto_da_atividade(self.atividade, "participantes")

		self.assertEqual([a["chave"] for a in dados["abas"]], ["dados", "seguranca"])
		self.assertEqual(dados["aba"], "dados")
		self.assertFalse(dados["pode_gerir"])
		self.assertEqual(dados["preparacao"], [])
		self.assertEqual(dados["atividade"]["coordenadores"][0]["telefone"], "")
		self.assertEqual(dados["atividade"]["coordenadores"][0]["whatsapp"], "")

	def test_contexto_diz_se_a_sede_esta_localizada(self):
		frappe.set_user(COORDENADORA)
		with patch("gris.api.atividades.pagina.origem_da_sede", return_value=None):
			self.assertFalse(pagina.contexto_da_atividade(self.atividade, "dados")["sede_localizada"])
		with patch("gris.api.atividades.pagina.origem_da_sede", return_value=(-23.5, -46.6)):
			self.assertTrue(pagina.contexto_da_atividade(self.atividade, "dados")["sede_localizada"])

	def test_contexto_da_pagina_para_a_coordenadora(self):
		frappe.set_user(COORDENADORA)

		dados = pagina.contexto_da_atividade(self.atividade, "participantes")

		self.assertEqual(dados["aba"], "participantes")
		self.assertTrue(dados["pode_gerir"])
		self.assertEqual(
			[i["chave"] for i in dados["preparacao"]],
			["endereco", "participantes", "seguranca", "oficios"],
		)


class TestCoordenadoraSalvaPelaPagina(FrappeTestCase):
	def setUp(self):
		patcher = patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario")
		self.addCleanup(patcher.stop)
		patcher.start()
		frappe.set_user("Administrator")
		_usuario(COORDENADORA)
		self.coordenadora = (
			frappe.get_doc(
				{
					"doctype": "Associado",
					"nome_completo": "ZZ Coordenadora Pagina",
					"cpf": frappe.generate_hash(length=32),
					"data_de_nascimento": "1985-01-01",
					"categoria": "Escotista",
					"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
		frappe.db.set_value(
			"Associado", self.coordenadora, "id_escoteiros", COORDENADORA, update_modified=False
		)
		self.doc = frappe.get_doc(
			{
				"doctype": "Calendario",
				"atividade": "ZZ Excursao",
				"inicio": "2027-04-10 08:00:00",
				"termino": "2027-04-10 18:00:00",
				"todo_o_grupo": 1,
				"coordenadores": [{"associado": self.coordenadora}],
			}
		).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_coordenadora_muda_os_dados_mas_nao_o_tipo_do_dia(self):
		frappe.set_user(COORDENADORA)
		# Campo ausente fica como estava; o tipo mandado é ignorado.
		dados = {
			"name": self.doc.name,
			"tipo": "abr",
			"titulo": "Outro nome",
			"descricao": "Levar lanche.",
			"ponto_de_encontro": "Sede, 7h",
			"coordenadores": [self.coordenadora],
		}

		r = cal_atividades.salvar_atividade(dados, previa=0, versao=str(self.doc.modified))

		frappe.set_user("Administrator")
		gravado = frappe.get_doc("Calendario", self.doc.name)
		self.assertEqual(gravado.atividade, "Outro nome")
		self.assertEqual(str(gravado.inicio), "2027-04-10 08:00:00")
		self.assertEqual((gravado.abertura_geral, gravado.sem_atividade), (0, 0))
		self.assertEqual((gravado.descricao, gravado.ponto_de_encontro), ("Levar lanche.", "Sede, 7h"))
		self.assertEqual(
			[m["campo"] for m in r["plano"]["mudancas"]], ["titulo", "ponto_de_encontro", "descricao"]
		)

	def test_quem_nao_coordena_nao_salva(self):
		_usuario(SEM_PAPEL)
		frappe.set_user(SEM_PAPEL)

		with self.assertRaises(frappe.PermissionError):
			cal_atividades.salvar_atividade({"name": self.doc.name, "descricao": "x"}, previa=1)
		with self.assertRaises(frappe.PermissionError):
			cal_atividades.salvar_atividade({"titulo": "Nova"}, previa=1)
