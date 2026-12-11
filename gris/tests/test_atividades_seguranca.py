# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Plano de segurança da atividade (fase 4): regras puras, endpoints, permissões e PDF."""

from unittest import TestCase
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api.atividades import participantes, seguranca
from gris.api.atividades import seguranca_padrao as padrao
from gris.gris.doctype.plano_de_seguranca.plano_de_seguranca import cnpj_valido, formatar_cnpj

DOMINIO = "example.com"
COORDENADORA = f"zz-seg-coordenadora@{DOMINIO}"
VISUALIZADOR = f"zz-seg-visualizador@{DOMINIO}"
SEM_PAPEL = f"zz-seg-sem-papel@{DOMINIO}"
SECAO = "ZZ Tropa Seguranca"


def _servico(tipo, nome, duracao, **campos):
	return {"tipo": tipo, "nome": nome, "duracao_min": duracao, "distancia_km": duracao / 2, **campos}


class TestSemear(TestCase):
	def _doc(self):
		return frappe.new_doc("Plano de Seguranca")

	def test_jovens_recebem_o_modelo_inteiro(self):
		doc = self._doc()

		novos = seguranca.semear(doc, "Jovens")

		self.assertEqual(novos, {"riscos": 15, "checklist": 13})
		self.assertTrue(all(r.aplica for r in doc.riscos))
		self.assertTrue(all(not r.acao for r in doc.riscos), "a ação começa em branco")
		self.assertIn("pais_informados", [i.chave for i in doc.checklist])

	def test_adultos_recolhem_os_riscos_de_jovens_e_tiram_pais_informados(self):
		doc = self._doc()

		seguranca.semear(doc, "Adultos")

		fora = {r.chave for r in doc.riscos if not r.aplica}
		self.assertEqual(fora, {"perda_de_jovens", "conflitos", "desconhecidos", "violencia"})
		self.assertEqual(len(doc.riscos), 15)
		self.assertEqual(len(doc.checklist), 12)
		self.assertNotIn("pais_informados", [i.chave for i in doc.checklist])

	def test_semear_de_novo_nao_duplica_nem_mexe_no_que_existe(self):
		doc = self._doc()
		seguranca.semear(doc, "Jovens")
		doc.riscos[0].aplica = 0
		doc.checklist[0].resposta = "Sim"

		novos = seguranca.semear(doc, "Jovens")

		self.assertEqual(novos, {"riscos": 0, "checklist": 0})
		self.assertEqual((len(doc.riscos), len(doc.checklist)), (15, 13))
		self.assertEqual((doc.riscos[0].aplica, doc.checklist[0].resposta), (0, "Sim"))

	def test_modelo_tem_chaves_unicas(self):
		self.assertEqual(len({r[0] for r in padrao.RISCOS}), len(padrao.RISCOS))
		self.assertEqual(len({i[0] for i in padrao.CHECKLIST}), len(padrao.CHECKLIST))


class TestServicos(TestCase):
	def test_ordem_do_plano_e_o_mais_rapido_antes(self):
		ordem = seguranca.ordenar_servicos(
			[
				_servico("Delegacia", "D", 3),
				_servico("Hospital", "H lento", 20),
				_servico("UPA", "U", 5),
				_servico("Hospital", "H rápido", 8),
			]
		)

		self.assertEqual([s["nome"] for s in ordem], ["H rápido", "H lento", "U", "D"])

	def test_buscar_de_novo_mantem_conferidos_e_manuais(self):
		atuais = [
			_servico("Hospital", "Conferido", 10, place_id="p1", conferido=1),
			_servico("Hospital", "Velho", 12, place_id="p2"),
			_servico("UBS", "Incluído à mão", 30, manual=1),
		]
		encontrados = [
			_servico("Hospital", "Conferido (de novo)", 10, place_id="p1"),
			_servico("Hospital", "Novo 1", 6, place_id="p3"),
			_servico("Hospital", "Novo 2", 7, place_id="p4"),
			_servico("Hospital", "Novo 3", 9, place_id="p5"),
		]

		saida = seguranca.mesclar_servicos(atuais, encontrados, por_tipo=3)

		nomes = [s["nome"] for s in saida]
		self.assertIn("Conferido", nomes)
		self.assertIn("Incluído à mão", nomes)
		self.assertNotIn("Velho", nomes)
		self.assertNotIn("Conferido (de novo)", nomes)
		self.assertEqual(sum(1 for s in saida if s["tipo"] == "Hospital"), 3)
		self.assertEqual(
			[s["nome"] for s in saida if s["tipo"] == "Hospital"], ["Novo 1", "Novo 2", "Conferido"]
		)

	def test_grupos_saude_bombeiros_policia(self):
		grupos = seguranca.agrupar_servicos(
			[
				_servico("Hospital", "H", 5),
				_servico("UBS", "B", 6),
				_servico("Bombeiros", "F", 3),
				_servico("Delegacia", "D", 4),
				_servico("Inventado", "X", 1),
			]
		)

		self.assertEqual([g["titulo"] for g in grupos], ["Saúde", "Bombeiros", "Polícia", "Outros"])
		self.assertEqual([s["nome"] for s in grupos[0]["itens"]], ["H", "B"])
		self.assertEqual([s["nome"] for s in grupos[3]["itens"]], ["X"])
		self.assertEqual(seguranca.agrupar_servicos([]), [])

	def test_hospital_mais_proximo_cai_para_upa(self):
		self.assertEqual(
			seguranca.hospital_mais_proximo([_servico("UPA", "U", 5), _servico("UBS", "B", 2)])["nome"], "U"
		)
		self.assertIsNone(seguranca.hospital_mais_proximo([_servico("UBS", "B", 2)]))

	def test_telefones(self):
		self.assertEqual(seguranca.link_de_telefone("(41) 3000-0101"), "+554130000101")
		self.assertEqual(seguranca.link_de_telefone("192"), "192")
		self.assertEqual(seguranca.link_de_telefone(""), "")


class TestErroDoGoogle(TestCase):
	"""A Route Matrix devolve o erro numa lista; ler como dict derrubava a busca com 500."""

	def _resposta(self, status, corpo):
		resposta = MagicMock(status_code=status)
		resposta.json.return_value = corpo
		return resposta

	def _chamar(self, resposta):
		from gris.utils import google_maps

		cfg = frappe._dict(habilitado=True)
		with (
			patch.object(google_maps, "configuracao", return_value=cfg),
			patch.object(google_maps, "_chave_servidor", return_value="chave"),
			patch.object(google_maps, "_reservar_chamada", return_value=True),
			patch.object(google_maps, "_registrar_erro") as registrar,
			patch("requests.post", return_value=resposta),
		):
			r = google_maps._post_ou_get("POST", "https://routes.googleapis.com/x", "campos", {})
		return r, registrar

	def test_erro_em_lista_vira_falha_legivel(self):
		corpo = [
			{
				"error": {
					"code": 403,
					"message": "Permission denied on the service.",
					"details": [{"metadata": {"service": "routes.googleapis.com"}}],
				}
			}
		]

		r, registrar = self._chamar(self._resposta(403, corpo))

		self.assertEqual((r["ok"], r["codigo"]), (False, "permissao"))
		self.assertIn("Avise quem administra", r["erro"])
		self.assertIn("routes.googleapis.com", registrar.call_args.args[0])

	def test_erro_sem_json_e_corpo_estranho(self):
		sem_json = self._resposta(500, None)
		sem_json.json.side_effect = ValueError
		for resposta in (
			sem_json,
			self._resposta(400, []),
			self._resposta(400, ["texto"]),
			self._resposta(400, {"error": "x"}),
		):
			with self.subTest(corpo=resposta.json.return_value):
				r, _ = self._chamar(resposta)
				self.assertEqual((r["ok"], r["codigo"]), (False, "http"))


class TestCnpj(TestCase):
	def test_valido_e_formatado(self):
		self.assertTrue(cnpj_valido("11.222.333/0001-81"))
		self.assertTrue(cnpj_valido("11222333000181"))
		self.assertEqual(formatar_cnpj("11222333000181"), "11.222.333/0001-81")

	def test_invalidos(self):
		for cnpj in ("11.222.333/0001-82", "11.111.111/1111-11", "123", "", "1122233300018a"):
			with self.subTest(cnpj=cnpj):
				self.assertFalse(cnpj_valido(cnpj))


class TestPendencias(TestCase):
	def _plano(self, **campos):
		base = {
			"servicos": [{"tipo": "Hospital", "nome": "H", "conferido": 1}],
			"riscos": [
				{"aplica": 1, "probabilidade": "Baixa", "impacto": "Baixa", "acao": "Protetor e água"},
				{"aplica": 0},
			],
			"checklist": [{"resposta": "Sim"}],
			"transporte_descricao": "Carona dos pais",
		}
		return {**base, **campos}

	def test_plano_completo(self):
		self.assertEqual(seguranca.pendencias(self._plano(), 2), [])
		self.assertEqual(
			seguranca.situacao_para_preparacao(self._plano(), 2), {"estado": "ok", "texto": "Plano completo"}
		)

	def test_risco_recolhido_nao_pede_avaliacao(self):
		plano = self._plano(riscos=[{"aplica": 0}])

		self.assertEqual(seguranca.pendencias(plano, 1), [])

	def test_risco_sem_acao_e_pendencia(self):
		plano = self._plano(
			riscos=[
				{"aplica": 1, "probabilidade": "Alta", "impacto": "Alta", "acao": "  "},
				{"aplica": 1, "probabilidade": "", "impacto": "", "acao": ""},
				{"aplica": 0, "acao": ""},
			]
		)

		self.assertEqual(
			[p["texto"] for p in seguranca.pendencias(plano, 1)],
			["1 risco sem probabilidade e impacto", "2 riscos sem ação de prevenção"],
		)

	def test_contratado_exige_empresa_cnpj_e_contato(self):
		plano = self._plano(transporte_contratado=1, empresa_nome="Viação", empresa_cnpj="11.222.333/0001-81")

		self.assertEqual([p["bloco"] for p in seguranca.pendencias(plano, 1)], ["transporte"])

	def test_texto_da_preparacao(self):
		plano = self._plano(
			servicos=[{"tipo": "Hospital", "conferido": 0}, {"tipo": "UPA", "conferido": 0}],
			checklist=[{"resposta": ""}],
		)

		self.assertEqual(
			seguranca.situacao_para_preparacao(plano, 1)["texto"],
			"2 serviços sem conferir e 1 pergunta do checklist",
		)
		self.assertEqual(
			seguranca.situacao_para_preparacao(plano, 0)["texto"], "2 serviços sem conferir e mais 2 itens"
		)
		self.assertEqual(seguranca.situacao_para_preparacao(None, 0)["estado"], "pendente")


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


def _lugares(lat, lng, tipo, raio, limite=5):
	return {
		"ok": True,
		"lugares": [
			{
				"tipo": tipo,
				"nome": f"{tipo} {i}",
				"endereco": "Rua Teste, 1",
				"telefone": "(41) 3000-0000",
				"place_id": f"{tipo}-{i}",
				"latitude": lat,
				"longitude": lng,
			}
			for i in range(4)
		],
	}


def _rotas(origem, destinos):
	return {
		"ok": True,
		"rotas": [{"distancia_km": 2.0 + i, "duracao_min": 5 + i} for i in range(len(destinos))],
	}


def _naturezas(lugares):
	"""CNES simulado: hospital 0 público, hospital 1 privado; o resto sem natureza."""
	por_nome = {"Hospital 0": ("Público", "100"), "Hospital 1": ("Privado", "101")}
	return [
		dict(zip(("natureza", "cnes"), por_nome.get(lugar["nome"], ("", "")), strict=True))
		for lugar in lugares
	], False


class TestPlanoNoBanco(FrappeTestCase):
	def setUp(self):
		for alvo in ("gris.api.calendario_notificacoes.notificar_alteracao_calendario", "frappe.db.commit"):
			patcher = patch(alvo)
			self.addCleanup(patcher.stop)
			patcher.start()
		# Nenhum teste fala com o IBGE nem com o CNES de verdade.
		cnes = patch("gris.utils.cnes.classificar", side_effect=_naturezas)
		self.addCleanup(cnes.stop)
		self.cnes = cnes.start()
		frappe.set_user("Administrator")
		_usuario(COORDENADORA)
		_usuario(SEM_PAPEL)
		_usuario(VISUALIZADOR, ("Visualizador Calendario",))
		self.coordenadora = self._associado("ZZ Coordenadora", "Escotista", "1985-01-01", "41 90000-0001")
		frappe.db.set_value(
			"Associado", self.coordenadora, "id_escoteiros", COORDENADORA, update_modified=False
		)
		self._associado("ZZ Jovem", "Beneficiário", "2014-01-01")
		self.atividade = self._atividade(
			"ZZ Acampamento Seguro",
			tem_participantes=1,
			secoes=[{"secao": SECAO}],
			coordenadores=[{"associado": self.coordenadora}],
		)
		frappe.db.set_value(
			"Calendario", self.atividade, {"latitude": -25.45, "longitude": -49.52}, update_modified=False
		)
		participantes.gerar_participantes(self.atividade, previa=0)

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
					"inicio": "2027-03-13 08:00:00",
					"termino": "2027-03-14 18:00:00",
					**campos,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def _buscar(self):
		with (
			patch("gris.utils.google_maps.disponivel", return_value=True),
			patch("gris.utils.google_maps.proximos", side_effect=_lugares) as proximos,
			patch("gris.utils.google_maps.rotas_para_varios", side_effect=_rotas),
		):
			r = seguranca.buscar_servicos(self.atividade)
		return r, proximos

	def test_coordenadora_sem_papel_abre_e_grava(self):
		frappe.set_user(COORDENADORA)

		plano = seguranca.abrir_plano(self.atividade)["plano"]
		linha = plano["checklist"][0]["name"]
		seguranca.responder_item(self.atividade, linha, resposta="Sim", observacao="  ok  ")
		seguranca.salvar_campos(self.atividade, {"veiculo_apoio": "Spin prata"})

		doc = frappe.get_doc("Plano de Seguranca", self.atividade)
		self.assertEqual((len(doc.riscos), len(doc.checklist)), (15, 13))
		self.assertEqual((doc.checklist[0].resposta, doc.checklist[0].observacao), ("Sim", "ok"))
		self.assertEqual(doc.veiculo_apoio, "Spin prata")

	def test_abrir_duas_vezes_nao_semeia_de_novo(self):
		frappe.set_user(COORDENADORA)
		seguranca.abrir_plano(self.atividade)

		plano = seguranca.abrir_plano(self.atividade)["plano"]

		self.assertEqual((len(plano["riscos"]), len(plano["checklist"])), (15, 13))

	def test_atividade_para_adultos_nasce_ajustada(self):
		adultos = self._atividade("ZZ Encontro de Adultos", publico="Adultos", secoes=[{"secao": SECAO}])

		plano = seguranca.abrir_plano(adultos)["plano"]

		self.assertEqual(sum(1 for r in plano["riscos"] if not r["aplica"]), 4)
		self.assertEqual(len(plano["checklist"]), 12)
		self.assertEqual(plano["escotistas"]["titulo"], "Adultos na atividade")

	def test_quem_nao_gere_nao_grava(self):
		seguranca.abrir_plano(self.atividade)
		for usuario in (VISUALIZADOR, SEM_PAPEL):
			frappe.set_user(usuario)
			with self.subTest(usuario=usuario), self.assertRaises(frappe.PermissionError):
				seguranca.salvar_campos(self.atividade, {"veiculo_apoio": "x"})

	def test_sem_papel_nem_le(self):
		frappe.set_user(SEM_PAPEL)

		with self.assertRaises(frappe.PermissionError):
			seguranca.ler_plano(self.atividade)

	def test_visualizador_le_sem_telefones_pessoais(self):
		seguranca.abrir_plano(self.atividade)
		seguranca.salvar_contato(self.atividade, "apoio", {"nome": "Caseiro", "telefone": "(41) 90000-0010"})
		seguranca.salvar_campos(self.atividade, {"telefone_condutor": "(41) 90000-0002"})
		self._buscar()
		frappe.set_user(VISUALIZADOR)

		plano = seguranca.ler_plano(self.atividade)

		self.assertFalse(plano["pode_gerir"])
		self.assertEqual((plano["apoio"][0]["telefone"], plano["apoio"][0]["tel"]), ("", ""))
		self.assertEqual(plano["telefone_condutor"], "")
		self.assertTrue(all(not e["telefone"] for e in plano["escotistas"]["itens"]))
		self.assertEqual(plano["escotistas"]["adultos"], [])
		self.assertTrue(
			all(s["telefone"] for s in plano["servicos"]), "telefone de serviço público é visível"
		)

	def test_coordenadora_ve_o_telefone_de_quem_acompanha(self):
		frappe.set_user(COORDENADORA)

		plano = seguranca.abrir_plano(self.atividade)["plano"]

		self.assertEqual(plano["escotistas"]["fonte"], "lista")
		self.assertEqual([e["tel"] for e in plano["escotistas"]["itens"]], ["+5541900000001"])

	def test_buscar_limita_por_tipo_e_preserva_conferido_e_manual(self):
		r, proximos = self._buscar()
		self.assertTrue(r["ok"])
		self.assertEqual(proximos.call_count, len(padrao.TIPOS_DE_SERVICO))
		servicos = r["plano"]["servicos"]
		self.assertEqual(len(servicos), 3 * len(padrao.TIPOS_DE_SERVICO))
		conferir = next(s for s in servicos if s["tipo"] == "Hospital")
		seguranca.conferir_servico(self.atividade, conferir["name"], 1)
		seguranca.salvar_servico(
			self.atividade, {"tipo": "Outro", "nome": "Posto da estrada", "telefone": "190"}
		)

		r, _ = self._buscar()

		nomes = {s["name"]: s for s in r["plano"]["servicos"]}
		self.assertIn(conferir["name"], nomes)
		self.assertTrue(nomes[conferir["name"]]["conferido"])
		self.assertIn("Posto da estrada", [s["nome"] for s in r["plano"]["servicos"]])
		self.assertEqual(sum(1 for s in r["plano"]["servicos"] if s["tipo"] == "Hospital"), 3)
		self.assertEqual(
			frappe.db.count("Servico Proximo", {"parent": self.atividade}), len(r["plano"]["servicos"])
		)

	def test_sem_rotas_a_busca_segue_em_linha_reta_e_avisa(self):
		with (
			patch("gris.utils.google_maps.disponivel", return_value=True),
			patch("gris.utils.google_maps.proximos", side_effect=_lugares),
			patch(
				"gris.utils.google_maps.rotas_para_varios",
				return_value={"ok": False, "codigo": "permissao", "erro": "sem acesso"},
			),
		):
			r = seguranca.buscar_servicos(self.atividade)

		self.assertTrue(r["ok"])
		self.assertIn("linha reta", r["aviso"])
		self.assertTrue(r["plano"]["servicos"])
		self.assertTrue(all(s["duracao_min"] in (None, "", 0) for s in r["plano"]["servicos"]))

	def test_busca_que_falha_inteira_diz_o_motivo(self):
		falha = {"ok": False, "codigo": "permissao", "erro": "A chave do Google Maps não tem acesso."}
		with (
			patch("gris.utils.google_maps.disponivel", return_value=True),
			patch("gris.utils.google_maps.proximos", return_value=falha),
		):
			r = seguranca.buscar_servicos(self.atividade)

		self.assertEqual(r, {"ok": False, "erro": "A chave do Google Maps não tem acesso."})

	def test_hospital_de_referencia_sobrevive_a_nova_busca(self):
		r, _ = self._buscar()
		segundo = [s for s in r["plano"]["servicos"] if s["tipo"] == "Hospital"][1]
		seguranca.conferir_servico(self.atividade, segundo["name"], 1)
		seguranca.salvar_campos(self.atividade, {"hospital_referencia": segundo["name"]})

		r, _ = self._buscar()

		self.assertEqual(r["plano"]["hospital"]["name"], segundo["name"])
		self.assertFalse(r["plano"]["hospital"]["automatico"])

	def test_cnpj_invalido_volta_como_erro_e_nao_grava(self):
		seguranca.abrir_plano(self.atividade)

		r = seguranca.salvar_campos(
			self.atividade, {"empresa_nome": "Viação", "empresa_cnpj": "11.111.111/1111-11"}
		)

		self.assertIn("empresa_cnpj", r["erros"])
		doc = frappe.get_doc("Plano de Seguranca", self.atividade)
		self.assertEqual((doc.empresa_nome, doc.empresa_cnpj or ""), ("Viação", ""))

		r = seguranca.salvar_campos(self.atividade, {"empresa_cnpj": "11222333000181"})

		self.assertEqual(r["erros"], {})
		self.assertEqual(r["plano"]["transporte"]["empresa_cnpj"], "11.222.333/0001-81")

	def test_cnpj_invalido_pelo_doc_e_recusado(self):
		seguranca.abrir_plano(self.atividade)
		doc = frappe.get_doc("Plano de Seguranca", self.atividade)
		doc.empresa_cnpj = "123"

		with self.assertRaises(frappe.ValidationError):
			doc.save(ignore_permissions=True)

	def test_escotista_a_mao_so_sem_lista(self):
		seguranca.abrir_plano(self.atividade)
		with self.assertRaises(frappe.ValidationError):
			seguranca.salvar_contato(self.atividade, "escotistas", {"nome": "X", "telefone": "1"})

		abertura = self._atividade("ZZ Abertura", abertura_geral=1)
		r = seguranca.salvar_contato(abertura, "escotistas", {"nome": "", "telefone": ""})
		self.assertEqual(set(r["erros"]), {"nome", "telefone"})
		r = seguranca.salvar_contato(abertura, "escotistas", {"nome": "Chefe", "telefone": "(41) 90000-0020"})
		self.assertEqual([e["nome"] for e in r["plano"]["escotistas"]["itens"]], ["Chefe"])

	def test_risco_do_modelo_nao_e_excluido(self):
		plano = seguranca.abrir_plano(self.atividade)["plano"]

		with self.assertRaises(frappe.ValidationError):
			seguranca.remover_risco(self.atividade, plano["riscos"][0]["name"])

		r = seguranca.salvar_risco(self.atividade, {"risco": "Ponte estreita", "probabilidade": "Alta"})
		novo = next(x for x in r["plano"]["riscos"] if x["risco"] == "Ponte estreita")
		r = seguranca.remover_risco(self.atividade, novo["name"])
		self.assertNotIn("Ponte estreita", [x["risco"] for x in r["plano"]["riscos"]])

	def test_situacao_na_preparacao(self):
		self.assertEqual(
			seguranca.situacao_da_atividade(self.atividade)["texto"], "Plano ainda não preenchido"
		)

		seguranca.abrir_plano(self.atividade)

		self.assertEqual(seguranca.situacao_da_atividade(self.atividade)["estado"], "parcial")

	def test_apagar_a_atividade_apaga_o_plano(self):
		seguranca.abrir_plano(self.atividade)
		frappe.db.delete("Participante da Atividade", {"atividade": self.atividade})

		frappe.delete_doc("Calendario", self.atividade, ignore_permissions=True)

		self.assertFalse(frappe.db.exists("Plano de Seguranca", self.atividade))

	def test_pdf_sai_com_plano_vazio_e_com_plano_cheio(self):
		seguranca.abrir_plano(self.atividade)
		vazio = seguranca.gerar_pdf(self.atividade)
		self.assertTrue(vazio.startswith(b"%PDF"))

		self._buscar()
		seguranca.salvar_contato(self.atividade, "apoio", {"nome": "Caseiro <b>", "telefone": "1"})
		seguranca.salvar_campos(
			self.atividade,
			{"transporte_contratado": 1, "empresa_nome": "Viação & Cia", "empresa_cnpj": "11222333000181"},
		)
		cheio = seguranca.gerar_pdf(self.atividade)
		self.assertTrue(cheio.startswith(b"%PDF"))

		html = seguranca._render(seguranca.contexto_do_pdf(self.atividade))
		self.assertIn("Caseiro &lt;b&gt;", html)
		self.assertNotIn("Caseiro <b>", html)

	def test_exportar_sem_plano_avisa(self):
		frappe.set_user(VISUALIZADOR)

		with self.assertRaises(frappe.ValidationError):
			seguranca.exportar_plano(self.atividade)

	def test_pdf_nao_busca_recurso_externo(self):
		with self.assertRaises(ValueError):
			seguranca._url_fetcher("https://exemplo.com/rastreador.png")
		with self.assertRaises(ValueError):
			seguranca._url_fetcher("file:///etc/passwd")

	def test_busca_grava_a_natureza_dos_servicos_de_saude(self):
		r, _ = self._buscar()

		por_nome = {s["nome"]: s for s in r["plano"]["servicos"]}
		self.assertEqual(
			(por_nome["Hospital 0"]["natureza"], por_nome["Hospital 0"]["cnes"]), ("Público", "100")
		)
		self.assertEqual(por_nome["Hospital 1"]["natureza"], "Privado")
		self.assertEqual(por_nome["Hospital 2"]["natureza"], "")
		self.assertNotIn("Ministério da Saúde", r["aviso"])
		self.assertIn("Público", seguranca._render(seguranca.contexto_do_pdf(self.atividade)))

	def test_cnes_fora_do_ar_avisa_sem_derrubar_a_busca(self):
		self.cnes.side_effect = lambda lugares: ([{"natureza": "", "cnes": ""} for _x in lugares], True)

		r, _ = self._buscar()

		self.assertTrue(r["ok"])
		self.assertIn("Ministério da Saúde", r["aviso"])
		self.assertTrue(all(not s["natureza"] for s in r["plano"]["servicos"]))

	def test_erro_inesperado_no_cnes_nao_derruba_a_busca(self):
		self.cnes.side_effect = RuntimeError("bug")

		with patch("frappe.log_error") as log:
			r, _ = self._buscar()

		self.assertTrue(r["ok"])
		self.assertIn("Ministério da Saúde", r["aviso"])
		log.assert_called_once()

	def test_conferido_sem_natureza_ganha_a_do_cnes_e_manual_fica_como_esta(self):
		self.cnes.side_effect = lambda lugares: ([{"natureza": "", "cnes": ""} for _x in lugares], False)
		r, _ = self._buscar()
		por_nome = {s["nome"]: s for s in r["plano"]["servicos"]}
		seguranca.conferir_servico(self.atividade, por_nome["Hospital 0"]["name"], 1)
		seguranca.salvar_servico(
			self.atividade,
			{
				"name": por_nome["Hospital 1"]["name"],
				"tipo": "Hospital",
				"nome": "Hospital 1",
				"endereco": "Rua Teste, 1",
				"natureza": "Filantrópico",
			},
		)
		self.cnes.side_effect = _naturezas

		r, _ = self._buscar()

		por_nome = {s["nome"]: s for s in r["plano"]["servicos"]}
		self.assertEqual(por_nome["Hospital 0"]["natureza"], "Público")
		self.assertEqual(por_nome["Hospital 1"]["natureza"], "Filantrópico", "a escolha à mão vale")

	def test_natureza_a_mao_so_em_saude_e_so_valores_conhecidos(self):
		seguranca.abrir_plano(self.atividade)
		casos = [
			("Hospital", "Privado", "Privado"),
			("UBS", "Público", "Público"),
			("Bombeiros", "Público", ""),
			("Hospital", "Militar", ""),
		]
		for tipo, natureza, esperado in casos:
			with self.subTest(tipo=tipo, natureza=natureza):
				r = seguranca.salvar_servico(
					self.atividade, {"tipo": tipo, "nome": f"ZZ {tipo} {natureza}", "natureza": natureza}
				)
				linha = next(s for s in r["plano"]["servicos"] if s["nome"] == f"ZZ {tipo} {natureza}")
				self.assertEqual(linha["natureza"], esperado)

	def test_corrigir_a_natureza_tira_o_codigo_do_cnes(self):
		r, _ = self._buscar()
		h0 = next(s for s in r["plano"]["servicos"] if s["nome"] == "Hospital 0")

		r = seguranca.salvar_servico(
			self.atividade,
			{
				"name": h0["name"],
				"tipo": "Hospital",
				"nome": "Hospital 0",
				"endereco": "Rua Teste, 1",
				"natureza": "Privado",
			},
		)

		h0 = next(s for s in r["plano"]["servicos"] if s["nome"] == "Hospital 0")
		self.assertEqual((h0["natureza"], h0["cnes"]), ("Privado", ""))
