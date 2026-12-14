# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Ofícios da atividade (fase 5): regras puras, contagem, número sem corrida, permissões,
PDF e Google Docs com o cliente simulado."""

import json
import threading
import time
from typing import ClassVar
from unittest import TestCase
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api.atividades import oficios, pagina, participantes
from gris.api.google_workspace import oficio_drive

DOMINIO = "example.com"
COORDENADORA = f"zz-ofc-coordenadora@{DOMINIO}"
OUTRA_COORDENADORA = f"zz-ofc-outra@{DOMINIO}"
SEM_PAPEL = f"zz-ofc-sem-papel@{DOMINIO}"
SECAO = "ZZ Tropa Oficios"
TIMBRADO = "https://docs.google.com/document/d/1TimbradoABCDEFGHIJKLMNOP/edit"
PASTA = "1PastaDosOficiosABCDEFGHIJ"
CORPO = "**Ofício nº {numero}**\n\n{cidade_data}\n\nAo(À) Sr(a). {destinatario_nome}\n{destinatario_cargo} — {destinatario_orgao}\n\nVamos acampar em **{atividade}**, no {local}, {periodo}, com {qtd_criancas} crianças e {qtd_adultos} adultos ({qtd_total}).\n\n{texto_adicional}\n\nAtenciosamente,"


# ------------------------------------------------------------------ funções puras


class TestFormatos(TestCase):
	def test_periodo_por_extenso(self):
		self.assertEqual(oficios.periodo_por_extenso("2027-03-13", "2027-03-15"), "13 a 15 de março de 2027")
		self.assertEqual(oficios.periodo_por_extenso("2027-03-13", "2027-03-13"), "13 de março de 2027")
		self.assertEqual(
			oficios.periodo_por_extenso("2027-03-30", "2027-04-02"), "30 de março a 2 de abril de 2027"
		)
		self.assertEqual(
			oficios.periodo_por_extenso("2027-12-30", "2028-01-02"),
			"30 de dezembro de 2027 a 2 de janeiro de 2028",
		)

	def test_horario_e_lista(self):
		self.assertEqual(oficios.horario("2027-03-13 07:30:00"), "7h30")
		self.assertEqual(oficios.horario("2027-03-13 16:00:00"), "16h")
		self.assertEqual(oficios.juntar(["A"]), "A")
		self.assertEqual(oficios.juntar(["A", "B", "C"]), "A, B e C")

	def test_numero(self):
		self.assertEqual(oficios.formatar_numero(4, 2027), "004/2027")
		self.assertEqual(oficios.formatar_numero(1234, 2027), "1234/2027")


class TestMesclar(TestCase):
	AUTO: ClassVar[dict] = {"qtd_criancas": "26", "qtd_adultos": "8", "qtd_total": "34", "local": "Sítio"}

	def test_alterado_e_o_que_difere_do_automatico(self):
		valores, alterados = oficios.mesclar(self.AUTO, {"local": "Sítio", "qtd_adultos": "8"})
		self.assertEqual(alterados, [])
		valores, alterados = oficios.mesclar(self.AUTO, {"local": "  Sítio   Novo "})
		self.assertEqual(valores["local"], "Sítio Novo")
		self.assertEqual(alterados, ["local"])

	def test_total_acompanha_a_soma(self):
		valores, alterados = oficios.mesclar(self.AUTO, {"qtd_adultos": "9"})
		self.assertEqual(valores["qtd_total"], "35")
		self.assertEqual(alterados, ["qtd_adultos", "qtd_total"])

	def test_total_digitado_vale(self):
		valores, _alterados = oficios.mesclar(self.AUTO, {"qtd_adultos": "9", "qtd_total": "40"})
		self.assertEqual(valores["qtd_total"], "40")

	def test_quantidade_so_numeros(self):
		with self.assertRaises(frappe.ValidationError):
			oficios.mesclar(self.AUTO, {"qtd_adultos": "nove"})


class TestRenderizar(TestCase):
	def test_travessao_sem_cargo_some(self):
		texto = oficios.renderizar(
			"{destinatario_cargo} — {destinatario_orgao}", {"destinatario_orgao": "Prefeitura"}
		)
		self.assertEqual(texto, "Prefeitura")

	def test_valor_alterado_destacado_e_escapado(self):
		md = oficios.renderizar("Local: **{local}**", {"local": "<script>x</script>"}, destacar=["local"])
		html = oficios.markdown_para_html(md)
		self.assertIn('<strong><mark class="ofc-mudou">&lt;script&gt;x&lt;/script&gt;</mark></strong>', html)
		self.assertNotIn("<script>", html)

	def test_link_so_http(self):
		html = oficios.markdown_para_html("[a](javascript:alert(1)) e [b](https://exemplo.org)")
		self.assertNotIn("javascript", html)
		self.assertIn('<a href="https://exemplo.org">b</a>', html)

	def test_quebra_de_linha_e_lista(self):
		html = oficios.markdown_para_html("Ao Sr. Fulano\nSecretário\n\n- um\n- dois")
		self.assertIn("<p>Ao Sr. Fulano<br>Secretário</p>", html)
		self.assertIn("<ul><li>um</li>", html.replace("\n", ""))

	def test_documento_leva_a_assinatura(self):
		md = oficios.markdown_do_documento(
			"Texto.", {"assinante_nome": "Diretora | Exemplo", "assinante_cargo": "Diretor(a) Presidente"}
		)
		self.assertTrue(md.endswith("@@assinaturas: Diretora / Exemplo|Diretor(a) Presidente"))

	def test_variaveis_desconhecidas(self):
		self.assertEqual(oficios.variaveis_desconhecidas("{atividade} {inventada} {local}"), ["inventada"])
		with self.assertRaises(frappe.ValidationError):
			oficios.validar_corpo("Olá {{ frappe.session.user }}")


class TestPreparacao(TestCase):
	def test_item_oficios(self):
		atividade = {"name": "ATV-1", "tipo": "atv", "endereco": {}}
		item = next(
			i for i in pagina.preparacao(atividade, ["dados"], 0, oficios=0) if i["chave"] == "oficios"
		)
		self.assertEqual((item["estado"], item["texto"]), ("pendente", "Nenhum gerado"))
		self.assertEqual(item["href"], "/administracao/oficios?atividade=ATV-1")
		com_aba = pagina.preparacao(atividade, ["dados", "oficios"], 0, oficios=0)
		item = next(i for i in com_aba if i["chave"] == "oficios")
		self.assertEqual((item.get("aba"), item.get("href")), ("oficios", None))
		item = pagina.preparacao(atividade, ["dados"], 0, oficios=2)[-1]
		self.assertEqual((item["estado"], item["texto"]), ("ok", "2 gerados"))

	def test_sem_item_quando_nao_se_aplica(self):
		chaves = [
			i["chave"] for i in pagina.preparacao({"tipo": "abr", "endereco": {}}, ["dados"], 0, oficios=1)
		]
		self.assertNotIn("oficios", chaves)
		chaves = [i["chave"] for i in pagina.preparacao({"tipo": "atv", "endereco": {}}, ["dados"], 0)]
		self.assertNotIn("oficios", chaves)


# ------------------------------------------------------------------ banco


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


def _google_proibido(*_args, **_kwargs):
	raise AssertionError("Teste tentou usar o Google de verdade.")


class _Base(FrappeTestCase):
	def setUp(self):
		for alvo in ("gris.api.calendario_notificacoes.notificar_alteracao_calendario", "frappe.db.commit"):
			patcher = patch(alvo)
			self.addCleanup(patcher.stop)
			patcher.start()
		# Nunca o Google real: o dev.gris tem o Workspace ligado.
		for alvo in ("_get_google_drive_service", "_get_docs_service"):
			patcher = patch.object(oficio_drive, alvo, side_effect=_google_proibido)
			self.addCleanup(patcher.stop)
			patcher.start()
		frappe.set_user("Administrator")
		frappe.db.set_single_value(
			"Definicao da UEL",
			{
				"nome_da_uel": "Grupo Escoteiro Exemplo",
				"numeral": 0,
				"cnpj": "00.000.000/0001-00",
				"cidade": "Curitiba",
				"uf": "PR",
			},
		)
		_usuario(COORDENADORA)
		_usuario(OUTRA_COORDENADORA)
		_usuario(SEM_PAPEL)
		self.coordenadora = self._associado("ZZ Coordenadora", "Escotista", "1985-01-01", "41 90000-0001")
		frappe.db.set_value(
			"Associado", self.coordenadora, "id_escoteiros", COORDENADORA, update_modified=False
		)
		self.outra = self._associado("ZZ Outra", "Escotista", "1980-01-01")
		frappe.db.set_value(
			"Associado", self.outra, "id_escoteiros", OUTRA_COORDENADORA, update_modified=False
		)
		# Adulto é quem não é Beneficiário: "Dezoito" segue jovem, mesmo com 18 anos no início.
		self._associado("ZZ Jovem Pequeno", "Beneficiário", "2014-01-01")
		self._associado("ZZ Jovem Dezessete", "Beneficiário", "2009-03-20")
		self._associado("ZZ Jovem Dezoito", "Beneficiário", "2009-03-01")
		self.modelo = self._modelo("ZZ Modelo Teste", CORPO)
		self.atividade = self._atividade(
			"ZZ Acampamento de Ofício",
			tem_participantes=1,
			secoes=[{"secao": SECAO}],
			coordenadores=[{"associado": self.coordenadora}],
		)
		participantes.gerar_participantes(self.atividade, previa=0)
		self.outra_atividade = self._atividade(
			"ZZ Atividade Alheia",
			tem_participantes=0,
			secoes=[{"secao": SECAO}],
			coordenadores=[{"associado": self.outra}],
		)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _associado(self, nome, categoria, nascimento, telefone="") -> str:
		return (
			frappe.get_doc(
				{
					"doctype": "Associado",
					"nome_completo": nome,
					"cpf": frappe.generate_hash(length=32),
					"data_de_nascimento": nascimento,
					"categoria": categoria,
					"secao": SECAO,
					"telefone": telefone,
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
					"inicio": "2027-03-13 07:30:00",
					"termino": "2027-03-15 16:00:00",
					"local": "Sítio Exemplo",
					"endereco": "Estrada do Exemplo, km 12",
					**campos,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def _modelo(self, titulo, corpo) -> str:
		return (
			frappe.get_doc({"doctype": "Modelo de Oficio", "titulo": titulo, "corpo": corpo, "ativo": 1})
			.insert(ignore_permissions=True)
			.name
		)

	def _dados(self, **extra) -> dict:
		return {"modelo": self.modelo, "atividade": self.atividade, **extra}

	def _participantes(self) -> list:
		return frappe.get_all(
			"Participante da Atividade",
			filters={"atividade": self.atividade},
			fields=["name", "adulto", "removido"],
			order_by="name",
		)


class TestContagem(_Base):
	def test_criancas_sao_os_beneficiarios_qualquer_que_seja_a_idade(self):
		valores = oficios.valores_automaticos(self.atividade)
		# Só as duas coordenadoras são adultas; os três beneficiários, crianças e jovens.
		self.assertEqual(
			(valores["qtd_criancas"], valores["qtd_adultos"], valores["qtd_total"]), ("3", "2", "5")
		)
		self.assertEqual(valores["periodo"], "13 a 15 de março de 2027")
		self.assertEqual((valores["horario_inicio"], valores["horario_fim"]), ("7h30", "16h"))
		self.assertEqual(valores["responsavel_nome"], "Zz Coordenadora")  # Associado grava com .title()
		self.assertEqual(valores["nome_uel"], "Grupo Escoteiro Exemplo")
		self.assertTrue(valores["cidade_data"].startswith("Curitiba, "))

	def test_removido_nao_conta(self):
		jovem = frappe.get_all(
			"Participante da Atividade",
			filters={"atividade": self.atividade, "adulto": 0},
			pluck="name",
			limit=1,
		)[0]
		frappe.db.set_value("Participante da Atividade", jovem, "removido", 1)
		valores = oficios.valores_automaticos(self.atividade)
		self.assertEqual((valores["qtd_criancas"], valores["qtd_total"]), ("2", "4"))

	def test_sem_lista_conta_pelas_secoes(self):
		estado = oficios.montar_estado({"modelo": self.modelo, "atividade": self.outra_atividade})
		valores = {c["chave"]: c["valor"] for c in estado["campos"]}
		# Dois escotistas (as duas coordenadoras) e três beneficiários da seção.
		self.assertEqual((valores["qtd_criancas"], valores["qtd_adultos"]), ("3", "2"))
		self.assertEqual(estado["contagem"]["fonte"], "secoes")


class TestModelo(_Base):
	def test_variavel_desconhecida_recusada_ao_salvar(self):
		with self.assertRaisesRegex(frappe.ValidationError, "inventada"):
			self._modelo("ZZ Modelo Ruim", "Olá {inventada}")

	def test_modelos_semeados_validos(self):
		from gris.api.atividades.oficios_padrao import MODELOS

		for modelo in MODELOS:
			self.assertEqual(oficios.variaveis_desconhecidas(modelo["corpo"]), [], modelo["titulo"])


class TestExportar(_Base):
	def test_alterar_valores_nao_muda_participantes(self):
		antes = self._participantes()
		frappe.set_user(COORDENADORA)

		r = oficios.exportar_pdf(self._dados(valores={"qtd_adultos": "9"}, destinatario_orgao="Prefeitura"))

		frappe.set_user("Administrator")
		self.assertEqual(self._participantes(), antes)
		doc = frappe.get_doc("Oficio", r["oficio"])
		self.assertEqual(json.loads(doc.valores)["qtd_adultos"], "9")
		self.assertEqual(json.loads(doc.valores)["qtd_total"], "12")  # 3 crianças + 9 adultos digitados
		self.assertEqual(json.loads(doc.alterados), ["qtd_adultos", "qtd_total"])
		self.assertEqual(doc.destinatario_orgao, "Prefeitura")
		self.assertEqual(doc.gerado_por, COORDENADORA)

	def test_pdf_tem_os_valores_da_previa(self):
		frappe.set_user(COORDENADORA)
		estado = oficios.montar(self._dados(valores={"local": "Sítio Alterado"}))
		self.assertIn('<mark class="ofc-mudou">Sítio Alterado</mark>', estado["previa"])

		r = oficios.exportar_pdf(self._dados(valores={"local": "Sítio Alterado"}))

		doc = frappe.get_doc("Oficio", r["oficio"])
		html = oficios._render_pdf_html(doc)
		self.assertIn("Sítio Alterado", html)
		self.assertIn("Grupo Escoteiro Exemplo", html)
		self.assertIn(f"Ofício nº {doc.numero}", html)
		self.assertNotIn("ofc-mudou", html.split("<body>")[1], "o PDF não leva a marca da tela")
		arquivo = frappe.get_doc("File", {"file_url": doc.pdf})
		self.assertTrue(arquivo.is_private)
		self.assertTrue(arquivo.get_content().startswith(b"%PDF"))

	def test_gerar_de_novo_mantem_o_numero(self):
		frappe.set_user(COORDENADORA)
		primeiro = oficios.exportar_pdf(self._dados())
		segundo = oficios.exportar_pdf(self._dados())
		de_novo = oficios.exportar_pdf({"oficio": primeiro["oficio"], "destinatario_nome": "Fulano Exemplo"})

		self.assertNotEqual(primeiro["numero"], segundo["numero"])
		self.assertEqual(de_novo["numero"], primeiro["numero"])
		self.assertEqual(de_novo["oficio"], primeiro["oficio"])
		seq = lambda numero: int(numero.split("/")[0])  # noqa: E731
		self.assertEqual(seq(segundo["numero"]), seq(primeiro["numero"]) + 1)
		# Um PDF por ofício: o novo substitui o anterior.
		self.assertEqual(
			frappe.db.count(
				"File", {"attached_to_doctype": "Oficio", "attached_to_name": primeiro["oficio"]}
			),
			1,
		)

	def test_reabrir_usa_os_valores_alterados_guardados(self):
		frappe.set_user(COORDENADORA)
		r = oficios.exportar_pdf(self._dados(valores={"local": "Outro lugar"}))

		estado = oficios.montar_estado({"oficio": r["oficio"]})

		local = next(c for c in estado["campos"] if c["chave"] == "local")
		self.assertEqual(
			(local["valor"], local["automatico"], local["alterado"]), ("Outro lugar", "Sítio Exemplo", True)
		)
		self.assertFalse(estado["numero_provisorio"])
		self.assertEqual(estado["numero"], r["numero"])

	def test_baixar_pdf(self):
		frappe.set_user(COORDENADORA)
		r = oficios.exportar_pdf(self._dados())
		oficios.baixar_pdf(r["oficio"])
		self.assertEqual(frappe.local.response.type, "pdf")
		self.assertTrue(frappe.local.response.filecontent.startswith(b"%PDF"))


class TestPermissoes(_Base):
	def test_sem_papel_nao_monta_nem_exporta(self):
		frappe.set_user(SEM_PAPEL)
		with self.assertRaises(frappe.PermissionError):
			oficios.montar(self._dados())
		with self.assertRaises(frappe.PermissionError):
			oficios.exportar_pdf(self._dados())
		with self.assertRaises(frappe.PermissionError):
			oficios.exigir_oficios()

	def test_coordenadora_so_ve_e_abre_os_da_atividade_dela(self):
		frappe.set_user(OUTRA_COORDENADORA)
		alheio = oficios.exportar_pdf({"modelo": self.modelo, "atividade": self.outra_atividade})
		frappe.set_user(COORDENADORA)
		meu = oficios.exportar_pdf(self._dados())

		self.assertEqual([o["name"] for o in oficios.listar()["oficios"]], [meu["oficio"]])
		with self.assertRaises(frappe.PermissionError):
			oficios.montar_estado({"oficio": alheio["oficio"]})
		with self.assertRaises(frappe.PermissionError):
			oficios.baixar_pdf(alheio["oficio"])
		with self.assertRaises(frappe.PermissionError):
			oficios.montar({"modelo": self.modelo, "atividade": self.outra_atividade})
		opcoes = [a["value"] for a in oficios.atividades_para_oficio()]
		self.assertIn(self.atividade, opcoes)
		self.assertNotIn(self.outra_atividade, opcoes)


class TestGoogleDocs(_Base):
	def setUp(self):
		super().setUp()
		frappe.db.set_single_value("Configuracoes de Comunicacao", "link_papel_timbrado", TIMBRADO)
		frappe.db.set_single_value("Configuracoes de Atividades", "pasta_oficios_drive", PASTA)

	def _google(self):
		drive = MagicMock()
		drive.files.return_value.copy.return_value.execute.return_value = {"id": "1DocDoOficioABCDEFGHIJK"}
		docs = MagicMock()
		docs.documents.return_value.get.return_value.execute.return_value = {
			"body": {"content": [{"endIndex": 50}]}
		}
		return drive, docs

	def _simulado(self, drive, docs):
		for alvo, valor in (("_get_google_drive_service", drive), ("_get_docs_service", docs)):
			patcher = patch.object(oficio_drive, alvo, return_value=valor)
			self.addCleanup(patcher.stop)
			patcher.start()
		patcher = patch.object(oficio_drive, "_execute_with_retry", side_effect=lambda fn: fn())
		self.addCleanup(patcher.stop)
		patcher.start()

	def test_cria_na_pasta_e_reaproveita_sem_mudanca(self):
		drive, docs = self._google()
		self._simulado(drive, docs)
		frappe.set_user(COORDENADORA)

		r = oficios.exportar_google_docs(self._dados(destinatario_orgao="Prefeitura"))

		self.assertTrue(r["ok"])
		self.assertEqual(
			r["google_doc_url"], "https://docs.google.com/document/d/1DocDoOficioABCDEFGHIJK/edit"
		)
		copia = drive.files.return_value.copy.call_args.kwargs
		self.assertEqual(copia["fileId"], "1TimbradoABCDEFGHIJKLMNOP")
		self.assertEqual(copia["body"]["parents"], [PASTA])
		self.assertIn(r["numero"].replace("/", "-"), copia["body"]["name"])
		self.assertTrue(docs.documents.return_value.batchUpdate.called, "escreveu o conteúdo no Doc")

		de_novo = oficios.exportar_google_docs({"oficio": r["oficio"], "destinatario_orgao": "Prefeitura"})
		self.assertTrue(de_novo["reaproveitado"])
		self.assertEqual(drive.files.return_value.copy.call_count, 1)
		mudou = oficios.exportar_google_docs({"oficio": r["oficio"], "destinatario_orgao": "Câmara"})
		self.assertFalse(mudou["reaproveitado"])
		self.assertEqual(mudou["numero"], r["numero"])

	def test_erro_do_google_volta_como_dado_e_mantem_o_numero(self):
		from googleapiclient.errors import HttpError

		drive, docs = self._google()
		drive.files.return_value.copy.return_value.execute.side_effect = HttpError(
			MagicMock(status=403), b"{}"
		)
		self._simulado(drive, docs)
		frappe.set_user(COORDENADORA)

		with patch.object(oficio_drive.frappe, "log_error"):
			r = oficios.exportar_google_docs(self._dados())

		self.assertFalse(r["ok"])
		self.assertIn("service account", r["erro"])
		self.assertTrue(r["numero"])
		self.assertFalse(frappe.db.get_value("Oficio", r["oficio"], "google_doc_url"))

	def test_sem_pasta_configurada(self):
		frappe.db.set_single_value("Configuracoes de Atividades", "pasta_oficios_drive", "")
		frappe.set_user(COORDENADORA)
		r = oficios.exportar_google_docs(self._dados())
		self.assertFalse(r["ok"])
		self.assertIn("pasta dos ofícios", r["erro"])


# ------------------------------------------------------------------ número sem corrida

ANO_DE_TESTE = 2099


def _reservar_em_outra_conexao(site, sites_path, oficio, barreira, saida, erros):
	frappe.init(site=site, sites_path=sites_path)
	frappe.connect()
	try:
		barreira.wait(timeout=10)
		saida.append((oficio, oficios.reservar_numero(oficio, ano=ANO_DE_TESTE)))
		# Segura o bloqueio um pouco: a outra exportação precisa esperar por esta.
		time.sleep(0.3)
		frappe.db.commit()
	except Exception as erro:
		erros.append(repr(erro))
		frappe.db.rollback()
	finally:
		frappe.destroy()


class TestNumeroSemCorrida(FrappeTestCase):
	"""Duas exportações simultâneas, cada uma na sua conexão, com commit de verdade.

	Usa linhas cruas de `tabOficio` (sem atividade nem modelo) e o ano 2099, e apaga tudo no fim.
	"""

	def setUp(self):
		self.nomes = [f"zz-ofc-corrida-{frappe.generate_hash(length=8)}" for _ in range(2)]
		for nome in self.nomes:
			frappe.db.sql(
				"INSERT INTO `tabOficio` (`name`, `modelo`, `atividade`, `creation`, `modified`, `owner`, `modified_by`) "
				"VALUES (%s, 'zz', 'zz', NOW(), NOW(), 'Administrator', 'Administrator')",
				(nome,),
			)
		frappe.db.commit()  # nosemgrep

	def tearDown(self):
		frappe.db.rollback()
		frappe.db.delete("Oficio", {"name": ["in", self.nomes]})
		frappe.db.delete("Series", {"name": f"OFICIO-{ANO_DE_TESTE}"})
		frappe.db.commit()  # nosemgrep

	def _em_paralelo(self, alvos):
		barreira = threading.Barrier(len(alvos))
		saida, erros = [], []
		threads = [
			threading.Thread(
				target=_reservar_em_outra_conexao,
				args=(frappe.local.site, frappe.local.sites_path, alvo, barreira, saida, erros),
			)
			for alvo in alvos
		]
		for t in threads:
			t.start()
		for t in threads:
			t.join(timeout=30)
		self.assertEqual(erros, [])
		return saida

	def test_dois_oficios_ao_mesmo_tempo_recebem_numeros_diferentes(self):
		saida = self._em_paralelo(self.nomes)

		self.assertEqual(sorted(n for _o, n in saida), ["001/2099", "002/2099"])
		gravados = frappe.get_all("Oficio", filters={"name": ["in", self.nomes]}, pluck="numero")
		self.assertEqual(sorted(gravados), ["001/2099", "002/2099"])

	def test_o_mesmo_oficio_duas_vezes_gasta_um_numero(self):
		saida = self._em_paralelo([self.nomes[0], self.nomes[0]])

		self.assertEqual([n for _o, n in saida], ["001/2099", "001/2099"])
		self.assertEqual(
			frappe.db.sql("SELECT `current` FROM `tabSeries` WHERE `name` = %s", (f"OFICIO-{ANO_DE_TESTE}",))[
				0
			][0],
			1,
		)
