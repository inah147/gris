# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Ofícios com banco: rascunho, emissão com número, congelamento, cancelamento, duplicação,
revisão, permissões, contagem da atividade, PDF e Google Docs simulado."""

import json
import threading
import time
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api.atividades import participantes
from gris.api.google_workspace import oficio_drive
from gris.api.oficios import api, ciclo, documento, numeracao
from gris.api.oficios import atividade as fatos_da_atividade

DOMINIO = "example.com"
COORDENADORA = f"zz-ofc-coordenadora@{DOMINIO}"
OUTRA_COORDENADORA = f"zz-ofc-outra@{DOMINIO}"
DOS_OFICIOS = f"zz-ofc-papel@{DOMINIO}"
SEM_PAPEL = f"zz-ofc-sem-papel@{DOMINIO}"
SECAO = "ZZ Tropa Oficios"
TIMBRADO = "https://docs.google.com/document/d/1TimbradoABCDEFGHIJKLMNOP/edit"
PASTA = "1PastaDosOficiosABCDEFGHIJ"
ANO_DE_TESTE = 2099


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
		# O PDF de verdade só no teste dele: aqui não grava arquivo em disco.
		patcher = patch.object(documento, "guardar_pdf")
		self.addCleanup(patcher.stop)
		self.guardar_pdf = patcher.start()
		frappe.set_user("Administrator")
		frappe.db.set_single_value(
			"Definicao da UEL",
			{"nome_da_uel": "Grupo Escoteiro Exemplo", "numeral": 0, "cidade": "Curitiba", "uf": "PR"},
		)
		frappe.db.set_single_value(
			ciclo.CONFIG,
			{
				"formato_numero": "{numero}/{ano}",
				"exigir_revisao": 0,
				"apresentacao_completa": "O Grupo Escoteiro Exemplo atua desde 1961.",
				"apresentacao_resumida": "Grupo Escoteiro Exemplo.",
				"encerramento_padrao": "Atenciosamente,",
			},
		)
		_usuario(COORDENADORA)
		_usuario(OUTRA_COORDENADORA)
		_usuario(SEM_PAPEL)
		_usuario(DOS_OFICIOS, ("Oficios",))
		self.coordenadora = self._associado("ZZ Coordenadora", "Escotista", "1985-01-01", "41 90000-0001")
		frappe.db.set_value(
			"Associado", self.coordenadora, "id_escoteiros", COORDENADORA, update_modified=False
		)
		self.outra = self._associado("ZZ Outra", "Escotista", "1980-01-01")
		frappe.db.set_value(
			"Associado", self.outra, "id_escoteiros", OUTRA_COORDENADORA, update_modified=False
		)
		self._associado("ZZ Jovem Pequeno", "Beneficiário", "2014-01-01")
		self._associado("ZZ Jovem Dezessete", "Beneficiário", "2009-03-20")
		self._associado("ZZ Jovem Dezoito", "Beneficiário", "2009-03-01")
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

	def _dados(self, **extra) -> dict:
		return {
			"modelo": "seguranca_publica",
			"atividade": self.atividade,
			"destinatario": {
				"nome": "Paula Exemplo",
				"tratamento": "Senhora",
				"entidade": "Prefeitura Exemplo",
			},
			"campos": {
				"caracteristicas": "Acampamento com trilha curta.",
				"seguranca_info": "Dois adultos com curso de primeiros socorros.",
			},
			"signatarios": [
				{"associado": self.coordenadora, "nome": "Zz Coordenadora", "cargo": "Coordenadora"},
				{"associado": "", "nome": "Carlos Exemplo", "cargo": "Diretor-Presidente"},
			],
			**extra,
		}

	def _emitido(self, **extra):
		doc = ciclo.salvar(self._dados(**extra))
		faltas = ciclo.estado(doc)["pendencias"]
		self.assertEqual(faltas, [], "o rascunho de teste precisa estar completo")
		return ciclo.emitir({"oficio": doc.name})


class TestRascunho(_Base):
	def test_salvar_nao_da_numero(self):
		doc = ciclo.salvar(self._dados())
		self.assertEqual(doc.status, "Rascunho")
		self.assertFalse(doc.numero)
		self.assertEqual(doc.elaborado_por, "Administrator")
		self.assertEqual(len(doc.signatarios), 2)

	def test_trocar_de_modelo_guarda_destinatario_atividade_e_signatarios(self):
		doc = ciclo.salvar(self._dados())
		doc = ciclo.salvar({"oficio": doc.name, "modelo": "doacao"})
		self.assertEqual(doc.modelo, "doacao")
		self.assertEqual(doc.destinatario_entidade, "Prefeitura Exemplo")
		self.assertEqual(doc.atividade, self.atividade)
		self.assertEqual(len(doc.signatarios), 2)
		# Os campos do modelo anterior ficam guardados para quem voltar a ele.
		self.assertIn("caracteristicas", json.loads(doc.campos))

	def test_folha_tem_os_dois_signatarios_e_nenhum_numero(self):
		estado = ciclo.estado(ciclo.salvar(self._dados()))
		self.assertIn("Zz Coordenadora", estado["folha"])
		self.assertIn("Carlos Exemplo", estado["folha"])
		self.assertIn("número na emissão", estado["folha"])

	def test_contagem_da_atividade_vira_sugestao(self):
		fatos = fatos_da_atividade.fatos(self.atividade, documento.dados_da_uel())
		# Duas coordenadoras adultas e três beneficiários: adulto é categoria, não idade.
		self.assertEqual((fatos["qtd_jovens"], fatos["qtd_adultos"]), ("3", "2"))
		self.assertNotIn(SECAO, fatos["publico"])
		campos = {c["chave"]: c for c in ciclo.estado(ciclo.salvar(self._dados()))["campos"]}
		self.assertEqual(campos["qtd_jovens"]["valor"], "3")

	def test_quantidade_digitada_vale_e_fica_marcada(self):
		dados = self._dados()
		dados["campos"]["qtd_jovens"] = "40"
		campos = {c["chave"]: c for c in ciclo.estado(ciclo.salvar(dados))["campos"]}
		self.assertEqual(campos["qtd_jovens"]["valor"], "40")
		self.assertTrue(campos["qtd_jovens"]["alterado"])

	def test_excluir_so_rascunho(self):
		doc = ciclo.salvar(self._dados())
		ciclo.excluir(doc.name)
		self.assertFalse(frappe.db.exists("Oficio", doc.name))
		emitido = self._emitido()
		with self.assertRaises(frappe.ValidationError):
			ciclo.excluir(emitido.name)

	def test_sem_pendencia_resolvida_nao_emite(self):
		dados = self._dados(destinatario={})
		doc = ciclo.salvar(dados)
		with self.assertRaises(frappe.ValidationError):
			ciclo.emitir({"oficio": doc.name})
		self.assertFalse(frappe.db.get_value("Oficio", doc.name, "numero"))


class TestEmissao(_Base):
	def test_numero_so_na_emissao_e_em_sequencia(self):
		proximo = numeracao.proximo_numero()
		a = self._emitido()
		b = self._emitido()
		self.assertEqual(a.status, "Emitido")
		self.assertEqual(a.numero, proximo)
		self.assertEqual(int(b.sequencia), int(a.sequencia) + 1)
		self.assertTrue(self.guardar_pdf.called)

	def test_cancelado_guarda_o_numero_e_a_serie_nao_volta(self):
		a = self._emitido()
		with self.assertRaises(frappe.ValidationError):
			ciclo.cancelar(a.name, "")  # com número, o motivo é obrigatório
		ciclo.cancelar(a.name, "atividade adiada")
		cancelado = frappe.get_doc("Oficio", a.name)
		self.assertEqual((cancelado.status, cancelado.numero), ("Cancelado", a.numero))
		b = self._emitido()
		self.assertNotEqual(b.numero, a.numero)
		self.assertEqual(int(b.sequencia), int(a.sequencia) + 1)

	def test_emitido_fica_congelado(self):
		a = self._emitido()
		folha = ciclo.estado(a)["folha"]
		frappe.db.set_value("Calendario", self.atividade, "local", "Outro Lugar")
		frappe.db.set_single_value(ciclo.CONFIG, "apresentacao_completa", "Texto institucional novo.")
		frappe.db.set_single_value("Definicao da UEL", "cidade", "Outra Cidade")
		depois = ciclo.estado(frappe.get_doc("Oficio", a.name))
		self.assertTrue(depois["congelado"])
		self.assertEqual(depois["folha"], folha)
		with self.assertRaises(frappe.ValidationError):
			ciclo.salvar({"oficio": a.name, "campos": {"caracteristicas": "outra coisa"}})

	def test_controller_recusa_mudanca_no_emitido(self):
		a = self._emitido()
		doc = frappe.get_doc("Oficio", a.name)
		doc.assunto = "Mudado por fora"
		with self.assertRaises(frappe.ValidationError):
			doc.save(ignore_permissions=True)

	def test_enviado(self):
		a = self._emitido()
		ciclo.marcar_enviado(a.name)
		doc = frappe.get_doc("Oficio", a.name)
		self.assertEqual(doc.status, "Enviado")
		self.assertTrue(doc.enviado_em)

	def test_duplicar_cria_rascunho_sem_numero(self):
		a = self._emitido()
		copia = ciclo.duplicar(a.name)
		self.assertEqual(copia.status, "Rascunho")
		self.assertFalse(copia.numero)
		self.assertFalse(copia.documento_emitido)
		self.assertEqual(copia.assunto, a.assunto)
		self.assertEqual(len(copia.signatarios), 2)

	def test_formato_do_numero(self):
		frappe.db.set_single_value(ciclo.CONFIG, "formato_numero", "Of. {numero}-{ano}")
		a = self._emitido()
		self.assertRegex(a.numero, r"^Of\. \d{3}-\d{4}$")
		with self.assertRaises(frappe.ValidationError):
			numeracao.validar_formato("{numero}")

	def test_pdf_de_verdade(self):
		a = self._emitido()
		congelado = json.loads(frappe.db.get_value("Oficio", a.name, "documento_emitido"))
		pdf = documento.gerar_pdf(congelado)
		self.assertTrue(pdf.startswith(b"%PDF"))


class TestRevisao(_Base):
	def setUp(self):
		super().setUp()
		frappe.db.set_single_value(ciclo.CONFIG, "exigir_revisao", 1)

	def test_rascunho_nao_emite_e_autor_nao_emite(self):
		doc = ciclo.salvar(self._dados())
		with self.assertRaises(frappe.ValidationError):
			ciclo.emitir({"oficio": doc.name})
		ciclo.pedir_revisao({"oficio": doc.name})
		self.assertEqual(frappe.db.get_value("Oficio", doc.name, "status"), "Em revisão")
		with self.assertRaises(frappe.ValidationError):
			ciclo.emitir({"oficio": doc.name})  # quem elaborou foi o Administrator
		frappe.set_user(DOS_OFICIOS)
		emitido = ciclo.emitir({"oficio": doc.name})
		self.assertEqual(emitido.status, "Emitido")


class TestPermissoes(_Base):
	def test_sem_papel_nao_monta(self):
		frappe.set_user(SEM_PAPEL)
		with self.assertRaises(frappe.PermissionError):
			api.montar(self._dados())

	def test_coordenadora_so_com_a_atividade_dela(self):
		frappe.set_user(COORDENADORA)
		doc = ciclo.salvar(self._dados())
		self.assertEqual(doc.atividade, self.atividade)
		with self.assertRaises(frappe.PermissionError):
			ciclo.salvar(self._dados(atividade=self.outra_atividade))
		with self.assertRaises(frappe.PermissionError):
			ciclo.salvar(self._dados(atividade=""))
		# Nem tirar a atividade do próprio ofício para sair do alcance dela.
		with self.assertRaises(frappe.PermissionError):
			ciclo.salvar({"oficio": doc.name, "atividade": ""})

	def test_coordenadora_nao_abre_ofício_alheio_e_lista_so_os_dela(self):
		alheio = ciclo.salvar(self._dados(atividade=self.outra_atividade))
		proprio = ciclo.salvar(self._dados())
		frappe.set_user(COORDENADORA)
		with self.assertRaises(frappe.PermissionError):
			ciclo.carregar(alheio.name)
		nomes = [o["name"] for o in ciclo.listar()["oficios"]]
		self.assertIn(proprio.name, nomes)
		self.assertNotIn(alheio.name, nomes)

	def test_papel_oficios_faz_sem_atividade(self):
		frappe.set_user(DOS_OFICIOS)
		doc = ciclo.salvar(self._dados(atividade="", modelo="doacao", campos={"materiais": "lonas"}))
		self.assertFalse(doc.atividade)
		self.assertIn(doc.name, [o["name"] for o in ciclo.listar()["oficios"]])


class TestGoogleDocs(_Base):
	def setUp(self):
		super().setUp()
		frappe.db.set_single_value("Configuracoes de Comunicacao", "link_papel_timbrado", TIMBRADO)
		frappe.db.set_single_value("Configuracoes de Oficios", "pasta_drive", PASTA)
		drive = MagicMock()
		drive.files.return_value.copy.return_value.execute.return_value = {"id": "1DocDoOficioABCDEFGHIJK"}
		docs = MagicMock()
		docs.documents.return_value.get.return_value.execute.return_value = {
			"body": {"content": [{"endIndex": 50}]}
		}
		self.drive = drive
		for alvo, valor in (("_get_google_drive_service", drive), ("_get_docs_service", docs)):
			patcher = patch.object(oficio_drive, alvo, return_value=valor)
			self.addCleanup(patcher.stop)
			patcher.start()
		patcher = patch.object(oficio_drive, "_execute_with_retry", side_effect=lambda fn: fn())
		self.addCleanup(patcher.stop)
		patcher.start()

	def test_so_depois_da_emissao_e_reaproveita(self):
		rascunho = ciclo.salvar(self._dados())
		with self.assertRaises(frappe.ValidationError):
			api.exportar_google_docs(rascunho.name)
		a = self._emitido()
		r = api.exportar_google_docs(a.name)
		self.assertTrue(r["ok"])
		self.assertEqual(
			r["google_doc_url"], "https://docs.google.com/document/d/1DocDoOficioABCDEFGHIJK/edit"
		)
		copia = self.drive.files.return_value.copy.call_args.kwargs
		self.assertEqual(copia["body"]["parents"], [PASTA])
		self.assertIn(a.numero.replace("/", "-"), copia["body"]["name"])
		de_novo = api.exportar_google_docs(a.name)
		self.assertTrue(de_novo["reaproveitado"])
		self.assertEqual(self.drive.files.return_value.copy.call_count, 1)

	def test_pasta_colada_como_link_guarda_so_o_id(self):
		config = frappe.get_single("Configuracoes de Oficios")
		config.pasta_drive = f"https://drive.google.com/drive/folders/{PASTA}?usp=sharing"
		config.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_single_value("Configuracoes de Oficios", "pasta_drive"), PASTA)

	def test_patch_leva_a_pasta_de_atividades_para_oficios(self):
		from gris.patches import oficios_pasta_do_drive

		frappe.db.set_single_value("Configuracoes de Oficios", "pasta_drive", "")
		frappe.db.delete(
			"Singles", {"doctype": "Configuracoes de Atividades", "field": "pasta_oficios_drive"}
		)
		frappe.db.sql(
			"insert into `tabSingles` (doctype, field, value) values (%s, %s, %s)",
			("Configuracoes de Atividades", "pasta_oficios_drive", PASTA),
		)
		oficios_pasta_do_drive.execute()
		self.assertEqual(frappe.db.get_singles_dict("Configuracoes de Oficios").get("pasta_drive"), PASTA)
		self.assertIsNone(
			frappe.db.get_singles_dict("Configuracoes de Atividades").get("pasta_oficios_drive")
		)


# ------------------------------------------------------------------ número sem corrida


def _reservar_em_outra_conexao(site, sites_path, oficio, barreira, saida, erros):
	frappe.init(site=site, sites_path=sites_path)
	frappe.connect()
	try:
		barreira.wait(timeout=10)
		saida.append((oficio, numeracao.reservar_numero(oficio, ano=ANO_DE_TESTE)))
		# Segura o bloqueio um pouco: a outra emissão precisa esperar por esta.
		time.sleep(0.3)
		frappe.db.commit()
	except Exception as erro:
		erros.append(repr(erro))
		frappe.db.rollback()
	finally:
		frappe.destroy()


class TestNumeroSemCorrida(FrappeTestCase):
	"""Duas emissões simultâneas, cada uma na sua conexão, com commit de verdade.

	Usa linhas cruas de `tabOficio` e o ano 2099, e apaga tudo no fim.
	"""

	def setUp(self):
		self.nomes = [f"zz-ofc-corrida-{frappe.generate_hash(length=8)}" for _ in range(2)]
		for nome in self.nomes:
			frappe.db.sql(
				"INSERT INTO `tabOficio` (`name`, `status`, `modelo`, `creation`, `modified`, `owner`, `modified_by`) "
				"VALUES (%s, 'Rascunho', 'generico', NOW(), NOW(), 'Administrator', 'Administrator')",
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
		numeros = sorted(n for _o, n in saida)
		self.assertEqual(len(set(numeros)), 2)
		self.assertTrue(all(n.endswith("2099") for n in numeros))

	def test_o_mesmo_oficio_duas_vezes_gasta_um_numero(self):
		saida = self._em_paralelo([self.nomes[0], self.nomes[0]])
		self.assertEqual(len({n for _o, n in saida}), 1)
		self.assertEqual(
			frappe.db.sql("SELECT `current` FROM `tabSeries` WHERE `name` = %s", (f"OFICIO-{ANO_DE_TESTE}",))[
				0
			][0],
			1,
		)
