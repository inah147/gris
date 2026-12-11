# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Calendário único: edição direta no oficial, sempre com prévia antes de gravar.

A tela chama `salvar_atividade`/`excluir_atividade` duas vezes com os mesmos dados: com
``previa=1`` (mostra o plano, não grava) e, depois da confirmação, com ``previa=0``.
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, today

from gris.api.calendario import atividades
from gris.api.calendario.exportar import montar_linhas, nome_do_arquivo, rotulo_do_periodo

VISUALIZADOR = "zz-teste-calendario-visualizador@example.com"
EDITOR = "zz-teste-calendario-editor@example.com"
DIA = str(add_days(getdate(today()), 200))


def _usuario(email: str, papeis: tuple[str, ...]) -> str:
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


def _dados(**campos) -> dict:
	base = {
		"tipo": "atv",
		"titulo": "ZZ Acampamento de teste",
		"ini": DIA,
		"fim": DIA,
		"dia_inteiro": 0,
		"hi": "09:00",
		"hf": "12:00",
		"local": "Sede",
		"nivel": "Local",
		"todo_o_grupo": 0,
		"secoes": [{"secao": "ZZ Alcateia"}, {"secao": "ZZ Tropa", "visita": 1}, {"secao": "ZZ Clã"}],
	}
	base.update(campos)
	return base


class TestCalendarioAtividades(FrappeTestCase):
	def setUp(self):
		patcher = patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario")
		self.addCleanup(patcher.stop)
		self.notificar = patcher.start()
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _contar(self) -> int:
		return frappe.db.count("Calendario", {"atividade": ["like", "ZZ %"]})

	def _criar(self, **campos) -> dict:
		return atividades.salvar_atividade(_dados(**campos), previa=0)["atividade"]

	# ---------------------------------------------------------------- prévia

	def test_previa_nao_grava(self):
		resposta = atividades.salvar_atividade(_dados(), previa=1)

		self.assertEqual(self._contar(), 0)
		self.assertEqual(resposta["plano"]["acao"], "criar")
		self.assertEqual(resposta["plano"]["secoes_incluidas"], ["ZZ Alcateia", "ZZ Tropa", "ZZ Clã"])
		self.assertEqual(resposta["plano"]["visitas_incluidas"], ["ZZ Tropa"])
		self.notificar.assert_not_called()

	def test_previa_com_dado_invalido_recusa_sem_gravar(self):
		with self.assertRaises(frappe.ValidationError):
			atividades.salvar_atividade(_dados(secoes=[]), previa=1)
		with self.assertRaises(frappe.ValidationError):
			atividades.salvar_atividade(_dados(titulo="  "), previa=1)
		self.assertEqual(self._contar(), 0)

	# ---------------------------------------------------------------- criar e alterar

	def test_criar_com_tres_secoes_gera_um_documento(self):
		criada = self._criar()

		doc = frappe.get_doc("Calendario", criada["name"])
		self.assertEqual(self._contar(), 1)
		self.assertEqual([s.secao for s in doc.secoes], ["ZZ Alcateia", "ZZ Tropa", "ZZ Clã"])
		self.assertEqual(str(doc.inicio), f"{DIA} 09:00:00")
		self.notificar.assert_called_once()

	def test_dia_inteiro_ocupa_o_dia_todo(self):
		criada = self._criar(dia_inteiro=1)

		doc = frappe.get_doc("Calendario", criada["name"])
		self.assertEqual((str(doc.inicio), str(doc.termino)), (f"{DIA} 00:00:00", f"{DIA} 23:59:59"))
		self.assertIsNone(criada["hi"])

	def test_nivel_distrital_e_atividade_para_adultos(self):
		criada = self._criar(nivel="Distrital", publico="Adultos")

		doc = frappe.get_doc("Calendario", criada["name"])
		self.assertEqual((doc.nivel, doc.publico), ("Distrital", "Adultos"))
		self.assertEqual((criada["nivel"], criada["publico"]), ("Distrital", "Adultos"))

	def test_publico_padrao_e_jovens_e_valor_estranho_vira_jovens(self):
		self.assertEqual(self._criar()["publico"], "Jovens")
		self.assertEqual(self._criar(titulo="ZZ Outra", publico="Crianças")["publico"], "Jovens")

	def test_publico_ausente_mantem_o_gravado_e_so_atividade_tem_publico(self):
		criada = self._criar(publico="Adultos")
		dados = _dados(name=criada["name"], local="Outro lugar")
		dados.pop("publico", None)

		alterada = atividades.salvar_atividade(dados, previa=0)["atividade"]
		self.assertEqual(alterada["publico"], "Adultos")

		sem = atividades.salvar_atividade(
			_dados(name=criada["name"], tipo="sem", publico="Adultos"), previa=0
		)["atividade"]
		self.assertEqual(sem["publico"], "Jovens")

	def test_previa_mostra_mudanca_de_publico_sem_avisar_metodos(self):
		criada = self._criar()

		plano = atividades.salvar_atividade(_dados(name=criada["name"], publico="Adultos"), previa=1)["plano"]

		self.assertEqual(
			[(m["rotulo"], m["antes"], m["depois"]) for m in plano["mudancas"]],
			[("Para quem", "Para jovens", "Para adultos")],
		)
		self.assertFalse(plano["avisa_metodos"])

	def test_alterar_inclui_e_remove_secoes_e_mantem_a_visita_de_quem_ficou(self):
		criada = self._criar()
		novos = _dados(
			name=criada["name"],
			hi="14:00",
			hf="18:00",
			secoes=[{"secao": "ZZ Tropa", "visita": 1}, {"secao": "ZZ Pioneiros"}],
		)

		previa = atividades.salvar_atividade(novos, previa=1, versao=criada["versao"])["plano"]
		self.assertEqual(previa["acao"], "alterar")
		self.assertEqual(previa["secoes_incluidas"], ["ZZ Pioneiros"])
		self.assertEqual(previa["secoes_removidas"], ["ZZ Alcateia", "ZZ Clã"])
		self.assertEqual([m["campo"] for m in previa["mudancas"]], ["quando"])
		self.assertEqual(len(frappe.get_doc("Calendario", criada["name"]).secoes), 3)

		atividades.salvar_atividade(novos, previa=0, versao=criada["versao"])

		doc = frappe.get_doc("Calendario", criada["name"])
		flags = {s.secao: s.permite_visita_novos_associados for s in doc.secoes}
		self.assertEqual(flags, {"ZZ Tropa": 1, "ZZ Pioneiros": 0})

	def test_alterar_sem_mudanca_e_recusado(self):
		criada = self._criar()
		iguais = _dados(name=criada["name"])

		self.assertTrue(atividades.salvar_atividade(iguais, previa=1, versao=criada["versao"])["sem_mudanca"])
		with self.assertRaises(frappe.ValidationError):
			atividades.salvar_atividade(iguais, previa=0, versao=criada["versao"])

	def test_versao_velha_e_recusada(self):
		criada = self._criar()
		frappe.db.set_value("Calendario", criada["name"], "local", "Outro lugar")

		with self.assertRaises(frappe.TimestampMismatchError):
			atividades.salvar_atividade(
				_dados(name=criada["name"], local="Sede nova"), previa=1, versao=criada["versao"]
			)
		with self.assertRaises(frappe.TimestampMismatchError):
			atividades.excluir_atividade(criada["name"], previa=0, versao=criada["versao"])

	def test_abertura_geral_vale_para_o_grupo_todo(self):
		criada = self._criar(tipo="abr", titulo="")

		self.assertEqual(criada["todo_o_grupo"], 1)
		self.assertEqual(criada["secoes"], [])
		self.assertEqual(criada["titulo"], "Abertura Geral")

	# ---------------------------------------------------------------- excluir

	def test_excluir_com_previa_e_confirmacao(self):
		criada = self._criar()

		previa = atividades.excluir_atividade(criada["name"], previa=1, versao=criada["versao"])
		self.assertEqual(previa["plano"]["secoes"], ["ZZ Alcateia", "ZZ Tropa", "ZZ Clã"])
		self.assertTrue(frappe.db.exists("Calendario", criada["name"]))

		atividades.excluir_atividade(criada["name"], previa=0, versao=criada["versao"])
		self.assertFalse(frappe.db.exists("Calendario", criada["name"]))

	# ---------------------------------------------------------------- avisos

	def test_avisa_feriado_e_sem_atividade_da_mesma_secao(self):
		frappe.get_doc(
			{"doctype": "Feriados", "id": f"zz-{DIA}", "nome": "ZZ Feriado", "data": DIA, "tipo": "Municipal"}
		).insert(ignore_permissions=True)
		self._criar(
			tipo="sem", titulo="ZZ Recesso da tropa", secoes=[{"secao": "ZZ Tropa"}], local="", nivel=""
		)

		avisos = atividades.salvar_atividade(_dados(), previa=1)["plano"]["avisos"]

		tipos = {a["tipo"] for a in avisos}
		self.assertEqual(tipos, {"feriado", "sem_atividade"})
		self.assertIn("ZZ Tropa", next(a["texto"] for a in avisos if a["tipo"] == "sem_atividade"))

	# ---------------------------------------------------------------- permissões

	def test_visualizador_ve_mas_nao_altera(self):
		criada = self._criar()
		frappe.set_user(_usuario(VISUALIZADOR, ("Visualizador Calendario",)))

		dados = atividades.listar_atividades(getdate(DIA).year)
		self.assertFalse(dados["pode_editar"])
		self.assertIn(criada["name"], [a["name"] for a in dados["atividades"]])

		with self.assertRaises(frappe.PermissionError):
			atividades.salvar_atividade(_dados(), previa=1)
		with self.assertRaises(frappe.PermissionError):
			atividades.excluir_atividade(criada["name"], previa=1)

	def test_editor_do_calendario_pode_editar(self):
		frappe.set_user(_usuario(EDITOR, ("Editor Calendario",)))

		self.assertTrue(atividades.pode_editar())
		self.assertTrue(self._criar()["name"])

	def test_quem_nao_tem_papel_nao_ve(self):
		frappe.set_user(_usuario(VISUALIZADOR, ()))

		with self.assertRaises(frappe.PermissionError):
			atividades.listar_atividades()

	# ---------------------------------------------------------------- PDF

	def test_pdf_respeita_periodo_secoes_e_busca(self):
		self._criar(titulo="ZZ Acampamento de teste")
		self._criar(titulo="ZZ Reunião da diretoria", secoes=[{"secao": "ZZ Diretoria"}])

		so_tropa = montar_linhas(DIA, DIA, ["ZZ Tropa"], None)
		self.assertEqual([linha["atividade"] for linha in so_tropa], ["ZZ Acampamento de teste"])
		self.assertEqual(so_tropa[0]["sections"], ["ZZ Tropa"])

		por_nome = montar_linhas(DIA, DIA, None, "reunião")
		self.assertEqual([linha["atividade"] for linha in por_nome], ["ZZ Reunião da diretoria"])

		self.assertEqual(montar_linhas(add_days(DIA, 1), add_days(DIA, 2), None, "ZZ"), [])

	def test_nome_do_arquivo_segue_o_periodo(self):
		self.assertEqual(rotulo_do_periodo("2026-12-01", "2026-12-31"), "dezembro de 2026")
		self.assertEqual(nome_do_arquivo("2026-12-01", "2026-12-31"), "calendario-dezembro-2026.pdf")
		self.assertEqual(nome_do_arquivo("2027-03-01", "2027-03-31"), "calendario-marco-2027.pdf")


class TestMigracaoUmaAtividadePorDocumento(FrappeTestCase):
	"""O patch junta as linhas antigas (uma por seção) num documento por atividade."""

	def tearDown(self):
		frappe.db.rollback()

	def _linha_antiga(self, nome, secao, **campos):
		valores = {
			"name": nome,
			"id": nome,
			"atividade": "ZZ Acampamento antigo",
			"inicio": f"{DIA} 08:00:00",
			"termino": f"{DIA} 12:00:00",
			"secao": secao,
			"sem_atividade": 0,
			"abertura_geral": 0,
			"permite_visita_novos_associados": 0,
			"todo_o_grupo": 0,
		}
		valores.update(campos)
		colunas = ", ".join(f"`{c}`" for c in valores)
		marcas = ", ".join(["%s"] * len(valores))
		frappe.db.sql(
			f"INSERT INTO `tabCalendario` ({colunas}, creation, modified) VALUES ({marcas}, NOW(), NOW())",
			tuple(valores.values()),
		)

	def test_junta_as_secoes_e_mantem_a_visita_por_secao(self):
		if not frappe.db.has_column("Calendario", "secao"):
			self.skipTest("Coluna antiga `secao` já não existe neste banco.")
		from gris.patches import calendario_uma_atividade_por_documento as patch_migracao

		self._linha_antiga("zz-mig-1", "ZZ Alcateia")
		self._linha_antiga("zz-mig-2", "ZZ Tropa", permite_visita_novos_associados=1)
		self._linha_antiga("zz-mig-3", "", atividade="ZZ Recesso antigo", sem_atividade=1)

		with patch("frappe.db.commit"), patch("builtins.print"):
			patch_migracao.execute()

		self.assertFalse(frappe.db.exists("Calendario", "zz-mig-2"))
		doc = frappe.get_doc("Calendario", "zz-mig-1")
		self.assertEqual(
			{s.secao: s.permite_visita_novos_associados for s in doc.secoes},
			{"ZZ Alcateia": 0, "ZZ Tropa": 1},
		)
		self.assertEqual(frappe.db.get_value("Calendario", "zz-mig-3", "todo_o_grupo"), 1)


class TestCalendarioBuscaEVisitaDoGrupo(FrappeTestCase):
	def setUp(self):
		patcher = patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario")
		self.addCleanup(patcher.stop)
		patcher.start()
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_busca_acha_atividade_de_qualquer_mes(self):
		longe = str(add_days(getdate(today()), 400))
		antiga = str(add_days(getdate(today()), -400))
		atividades.salvar_atividade(_dados(titulo="ZZ Jamboree distante", ini=longe, fim=longe), previa=0)
		atividades.salvar_atividade(_dados(titulo="ZZ Jamboree antigo", ini=antiga, fim=antiga), previa=0)

		achadas = [a["titulo"] for a in atividades.buscar_atividades("jamboree")]

		self.assertEqual(achadas, ["ZZ Jamboree distante", "ZZ Jamboree antigo"])
		self.assertEqual(atividades.buscar_atividades("z"), [])

	def test_grupo_todo_pode_receber_novas_familias(self):
		dados = _dados(titulo="ZZ Acampamento do grupo", todo_o_grupo=1, secoes=[], todo_visita=1)

		plano = atividades.salvar_atividade(dados, previa=1)["plano"]
		self.assertEqual(plano["visitas_incluidas"], ["Todo o grupo"])

		criada = atividades.salvar_atividade(dados, previa=0)["atividade"]
		self.assertEqual(criada["todo_visita"], 1)
		self.assertEqual(frappe.db.get_value("Calendario", criada["name"], "todo_grupo_recebe_visita"), 1)

	def test_visita_do_grupo_todo_some_fora_de_atividade_comum(self):
		sem = atividades.salvar_atividade(
			_dados(tipo="sem", titulo="ZZ Recesso", todo_o_grupo=1, secoes=[], todo_visita=1), previa=0
		)["atividade"]
		abertura = atividades.salvar_atividade(
			_dados(tipo="abr", titulo="", todo_o_grupo=1, secoes=[], todo_visita=1), previa=0
		)["atividade"]

		self.assertEqual(sem["todo_visita"], 0)
		self.assertEqual(abertura["todo_visita"], 0)


PLACE_ID = "ChIJ-teste-0123456789"
ENDERECO = {
	"texto": "Estrada do Exemplo, km 12 - Campo Largo - PR",
	"cidade": "Campo Largo",
	"uf": "pr",
	"place_id": PLACE_ID,
	"lat": -25.4,
	"lng": -49.5,
}


def _associado(nome: str, categoria: str = "Escotista", status: str = "Ativo") -> str:
	doc = frappe.get_doc(
		{
			"doctype": "Associado",
			"nome_completo": nome,
			"cpf": frappe.generate_hash(length=32),
			"data_de_nascimento": "1990-01-01",
			"categoria": categoria,
			"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
		}
	).insert(ignore_permissions=True)
	# O status sai do histórico no save: o inativo é gravado direto.
	frappe.db.set_value("Associado", doc.name, "status_no_grupo", status, update_modified=False)
	return doc.name


class TestCalendarioAtividadesEndereco(FrappeTestCase):
	"""Endereço, coordenação e "o que a atividade usa" no formulário do /calendario."""

	def setUp(self):
		for alvo in (
			"gris.api.calendario_notificacoes.notificar_alteracao_calendario",
			"gris.api.atividades.mapas.enfileirar_rota_da_sede",
		):
			patcher = patch(alvo)
			self.addCleanup(patcher.stop)
			patcher.start()
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_criar_com_endereco_do_google_e_coordenacao(self):
		marina = _associado("Marina Exemplo Teste")

		criada = atividades.salvar_atividade(
			_dados(endereco=ENDERECO, coordenadores=[marina], ponto_de_encontro="Sede, 7h30"), previa=0
		)["atividade"]

		doc = frappe.get_doc("Calendario", criada["name"])
		self.assertEqual((doc.place_id, doc.cidade, doc.uf), (PLACE_ID, "Campo Largo", "PR"))
		self.assertAlmostEqual(doc.latitude, -25.4)
		self.assertEqual([c.associado for c in doc.coordenadores], [marina])
		self.assertEqual(criada["coordenadores"][0]["nome"], "Marina Exemplo Teste")
		self.assertEqual(criada["endereco"]["place_id"], PLACE_ID)
		self.assertIn("query_place_id", criada["links"]["google_maps"])
		self.assertEqual((criada["tem_participantes"], criada["tem_cobranca"]), (1, 0))

	def test_place_id_longo_de_endereco_nao_trunca(self):
		# Place ID de endereço (não de estabelecimento) codifica o endereço e passa de 200 caracteres.
		longo = "Ek" + "ZSLiBSaW8gR3JhbmRlIGRvIFN1bCAtIFZpbGEgQm9hIFZpc3RhLCBCYXJ1ZXJp" * 4 + "-_x"
		self.assertGreater(len(longo), 200)

		criada = atividades.salvar_atividade(_dados(endereco={**ENDERECO, "place_id": longo}), previa=0)[
			"atividade"
		]

		self.assertEqual(frappe.db.get_value("Calendario", criada["name"], "place_id"), longo)

	def test_endereco_digitado_fica_so_como_texto(self):
		criada = atividades.salvar_atividade(
			_dados(endereco={"texto": "Parque Exemplo, portaria", "place_id": "", "lat": None}), previa=0
		)["atividade"]

		self.assertIsNone(criada["endereco"]["lat"])
		self.assertEqual(criada["endereco"]["texto"], "Parque Exemplo, portaria")
		self.assertIn("waze.com/ul?q=", criada["links"]["waze"])

	def test_previa_mostra_endereco_coordenacao_e_cobranca(self):
		marina = _associado("Marina Exemplo Teste")
		criada = atividades.salvar_atividade(_dados(), previa=0)["atividade"]

		plano = atividades.salvar_atividade(
			_dados(name=criada["name"], endereco=ENDERECO, coordenadores=[marina], tem_cobranca=1),
			previa=1,
			versao=criada["versao"],
		)["plano"]

		mudancas = {m["campo"]: (m["antes"], m["depois"]) for m in plano["mudancas"]}
		self.assertEqual(mudancas["endereco"], ("—", ENDERECO["texto"]))
		self.assertEqual(mudancas["coordenadores"], ("—", "Marina Exemplo Teste"))
		self.assertEqual(mudancas["tem_cobranca"], ("desligada", "ligada"))
		self.assertNotIn("tem_participantes", mudancas)

	def test_escolher_no_google_o_mesmo_texto_poe_no_mapa(self):
		# Endereço gravado só como texto; depois a pessoa escolhe a sugestão que dá o mesmo texto.
		texto = {**ENDERECO, "place_id": "", "lat": None, "lng": None}
		criada = atividades.salvar_atividade(_dados(endereco=texto), previa=0)["atividade"]
		self.assertIsNone(criada["endereco"]["lat"])

		plano = atividades.salvar_atividade(
			_dados(name=criada["name"], endereco=ENDERECO), previa=1, versao=criada["versao"]
		)
		self.assertFalse(plano["sem_mudanca"])
		mudancas = {m["campo"]: (m["antes"], m["depois"]) for m in plano["plano"]["mudancas"]}
		self.assertEqual(mudancas, {"no_mapa": ("não, só o texto", "sim")})
		self.assertFalse(plano["plano"]["avisa_metodos"])

		salva = atividades.salvar_atividade(
			_dados(name=criada["name"], endereco=ENDERECO), previa=0, versao=criada["versao"]
		)["atividade"]
		self.assertEqual(salva["endereco"]["place_id"], PLACE_ID)
		self.assertAlmostEqual(salva["endereco"]["lat"], -25.4)

	def test_cobranca_sem_lista_e_recusada_na_previa(self):
		with self.assertRaises(frappe.ValidationError):
			atividades.salvar_atividade(_dados(tem_participantes=0, tem_cobranca=1), previa=1)

	def test_coordenacao_so_de_adulto_ativo(self):
		jovem = _associado("Jovem Exemplo Teste", categoria="Beneficiário")
		inativo = _associado("Inativo Exemplo Teste", status="Inativo")

		for nome in (jovem, inativo, "nao-existe"):
			with self.assertRaises(frappe.ValidationError):
				atividades.salvar_atividade(_dados(coordenadores=[nome]), previa=1)

	def test_coordenador_que_ja_estava_continua_mesmo_inativo(self):
		marina = _associado("Marina Exemplo Teste")
		criada = atividades.salvar_atividade(_dados(coordenadores=[marina]), previa=0)["atividade"]
		frappe.db.set_value("Associado", marina, "status_no_grupo", "Inativo")
		versao = frappe.db.get_value("Calendario", criada["name"], "modified")

		atividades.salvar_atividade(
			_dados(name=criada["name"], coordenadores=[marina], local="Outro"), previa=0, versao=str(versao)
		)

		self.assertEqual(frappe.get_doc("Calendario", criada["name"]).coordenadores[0].associado, marina)

	def test_sem_atividade_limpa_endereco_e_coordenacao(self):
		marina = _associado("Marina Exemplo Teste")

		criada = atividades.salvar_atividade(
			_dados(tipo="sem", titulo="ZZ Recesso", endereco=ENDERECO, coordenadores=[marina]), previa=0
		)["atividade"]

		self.assertEqual(criada["endereco"]["texto"], "")
		self.assertEqual(criada["coordenadores"], [])
		self.assertEqual(criada["tem_participantes"], 0)

	def test_ano_traz_endereco_e_coordenacao_sem_chave_de_servidor(self):
		marina = _associado("Marina Exemplo Teste")
		criada = atividades.salvar_atividade(_dados(endereco=ENDERECO, coordenadores=[marina]), previa=0)[
			"atividade"
		]

		dados = atividades.dados_do_ano(int(DIA[:4]))

		minha = next(a for a in dados["atividades"] if a["name"] == criada["name"])
		self.assertEqual(minha["coordenadores"][0]["associado"], marina)
		self.assertEqual(minha["endereco"]["cidade"], "Campo Largo")
		self.assertNotIn("mapas", dados)

	def test_formulario_do_calendario_nao_apaga_os_campos_da_pagina(self):
		marina = _associado("Marina Exemplo Teste")
		criada = atividades.salvar_atividade(
			_dados(endereco=ENDERECO, coordenadores=[marina], descricao="Levar lanterna", tem_cobranca=1),
			previa=0,
		)["atividade"]

		# O formulário do /calendario não manda os campos da página.
		plano = atividades.salvar_atividade(
			_dados(name=criada["name"], local="Outro lugar"), previa=0, versao=criada["versao"]
		)["plano"]

		doc = frappe.get_doc("Calendario", criada["name"])
		self.assertEqual([m["campo"] for m in plano["mudancas"]], ["local"])
		self.assertEqual((doc.place_id, doc.descricao, doc.tem_cobranca), (PLACE_ID, "Levar lanterna", 1))
		self.assertEqual([c.associado for c in doc.coordenadores], [marina])

	def test_abertura_que_vira_atividade_ganha_lista(self):
		criada = atividades.salvar_atividade(
			_dados(tipo="abr", titulo="", todo_o_grupo=1, secoes=[]), previa=0
		)["atividade"]
		self.assertEqual(criada["tem_participantes"], 0)

		virou = atividades.salvar_atividade(
			_dados(name=criada["name"], titulo="ZZ Acampamento"), previa=0, versao=criada["versao"]
		)["atividade"]

		self.assertEqual((virou["tem_participantes"], virou["tem_cobranca"]), (1, 0))

	def test_so_descricao_nao_avisa_metodos_mas_endereco_avisa(self):
		criada = atividades.salvar_atividade(_dados(), previa=0)["atividade"]

		descricao = atividades.salvar_atividade(
			_dados(name=criada["name"], descricao="Levar lanterna"), previa=1, versao=criada["versao"]
		)["plano"]
		endereco = atividades.salvar_atividade(
			_dados(name=criada["name"], endereco=ENDERECO), previa=1, versao=criada["versao"]
		)["plano"]

		self.assertFalse(descricao["avisa_metodos"])
		self.assertTrue(endereco["avisa_metodos"])
