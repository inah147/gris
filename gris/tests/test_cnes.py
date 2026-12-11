# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Natureza dos serviços de saúde pelo CNES: código, casamento com o Google e falhas."""

from unittest import TestCase
from unittest.mock import MagicMock, patch

import requests

from gris.utils import cnes


def _estabelecimento(nome, lat, lng, natureza="1031", codigo="1234567", **campos):
	return {
		"codigo_cnes": codigo,
		"nome_fantasia": nome,
		"nome_razao_social": "",
		"descricao_natureza_juridica_estabelecimento": natureza,
		"latitude_estabelecimento_decimo_grau": lat,
		"longitude_estabelecimento_decimo_grau": lng,
		"codigo_motivo_desabilitacao_estabelecimento": None,
		**campos,
	}


def _lugar(nome, tipo="Hospital", lat=-23.5843, lng=-46.6115, cidade="São Paulo", uf="SP"):
	return {"tipo": tipo, "nome": nome, "latitude": lat, "longitude": lng, "cidade": cidade, "uf": uf}


class TestNatureza(TestCase):
	def test_codigos_da_concla(self):
		casos = {
			"1031": "Público",  # município
			"1023": "Público",  # estado
			"2011": "Público",  # empresa pública (Ebserh)
			"2038": "Público",  # economia mista (Grupo Conceição)
			"2062": "Privado",  # limitada
			"2054": "Privado",  # S.A. fechada
			"4014": "Privado",  # pessoa física
			"3999": "Filantrópico",  # associação privada
			"3069": "Filantrópico",  # fundação privada
			"": "",
			"abc": "",
			"5010": "",
		}
		for codigo, esperado in casos.items():
			with self.subTest(codigo=codigo):
				self.assertEqual(cnes.natureza_do_codigo(codigo), esperado)

	def test_sigla_do_sus_no_nome_basta(self):
		self.assertTrue(cnes.publico_pelo_nome(_lugar("UPA Vila Exemplo", "UPA")))
		self.assertTrue(cnes.publico_pelo_nome(_lugar("UBS Jardim Exemplo", "UBS")))
		self.assertTrue(cnes.publico_pelo_nome(_lugar("Unidade Básica de Saúde Centro", "UBS")))
		# "Pronto atendimento" e "centro de saúde" também são nome de clínica particular.
		self.assertFalse(cnes.publico_pelo_nome(_lugar("Pronto Atendimento Exemplo", "UPA")))
		self.assertFalse(cnes.publico_pelo_nome(_lugar("Centro de Saúde Integrada", "UBS")))
		# Hospital nunca é público só pelo nome.
		self.assertFalse(cnes.publico_pelo_nome(_lugar("Hospital Municipal Exemplo")))


class TestCasar(TestCase):
	def test_mais_perto_com_nome_em_comum(self):
		# Caso real: o "Ipiranga" do nome aparece nos dois; vence o que está no mesmo ponto.
		achado = cnes.casar(
			_lugar("Hospital Ipiranga"),
			[
				_estabelecimento("HOSPITAL SAO CAMILO IPIRANGA", -23.5830, -46.6120, "3999", "2"),
				_estabelecimento(
					"UNIDADE DE GESTAO ASSISTENCIAL II HOSPITAL IPIRANGA", -23.5843, -46.6115, "1023", "1"
				),
			],
		)
		self.assertEqual(achado["codigo_cnes"], "1")

	def test_sem_nome_em_comum_nao_casa_mesmo_ao_lado(self):
		self.assertIsNone(
			cnes.casar(
				_lugar("Hospital Pro Fraturas"), [_estabelecimento("HOSPITAL GREEN HILL", -23.5843, -46.6116)]
			)
		)

	def test_longe_demais_nao_casa(self):
		# ~1 km ao norte: mesmo nome, outro endereço.
		self.assertIsNone(
			cnes.casar(_lugar("Hospital Exemplo"), [_estabelecimento("HOSPITAL EXEMPLO", -23.5753, -46.6115)])
		)

	def test_nome_so_com_palavras_comuns_nao_casa(self):
		self.assertIsNone(
			cnes.casar(
				_lugar("Hospital Municipal"), [_estabelecimento("HOSPITAL MUNICIPAL", -23.5843, -46.6115)]
			)
		)

	def test_empate_com_naturezas_diferentes_fica_sem(self):
		self.assertIsNone(
			cnes.casar(
				_lugar("Hospital Exemplo"),
				[
					_estabelecimento("HOSPITAL EXEMPLO", -23.5843, -46.6115, "1031"),
					_estabelecimento("HOSPITAL EXEMPLO ALA PRIVADA", -23.5844, -46.6115, "2062"),
				],
			)
		)

	def test_desativado_nao_conta(self):
		self.assertIsNone(
			cnes.casar(
				_lugar("Hospital de Campanha Exemplo"),
				[
					_estabelecimento(
						"HOSPITAL DE CAMPANHA EXEMPLO",
						-23.5843,
						-46.6115,
						codigo_motivo_desabilitacao_estabelecimento="01",
					)
				],
			)
		)

	def test_casa_pela_razao_social(self):
		estab = _estabelecimento("", -23.5843, -46.6115, "3999")
		estab["nome_razao_social"] = "SOCIEDADE BENEFICENTE EXEMPLAR"
		self.assertIsNotNone(cnes.casar(_lugar("Hospital Exemplar"), [estab]))


def _resposta(json):
	r = MagicMock()
	r.json.return_value = json
	r.raise_for_status.return_value = None
	return r


class TestClassificar(TestCase):
	def _get(self, url, params=None, timeout=None):
		if "ibge" in url:
			return _resposta(
				[{"id": 3550308, "nome": "São Paulo"}, {"id": 3548807, "nome": "São Caetano do Sul"}]
			)
		self.pedidos.append(params)
		if params["codigo_municipio"] == "355030" and params["codigo_tipo_unidade"] == 5:
			pagina = params["offset"] // cnes.POR_PAGINA
			if pagina == 0:
				# Página cheia (20) obriga a pedir a seguinte.
				cheia = [_estabelecimento(f"OUTRO {i}", -23.0, -46.0) for i in range(19)]
				return _resposta(
					{
						"estabelecimentos": [
							*cheia,
							_estabelecimento("HOSPITAL IPIRANGA", -23.5843, -46.6115, "1023", "77"),
						]
					}
				)
			if pagina == 1:
				return _resposta(
					{
						"estabelecimentos": [
							_estabelecimento("HOSPITAL SAO CAMILO", -23.5830, -46.6120, "3999", "88")
						]
					}
				)
		return _resposta({"estabelecimentos": []})

	def setUp(self):
		self.pedidos = []

	def test_classifica_pelo_cnes_e_pelo_nome(self):
		lugares = [
			_lugar("Hospital Ipiranga"),
			_lugar("Hospital São Camilo - Unidade Ipiranga", lat=-23.5830, lng=-46.6120),
			_lugar("Hospital Desconhecido", lat=-23.5900, lng=-46.6000),
			_lugar("UPA Vila Exemplo", "UPA"),
			_lugar("Centro de Saúde Integrada", "UBS"),
			_lugar("Bombeiros Exemplo", "Bombeiros"),
		]
		with patch("gris.utils.cnes.requests.get", side_effect=self._get):
			saida, falhou = cnes.classificar(lugares)

		self.assertFalse(falhou)
		self.assertEqual(
			saida,
			[
				{"natureza": "Público", "cnes": "77"},
				{"natureza": "Filantrópico", "cnes": "88"},
				{"natureza": "", "cnes": ""},
				{"natureza": "Público", "cnes": ""},
				{"natureza": "", "cnes": ""},
				{"natureza": "", "cnes": ""},
			],
		)
		self.assertTrue(all(p["codigo_municipio"] == "355030" for p in self.pedidos))
		self.assertNotIn(1, {p["codigo_tipo_unidade"] for p in self.pedidos}, "UBS não é baixada")

	def test_sem_nada_para_consultar_nao_chama_ninguem(self):
		with patch("gris.utils.cnes.requests.get") as get:
			saida, falhou = cnes.classificar([_lugar("UPA Centro", "UPA"), _lugar("Delegacia", "Delegacia")])

		get.assert_not_called()
		self.assertEqual([s["natureza"] for s in saida], ["Público", ""])
		self.assertFalse(falhou)

	def test_cnes_fora_do_ar_avisa_e_nao_inventa(self):
		def _get(url, params=None, timeout=None):
			if "ibge" in url:
				return _resposta([{"id": 3550308, "nome": "São Paulo"}])
			raise requests.ConnectionError("fora do ar")

		with patch("gris.utils.cnes.requests.get", side_effect=_get):
			saida, falhou = cnes.classificar([_lugar("Hospital Ipiranga"), _lugar("UPA Centro", "UPA")])

		self.assertTrue(falhou)
		self.assertEqual([s["natureza"] for s in saida], ["", "Público"])

	def test_ibge_fora_do_ar_avisa(self):
		with patch("gris.utils.cnes.requests.get", side_effect=requests.Timeout()):
			saida, falhou = cnes.classificar([_lugar("Hospital Ipiranga")])

		self.assertTrue(falhou)
		self.assertEqual(saida, [{"natureza": "", "cnes": ""}])

	def test_cidade_que_o_ibge_nao_conhece_fica_sem(self):
		with patch("gris.utils.cnes.requests.get", side_effect=self._get):
			saida, falhou = cnes.classificar([_lugar("Hospital Ipiranga", cidade="Cidade Inventada")])

		self.assertEqual(saida, [{"natureza": "", "cnes": ""}])
		self.assertFalse(falhou)
		self.assertEqual(self.pedidos, [])
