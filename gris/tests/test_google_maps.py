# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Cliente do Google Maps: payloads, field masks, erros como dado e limite diário.

Nenhum teste fala com o Google: `requests` é sempre substituído.
"""

from unittest import TestCase
from unittest.mock import MagicMock, patch

import frappe
import requests
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from gris.api.atividades import mapas
from gris.utils import google_maps

PLACE_ID = "ChIJ-teste-0123456789"


def _resposta(json=None, status=200):
	r = MagicMock()
	r.status_code = status
	r.json.return_value = json if json is not None else {}
	return r


LUGAR = {
	"id": PLACE_ID,
	"displayName": {"text": "Sítio Recanto Exemplo"},
	"formattedAddress": "Estrada do Exemplo, km 12 - Campo Largo - PR, Brasil",
	"location": {"latitude": -25.4, "longitude": -49.5},
	"addressComponents": [
		{"longText": "Campo Largo", "shortText": "Campo Largo", "types": ["administrative_area_level_2"]},
		{"longText": "Paraná", "shortText": "PR", "types": ["administrative_area_level_1"]},
	],
}


class TestServeComo(TestCase):
	"""Casos tirados de buscas reais (dez/2026): a etiqueta do Google é escolhida pelo próprio lugar."""

	def _serve(self, servico, nome, primario, tipos):
		return google_maps.serve_como(
			servico, {"displayName": {"text": nome}, "primaryType": primario, "types": tipos}
		)

	def test_bombeiros(self):
		gov = ["government_office", "point_of_interest", "service", "establishment"]
		self.assertTrue(
			self._serve("Bombeiros", "Estação de Bombeiros Exemplo", "fire_station", ["fire_station", *gov])
		)
		self.assertFalse(
			self._serve(
				"Bombeiros", "Laudo de Ar Condicionado", "service", ["corporate_office", "fire_station", *gov]
			)
		)
		self.assertFalse(
			self._serve(
				"Bombeiros", "Exemplo Serviços Empresariais", "consultant", ["fire_station", "consultant"]
			)
		)
		self.assertFalse(
			self._serve(
				"Bombeiros", "Assessoria Contra Incêndio", "fire_station", ["fire_station", "supplier"]
			)
		)
		self.assertFalse(
			self._serve(
				"Bombeiros", "Grupo Exemplo", "fire_station", ["fire_station", "medical_clinic", "health"]
			)
		)

	def test_policia(self):
		self.assertTrue(
			self._serve(
				"Delegacia",
				"17º Distrito Policial",
				"local_government_office",
				["local_government_office", "police"],
			)
		)
		self.assertTrue(
			self._serve("Delegacia", "Guarda Civil Metropolitana", "police", ["police", "establishment"])
		)
		self.assertFalse(self._serve("Delegacia", "Segurança Privada Exemplo", "police", ["police"]))
		self.assertFalse(
			self._serve("Delegacia", "Prefeitura Exemplo", "city_hall", ["city_hall", "government_office"])
		)

	def test_hospital(self):
		self.assertTrue(
			self._serve("Hospital", "Instituto Exemplo", "general_hospital", ["general_hospital", "hospital"])
		)
		self.assertTrue(
			self._serve("Hospital", "Hospital Dia Exemplo", "hospital", ["hospital", "medical_clinic"])
		)
		self.assertTrue(self._serve("Hospital", "Santa Casa de Exemplo", "hospital", ["hospital", "health"]))
		self.assertFalse(self._serve("Hospital", "Neurologista", "hospital", ["hospital", "health"]))
		self.assertFalse(
			self._serve(
				"Hospital",
				"Exemplo Diagnósticos Medicina do Trabalho",
				"medical_center",
				["medical_center", "hospital"],
			)
		)
		self.assertFalse(
			self._serve(
				"Hospital",
				"Pneumologia Infantil",
				"educational_institution",
				["educational_institution", "hospital"],
			)
		)
		self.assertFalse(
			self._serve(
				"Hospital", "Hospital Veterinário Exemplo", "veterinary_care", ["veterinary_care", "hospital"]
			)
		)

	def test_upa_e_ubs(self):
		self.assertTrue(self._serve("UPA", "UPA Vila Exemplo", "service", ["health", "establishment"]))
		self.assertTrue(
			self._serve(
				"UPA", "Pronto Socorro do Hospital Exemplo", "service", ["general_hospital", "hospital"]
			)
		)
		self.assertFalse(self._serve("UPA", "Pronto Socorro 24 horas", "dentist", ["dentist", "health"]))
		self.assertTrue(
			self._serve("UBS", "Posto Municipal da Saúde", "government_office", ["government_office"])
		)
		self.assertTrue(
			self._serve("UBS", "AMA UBS Integrada Exemplo", "medical_clinic", ["medical_clinic", "health"])
		)
		self.assertFalse(self._serve("UBS", "Farmácia UBS Exemplo", "pharmacy", ["pharmacy", "health"]))
		self.assertFalse(
			self._serve("UBS", "Clínica Exemplo", "medical_clinic", ["medical_clinic", "health"])
		)


class TestGoogleMaps(FrappeTestCase):
	def setUp(self):
		frappe.db.set_single_value(
			google_maps.DOCTYPE,
			{
				"habilitar_google_maps": 1,
				"limite_diario_chamadas": 0,
				"chamadas_hoje": 0,
				"chamadas_dia": today(),
				"ultimo_erro": "",
			},
		)
		chave = patch("gris.utils.google_maps._chave_servidor", return_value="chave-de-teste")
		self.addCleanup(chave.stop)
		chave.start()

	def tearDown(self):
		frappe.db.rollback()

	# ---------------------------------------------------------------- payloads

	@patch("gris.utils.google_maps.requests.post")
	def test_autocomplete_monta_payload_e_le_sugestoes(self, post):
		post.return_value = _resposta(
			{
				"suggestions": [
					{
						"placePrediction": {
							"placeId": PLACE_ID,
							"text": {"text": "Recanto Exemplo, Campo Largo"},
							"structuredFormat": {
								"mainText": {"text": "Recanto Exemplo"},
								"secondaryText": {"text": "Campo Largo - PR"},
							},
						}
					},
					{"queryPrediction": {"text": {"text": "recanto"}}},
				]
			}
		)

		r = google_maps.autocompletar("Recanto Ex", "sessao-0123456789", (-25.43, -49.27))

		self.assertTrue(r["ok"])
		self.assertEqual(
			r["sugestoes"],
			[{"place_id": PLACE_ID, "titulo": "Recanto Exemplo", "detalhe": "Campo Largo - PR"}],
		)
		url = post.call_args.args[0]
		corpo = post.call_args.kwargs["json"]
		cabecalhos = post.call_args.kwargs["headers"]
		self.assertEqual(url, google_maps.URL_AUTOCOMPLETE)
		self.assertEqual(corpo["input"], "Recanto Ex")
		self.assertEqual(corpo["sessionToken"], "sessao-0123456789")
		self.assertEqual(corpo["includedRegionCodes"], ["br"])
		self.assertEqual(corpo["locationBias"]["circle"]["center"], {"latitude": -25.43, "longitude": -49.27})
		self.assertEqual(cabecalhos["X-Goog-Api-Key"], "chave-de-teste")
		self.assertIn("suggestions.placePrediction.placeId", cabecalhos["X-Goog-FieldMask"])
		self.assertEqual(post.call_args.kwargs["timeout"], google_maps.TIMEOUT)

	@patch("gris.utils.google_maps.requests.post")
	def test_autocomplete_ignora_sessao_invalida_e_texto_curto(self, post):
		post.return_value = _resposta({"suggestions": []})

		self.assertEqual(google_maps.autocompletar("ab"), {"ok": True, "sugestoes": []})
		post.assert_not_called()

		google_maps.autocompletar("Rua das Flores", "x; drop")
		self.assertNotIn("sessionToken", post.call_args.kwargs["json"])

	@patch("gris.utils.google_maps.requests.get")
	def test_detalhar_usa_field_mask_e_extrai_cidade_e_uf(self, get):
		get.return_value = _resposta(LUGAR)

		r = google_maps.detalhar(PLACE_ID, "sessao-0123456789")

		self.assertTrue(r["ok"])
		self.assertEqual(r["lugar"]["cidade"], "Campo Largo")
		self.assertEqual(r["lugar"]["uf"], "PR")
		self.assertEqual(r["lugar"]["latitude"], -25.4)
		self.assertEqual(get.call_args.args[0], google_maps.URL_LUGAR.format(place_id=PLACE_ID))
		self.assertEqual(
			get.call_args.kwargs["headers"]["X-Goog-FieldMask"],
			"id,formattedAddress,location,addressComponents,displayName",
		)
		self.assertEqual(get.call_args.kwargs["params"]["sessionToken"], "sessao-0123456789")

	@patch("gris.utils.google_maps.requests.get")
	def test_detalhar_recusa_place_id_estranho_sem_chamar(self, get):
		r = google_maps.detalhar("../../etc")

		self.assertFalse(r["ok"])
		get.assert_not_called()

	@patch("gris.utils.google_maps.requests.post")
	def test_rota_le_distancia_e_duracao(self, post):
		post.return_value = _resposta({"routes": [{"distanceMeters": 38420, "duration": "3121s"}]})

		r = google_maps.rota((-25.43, -49.27), (-25.4, -49.5))

		self.assertEqual(r, {"ok": True, "distancia_km": 38.4, "duracao_min": 53})
		self.assertEqual(post.call_args.args[0], google_maps.URL_ROTA)
		self.assertEqual(
			post.call_args.kwargs["headers"]["X-Goog-FieldMask"], "routes.distanceMeters,routes.duration"
		)
		self.assertEqual(post.call_args.kwargs["json"]["travelMode"], "DRIVE")

	@patch("gris.utils.google_maps.requests.post")
	def test_matriz_devolve_na_ordem_dos_destinos(self, post):
		post.return_value = _resposta(
			[
				{
					"originIndex": 0,
					"destinationIndex": 1,
					"distanceMeters": 2000,
					"duration": "300s",
					"condition": "ROUTE_EXISTS",
				},
				{"originIndex": 0, "destinationIndex": 0, "condition": "ROUTE_NOT_FOUND"},
			]
		)

		r = google_maps.rotas_para_varios((0.1, 0.1), [(0.2, 0.2), (0.3, 0.3)])

		self.assertEqual(r["rotas"], [None, {"distancia_km": 2.0, "duracao_min": 5}])
		self.assertEqual(len(post.call_args.kwargs["json"]["destinations"]), 2)

	@patch("gris.utils.google_maps.requests.post")
	def test_matriz_negada_calcula_rota_por_rota(self, post):
		# Caso real do dev.gris: Routes API liberada, mas computeRouteMatrix volta 403.
		negada = _resposta(
			[
				{
					"error": {
						"message": "Permission denied on the service.",
						"details": [
							{"reason": "ACCESS_DENIED", "metadata": {"service": "routes.googleapis.com"}}
						],
					}
				}
			],
			status=403,
		)
		post.side_effect = [
			negada,
			_resposta({"routes": [{"distanceMeters": 4700, "duration": "840s"}]}),
			_resposta({}),
			_resposta({"routes": [{"distanceMeters": 12200, "duration": "1860s"}]}),
		]

		r = google_maps.rotas_para_varios((0.1, 0.1), [(0.2, 0.2), (0.3, 0.3), (0.4, 0.4)])

		self.assertEqual(
			r,
			{
				"ok": True,
				"rotas": [
					{"distancia_km": 4.7, "duracao_min": 14},
					None,
					{"distancia_km": 12.2, "duracao_min": 31},
				],
			},
		)
		self.assertEqual([c.args[0] for c in post.call_args_list[1:]], [google_maps.URL_ROTA] * 3)
		self.assertIn("ACCESS_DENIED", frappe.db.get_single_value(google_maps.DOCTYPE, "ultimo_erro") or "")

	@patch("gris.utils.google_maps.requests.post")
	def test_sem_nenhuma_rota_devolve_a_falha_da_matriz(self, post):
		post.return_value = _resposta({"error": {"message": "Permission denied"}}, status=403)

		r = google_maps.rotas_para_varios((0.1, 0.1), [(0.2, 0.2), (0.3, 0.3)])

		self.assertEqual(r["codigo"], "permissao")
		# Matriz e a primeira rota: na primeira recusa da rota avulsa já desiste.
		self.assertEqual(post.call_count, 2)

	@patch("gris.utils.google_maps.requests.post")
	def test_proximos_por_tipo_restringe_ao_raio(self, post):
		hospital = dict(
			LUGAR,
			displayName={"text": "Hospital Exemplo"},
			primaryType="general_hospital",
			types=["general_hospital", "hospital", "health"],
			nationalPhoneNumber="(41) 3333-0000",
		)
		post.return_value = _resposta({"places": [hospital]})

		r = google_maps.proximos(-25.4, -49.5, "Hospital", raio_km=10)

		corpo = post.call_args.kwargs["json"]
		self.assertEqual(post.call_args.args[0], google_maps.URL_BUSCA_PROXIMOS)
		self.assertEqual(corpo["includedTypes"], ["hospital"])
		self.assertEqual(corpo["locationRestriction"]["circle"]["radius"], 10000.0)
		self.assertEqual(r["lugares"][0]["telefone"], "(41) 3333-0000")
		self.assertEqual(r["lugares"][0]["tipo"], "Hospital")

	@patch("gris.utils.google_maps.requests.post")
	def test_proximos_por_texto_filtra_quem_fica_fora_do_raio(self, post):
		upa = dict(
			LUGAR,
			displayName={"text": "UPA Exemplo"},
			primaryType="medical_clinic",
			types=["medical_clinic", "health"],
		)
		longe = dict(upa, id="ChIJ-longe-0123456789", location={"latitude": -23.5, "longitude": -46.6})
		post.return_value = _resposta({"places": [longe, upa]})

		r = google_maps.proximos(-25.4, -49.5, "UPA", raio_km=15)

		self.assertEqual(post.call_args.args[0], google_maps.URL_BUSCA_TEXTO)
		self.assertEqual(post.call_args.kwargs["json"]["textQuery"], "UPA 24h")
		self.assertEqual([lugar["place_id"] for lugar in r["lugares"]], [PLACE_ID])

	@patch("gris.utils.google_maps.requests.post")
	def test_proximos_tira_o_que_nao_e_servico_e_o_cadastro_repetido(self, post):
		def lugar(i, nome, primario, tipos):
			return dict(
				LUGAR,
				id=f"ChIJ-{i}-0123456789",
				displayName={"text": nome},
				primaryType=primario,
				types=tipos,
				formattedAddress="Rua Exemplo, 1",
			)

		gov = ["government_office", "point_of_interest", "service", "establishment"]
		post.return_value = _resposta(
			{
				"places": [
					lugar(1, "Posto de Bombeiros Exemplo", "fire_station", ["fire_station", *gov]),
					lugar(
						2,
						"Laudo do Ar Condicionado Exemplo",
						"service",
						["corporate_office", "fire_station", *gov],
					),
					lugar(
						3,
						"Laudo do Ar Condicionado Exemplo",
						"service",
						["corporate_office", "fire_station", *gov],
					),
					lugar(4, "Posto de Bombeiros Exemplo", "fire_station", ["fire_station", *gov]),
				]
			}
		)

		r = google_maps.proximos(-25.4, -49.5, "Bombeiros", raio_km=15)

		self.assertEqual(post.call_args.kwargs["json"]["maxResultCount"], 20)
		self.assertEqual([lugar["nome"] for lugar in r["lugares"]], ["Posto de Bombeiros Exemplo"])

	def test_proximos_recusa_tipo_desconhecido(self):
		self.assertEqual(google_maps.proximos(0.1, 0.1, "Pizzaria", 15)["codigo"], "parametro")

	# ---------------------------------------------------------------- falhas como dado

	@patch("gris.utils.google_maps.requests.post")
	def test_erro_http_vira_dado_e_fica_registrado(self, post):
		post.return_value = _resposta({"error": {"message": "API key not valid"}}, status=403)

		r = google_maps.autocompletar("Rua das Flores")

		# 403 é chave sem acesso (inválida ou sem a API liberada): o texto pede o administrador.
		self.assertEqual(r["codigo"], "permissao")
		self.assertIn("API key not valid", frappe.db.get_single_value(google_maps.DOCTYPE, "ultimo_erro"))

	@patch("gris.utils.google_maps.requests.post", side_effect=requests.Timeout())
	def test_timeout_vira_dado(self, _post):
		self.assertEqual(google_maps.rota((0.1, 0.1), (0.2, 0.2))["codigo"], "timeout")

	@patch("gris.utils.google_maps.requests.post")
	def test_resposta_vazia(self, post):
		post.return_value = _resposta({})

		self.assertEqual(google_maps.rota((0.1, 0.1), (0.2, 0.2))["codigo"], "vazio")
		self.assertEqual(google_maps.geocodificar("Rua das Flores, 100")["codigo"], "vazio")
		self.assertEqual(google_maps.autocompletar("Rua das Flores"), {"ok": True, "sugestoes": []})

	@patch("gris.utils.google_maps.requests.post")
	def test_sem_chave_nao_chama_o_google(self, post):
		with patch("gris.utils.google_maps._chave_servidor", return_value=""):
			r = google_maps.autocompletar("Rua das Flores")
			self.assertFalse(google_maps.disponivel())

		self.assertEqual(r["codigo"], "sem_chave")
		post.assert_not_called()

	@patch("gris.utils.google_maps.requests.post")
	def test_desligado_nao_chama_o_google(self, post):
		frappe.db.set_single_value(google_maps.DOCTYPE, "habilitar_google_maps", 0)

		self.assertEqual(google_maps.rota((0.1, 0.1), (0.2, 0.2))["codigo"], "sem_chave")
		post.assert_not_called()

	# ---------------------------------------------------------------- limite diário

	@patch("gris.utils.google_maps.requests.post")
	def test_para_no_limite_diario(self, post):
		post.return_value = _resposta({"routes": [{"distanceMeters": 1000, "duration": "60s"}]})
		frappe.db.set_single_value(google_maps.DOCTYPE, "limite_diario_chamadas", 2)

		resultados = [google_maps.rota((0.1, 0.1), (0.2, 0.2)) for _ in range(3)]

		self.assertEqual([r["ok"] for r in resultados], [True, True, False])
		self.assertEqual(resultados[2]["codigo"], "limite")
		self.assertEqual(post.call_count, 2)
		self.assertEqual(google_maps.configuracao().chamadas_hoje, 2)

	@patch("gris.utils.google_maps.requests.post")
	def test_contador_zera_na_virada_do_dia(self, post):
		post.return_value = _resposta({"routes": [{"distanceMeters": 1000, "duration": "60s"}]})
		frappe.db.set_single_value(
			google_maps.DOCTYPE,
			{"limite_diario_chamadas": 2, "chamadas_hoje": 2, "chamadas_dia": add_days(today(), -1)},
		)

		self.assertTrue(google_maps.rota((0.1, 0.1), (0.2, 0.2))["ok"])
		self.assertEqual(google_maps.configuracao().chamadas_hoje, 1)


class TestLinksEMapas(FrappeTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_links_com_coordenadas_e_place_id(self):
		links = mapas.links_externos(-25.4, -49.5, PLACE_ID)

		self.assertEqual(
			links["google_maps"],
			f"https://www.google.com/maps/search/?api=1&query=-25.4000000%2C-49.5000000&query_place_id={PLACE_ID}",
		)
		self.assertEqual(links["waze"], "https://waze.com/ul?ll=-25.4000000,-49.5000000&navigate=yes")

	def test_links_sem_coordenadas_usam_o_texto(self):
		links = mapas.links_externos(None, None, None, "Parque Exemplo, portaria")

		self.assertIn("query=Parque+Exemplo%2C+portaria", links["google_maps"])
		self.assertIn("q=Parque%20Exemplo%2C%20portaria", links["waze"])
		self.assertEqual(mapas.links_externos(), {})

	def test_coordenadas_fora_da_faixa_nao_valem(self):
		self.assertFalse(mapas.tem_coordenadas(91, 10))
		self.assertFalse(mapas.tem_coordenadas(0, 0))
		self.assertFalse(mapas.tem_coordenadas("", 1))
		self.assertTrue(mapas.tem_coordenadas(-25.4, -49.5))

	def test_endereco_da_uel(self):
		self.assertEqual(
			mapas.endereco_da_uel(
				{
					"rua": "Rua Exemplo",
					"numero": "100",
					"bairro": "Centro",
					"cidade": "Curitiba",
					"uf": "PR",
					"cep": "80000-000",
				}
			),
			"Rua Exemplo, 100, Centro, Curitiba - PR, 80000-000",
		)

	@patch("gris.utils.google_maps.rota", return_value={"ok": True, "distancia_km": 12.5, "duracao_min": 20})
	@patch("gris.api.atividades.mapas.origem_da_sede", return_value=(-25.43, -49.27))
	@patch("gris.api.atividades.mapas.enfileirar_rota_da_sede")
	@patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario")
	def test_rota_da_sede_grava_sem_mudar_a_versao(self, _aviso, enfileirar, _origem, rota):
		doc = frappe.get_doc(
			{
				"doctype": "Calendario",
				"atividade": "ZZ Rota",
				"inicio": "2027-03-13 08:00:00",
				"termino": "2027-03-13 18:00:00",
				"todo_o_grupo": 1,
				"endereco": "Estrada do Exemplo, km 12",
				"place_id": PLACE_ID,
				"latitude": -25.4,
				"longitude": -49.5,
			}
		).insert(ignore_permissions=True)
		enfileirar.assert_called_once_with(doc.name)
		modificado = frappe.db.get_value("Calendario", doc.name, "modified")

		mapas.calcular_rota_da_sede(doc.name)

		gravado = frappe.db.get_value(
			"Calendario", doc.name, ["distancia_sede_km", "duracao_sede_min", "modified"], as_dict=True
		)
		self.assertEqual((gravado.distancia_sede_km, gravado.duracao_sede_min), (12.5, 20))
		self.assertEqual(gravado.modified, modificado)
		rota.assert_called_once_with((-25.43, -49.27), (-25.4, -49.5))

	@patch("gris.api.atividades.mapas.enfileirar_rota_da_sede")
	@patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario")
	def test_mudar_o_endereco_apaga_a_rota_antiga_e_recalcula(self, _aviso, enfileirar):
		doc = frappe.get_doc(
			{
				"doctype": "Calendario",
				"atividade": "ZZ Rota 2",
				"inicio": "2027-03-13 08:00:00",
				"termino": "2027-03-13 18:00:00",
				"todo_o_grupo": 1,
				"place_id": PLACE_ID,
				"latitude": -25.4,
				"longitude": -49.5,
				"distancia_sede_km": 12.5,
				"rota_calculada_em": "2027-01-01 10:00:00",
			}
		).insert(ignore_permissions=True)
		enfileirar.reset_mock()

		doc.descricao = "Só a descrição"
		doc.save(ignore_permissions=True)
		enfileirar.assert_not_called()

		doc.latitude, doc.longitude = -25.5, -49.6
		doc.save(ignore_permissions=True)
		self.assertIsNone(doc.distancia_sede_km)
		enfileirar.assert_called_once_with(doc.name)

	@patch("gris.utils.google_maps.geocodificar")
	def test_geocodificar_sede_e_idempotente(self, geocodificar):
		frappe.db.set_single_value(
			"Definicao da UEL",
			{"rua": "Rua Exemplo", "numero": "100", "latitude": -25.43, "longitude": -49.27},
		)

		self.assertTrue(mapas.geocodificar_sede()["pulado"])
		geocodificar.assert_not_called()

	@patch("gris.utils.google_maps.geocodificar")
	def test_geocodificar_sede_grava_coordenadas_e_cidade(self, geocodificar):
		geocodificar.return_value = {"ok": True, "lugar": google_maps.lugar_do_google(LUGAR)}
		frappe.db.set_single_value(
			"Definicao da UEL",
			{
				"rua": "Rua Exemplo",
				"numero": "100",
				"cidade": "",
				"uf": "",
				"latitude": None,
				"longitude": None,
			},
		)

		with patch("gris.api.atividades.mapas.enfileirar_rotas_das_atividades") as rotas:
			self.assertTrue(mapas.geocodificar_sede()["ok"])
		# Quem já tinha endereço ganha a distância agora que a sede tem ponto.
		rotas.assert_called_once_with()
		uel = frappe.db.get_singles_dict("Definicao da UEL")
		self.assertEqual((uel.cidade, uel.uf), ("Campo Largo", "PR"))
		self.assertAlmostEqual(float(uel.latitude), -25.4)

	@patch("gris.api.atividades.mapas.calcular_rota_da_sede", return_value={"ok": True})
	@patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario")
	@patch("gris.api.atividades.mapas.enfileirar_rota_da_sede")
	def test_recalcular_rotas_so_das_proximas_com_ponto(self, _enfileirar, _aviso, calcular):
		def criar(nome, dia, com_ponto):
			ponto = {"place_id": PLACE_ID, "latitude": -25.4, "longitude": -49.5} if com_ponto else {}
			return (
				frappe.get_doc(
					{
						"doctype": "Calendario",
						"atividade": nome,
						"inicio": f"{dia} 08:00:00",
						"termino": f"{dia} 18:00:00",
						"todo_o_grupo": 1,
						**ponto,
					}
				)
				.insert(ignore_permissions=True)
				.name
			)

		proxima = criar("ZZ Rota próxima", add_days(today(), 10), True)
		criar("ZZ Rota sem ponto", add_days(today(), 10), False)
		criar("ZZ Rota passada", add_days(today(), -10), True)

		mapas.recalcular_rotas_das_atividades()

		chamadas = [c.args[0] for c in calcular.call_args_list]
		self.assertIn(proxima, chamadas)
		self.assertEqual(
			set(chamadas)
			& set(frappe.get_all("Calendario", {"atividade": ["like", "ZZ Rota%"]}, pluck="name")),
			{proxima},
		)


class TestRaioDeBusca(FrappeTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_raio_vem_de_configuracoes_de_atividades_com_padrao(self):
		from gris.gris.doctype.configuracoes_de_atividades.configuracoes_de_atividades import raio_de_busca_km

		frappe.db.delete("Singles", {"doctype": "Configuracoes de Atividades", "field": "raio_busca_km"})
		self.assertEqual(raio_de_busca_km(), 15)
		frappe.db.set_single_value("Configuracoes de Atividades", "raio_busca_km", 30)
		self.assertEqual(raio_de_busca_km(), 30)

	def test_raio_fora_da_faixa_e_recusado(self):
		doc = frappe.get_single("Configuracoes de Atividades")
		doc.raio_busca_km = 80
		with self.assertRaises(frappe.ValidationError):
			doc.validate()
