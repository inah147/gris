# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Mural de recados gerais: quem vê, quem gerencia e o envio pelo WhatsApp.

Os critérios (CA-xx) estão em docs/specs/recados-gerais/spec.md.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from gris.api.portal_access import user_has_access
from gris.api.recados import envio, gestao
from gris.api.recados.constantes import RECADO_DOCTYPE, SETTINGS_DOCTYPE
from gris.api.recados.mural import recados_no_ar, recados_visiveis
from gris.api.recados.publico import destinatarios_individuais, perfil_do_usuario

DOMINIO = "recados.teste.gris"
GESTOR = f"gestor@{DOMINIO}"
SEM_PAPEL = f"sem.papel@{DOMINIO}"
MAE = f"mae@{DOMINIO}"
CHEFE = f"chefe@{DOMINIO}"
ASSISTENTE = f"assistente@{DOMINIO}"
SECAO = "Alcateia Teste Recados"
OUTRA_SECAO = "Tropa Teste Recados"
GRUPO_JID = "120363000000000001@g.us"
TITULO = "Teste Recados"


def _criar_usuario(email: str, roles: list[str] | None = None) -> str:
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	user.set("roles", [])
	for role in roles or []:
		user.append("roles", {"role": role})
	user.save(ignore_permissions=True)
	return email


def _criar_associado(nome: str, categoria: str, email: str | None = None, **campos) -> str:
	doc = frappe.get_doc(
		{
			"doctype": "Associado",
			"nome_completo": f"{TITULO} {nome}",
			"cpf": frappe.generate_hash(length=32),
			"data_de_nascimento": "2016-01-01" if categoria == "Beneficiário" else "1990-01-01",
			"categoria": categoria,
			"status_no_grupo": "Ativo",
			"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
			**campos,
		}
	).insert(ignore_permissions=True)
	if email:
		# Direto no banco: gravar `id_escoteiros` pelo documento dispararia a criação do usuário.
		frappe.db.set_value("Associado", doc.name, "id_escoteiros", email, update_modified=False)
	return doc.name


def _criar_responsavel(email: str, jovens: list[str], celular: str = "11977776666") -> str:
	responsavel = frappe.get_doc(
		{
			"doctype": "Responsavel",
			"nome_completo": f"{TITULO} Responsável {email}",
			"cpf": frappe.generate_hash(length=11),
			"email": email,
			"celular": celular,
		}
	).insert(ignore_permissions=True)
	for jovem in jovens:
		frappe.get_doc(
			{
				"doctype": "Responsavel Vinculo",
				"responsavel": responsavel.name,
				"beneficiario_associado": jovem,
			}
		).insert(ignore_permissions=True)
	return responsavel.name


def _recado(titulo: str, status: str = "Publicado", publicos=None, **campos) -> str:
	doc = frappe.get_doc(
		{
			"doctype": RECADO_DOCTYPE,
			"titulo": f"{TITULO} {titulo}",
			"status": status,
			"publicos": publicos or [],
			**campos,
		}
	)
	if status == "Publicado" and not campos.get("para_todos") and not publicos:
		doc.para_todos = 1
	doc.insert(ignore_permissions=True)
	return doc.name


def _nomes(recados) -> list[str]:
	return [r["name"] for r in recados if r["titulo"].startswith(TITULO)]


class TestRecados(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.delete(RECADO_DOCTYPE, {"titulo": ["like", f"{TITULO}%"]})
		# O on_update enfileira o envio; aqui ninguém fala com o WhatsApp de verdade.
		self._enfileirar = patch.object(envio, "_enfileirar").start()
		patch.object(envio, "_commit").start()
		self.addCleanup(patch.stopall)
		frappe.db.set_single_value(
			SETTINGS_DOCTYPE, {"whatsapp_habilitado": 1, "limite_envio_individual": 30}
		)
		settings = frappe.get_single(SETTINGS_DOCTYPE)
		settings.set("grupos_permitidos", [{"rotulo": "Recados gerais", "grupo_jid": GRUPO_JID}])
		settings.save(ignore_permissions=True)
		_criar_usuario(GESTOR, ["Gestor de Recados"])
		_criar_usuario(SEM_PAPEL)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	# --- CA-01 / CA-04: quem não entrou -------------------------------

	def test_visitante_ve_so_para_todos_publicado_e_no_ar(self):
		agora = now_datetime()
		aberto = _recado("aberto", para_todos=1)
		_recado("rascunho", status="Rascunho", para_todos=1)
		_recado("arquivado", status="Arquivado", para_todos=1)
		_recado("futuro", para_todos=1, publicar_em=add_to_date(agora, days=2))
		_recado(
			"expirado",
			para_todos=1,
			publicar_em=add_to_date(agora, days=-5),
			expira_em=add_to_date(agora, days=-1),
		)
		_recado("só responsáveis", publicos=[{"tipo": "Responsáveis"}])

		self.assertEqual(_nomes(recados_visiveis(user="Guest")), [aberto])

	def test_mural_e_rota_publicos_e_gestao_so_do_papel(self):
		self.assertTrue(user_has_access("/recados", user="Guest"))
		self.assertTrue(user_has_access("/recados/gestao", user=GESTOR))
		self.assertFalse(user_has_access("/recados/gestao", user=SEM_PAPEL))

	# --- CA-02 / CA-03: quem entrou -----------------------------------

	def test_responsavel_ve_o_recado_do_ramo_do_filho(self):
		filho = _criar_associado("Lobinho", "Beneficiário", ramo="Lobinho", secao=SECAO)
		_criar_usuario(MAE, ["Responsavel"])
		_criar_responsavel(MAE, [filho])
		do_lobinho = _recado("lobinho", publicos=[{"tipo": "Responsáveis", "ramo": "Lobinho"}])
		do_senior = _recado("sênior", publicos=[{"tipo": "Responsáveis", "ramo": "Sênior"}])
		da_secao = _recado("seção", publicos=[{"tipo": "Responsáveis", "secao": SECAO.upper()}])
		de_outra = _recado("outra seção", publicos=[{"tipo": "Responsáveis", "secao": OUTRA_SECAO}])
		de_chefes = _recado("chefes", publicos=[{"tipo": "Chefes de seção"}])

		visiveis = _nomes(recados_visiveis(user=MAE))
		self.assertIn(do_lobinho, visiveis)
		self.assertIn(da_secao, visiveis)
		self.assertNotIn(do_senior, visiveis)
		self.assertNotIn(de_outra, visiveis)
		self.assertNotIn(de_chefes, visiveis)

	def test_secao_tem_prioridade_sobre_o_ramo(self):
		filho = _criar_associado("Lobinho", "Beneficiário", ramo="Lobinho", secao=SECAO)
		_criar_usuario(MAE, ["Responsavel"])
		_criar_responsavel(MAE, [filho])
		# A linha diz Sênior, mas a seção casa: vale a seção.
		recado = _recado("prioridade", publicos=[{"tipo": "Responsáveis", "ramo": "Sênior", "secao": SECAO}])
		self.assertIn(recado, _nomes(recados_visiveis(user=MAE)))

	def test_chefe_ve_recado_de_chefes_e_assistente_nao(self):
		_criar_usuario(CHEFE)
		_criar_usuario(ASSISTENTE)
		_criar_associado("Chefe", "Escotista", CHEFE, funcao="Chefe de Seção", secao=SECAO, ramo="Lobinho")
		_criar_associado(
			"Assistente", "Escotista", ASSISTENTE, funcao="Assistente", secao=SECAO, ramo="Lobinho"
		)
		de_chefes = _recado("chefes", publicos=[{"tipo": "Chefes de seção"}])
		de_escotistas = _recado("escotistas", publicos=[{"tipo": "Escotistas", "ramo": "Lobinho"}])

		self.assertEqual(set(_nomes(recados_visiveis(user=CHEFE))), {de_chefes, de_escotistas})
		self.assertEqual(_nomes(recados_visiveis(user=ASSISTENTE)), [de_escotistas])

	def test_publico_por_papel(self):
		_criar_usuario(SEM_PAPEL, ["Gestor de festas"])
		recado = _recado("papel", publicos=[{"tipo": "Papel", "papel": "Gestor de festas"}])
		self.assertIn(recado, _nomes(recados_visiveis(user=SEM_PAPEL)))
		self.assertNotIn(recado, _nomes(recados_visiveis(user=GESTOR)))

	def test_jovem_nao_passa_por_responsavel_de_si_mesmo(self):
		jovem_user = f"jovem@{DOMINIO}"
		_criar_usuario(jovem_user)
		jovem = _criar_associado("Jovem", "Beneficiário", jovem_user, ramo="Lobinho", secao=SECAO)
		_criar_responsavel(MAE, [jovem])
		perfil = perfil_do_usuario(jovem_user)
		self.assertNotIn("Responsáveis", perfil.recortes)
		self.assertIn("Jovens", perfil.recortes)

	# --- CA-05: ordem -------------------------------------------------

	def test_ordem_fixados_depois_ordem_depois_data(self):
		agora = now_datetime()
		antigo = _recado("antigo", para_todos=1, publicar_em=add_to_date(agora, days=-3))
		novo = _recado("novo", para_todos=1, publicar_em=add_to_date(agora, days=-1))
		fixado = _recado("fixado", para_todos=1, fixado=1, publicar_em=add_to_date(agora, days=-10))
		primeiro_manual = _recado("manual", para_todos=1, ordem=-10, publicar_em=add_to_date(agora, days=-20))

		self.assertEqual(
			[n for n in _nomes(recados_visiveis(user="Guest"))],
			[fixado, primeiro_manual, novo, antigo],
		)

	# --- CA-06 / CA-12: controller ------------------------------------

	def test_conteudo_e_sanitizado_e_publicar_marca_quem_e_quando(self):
		frappe.set_user(GESTOR)
		resposta = gestao.salvar_recado(
			json.dumps(
				{
					"titulo": f"{TITULO} sanitizado",
					"status": "Publicado",
					"para_todos": True,
					"conteudo": "<p>Olá</p><script>alert(1)</script>",
				}
			)
		)
		doc = frappe.get_doc(RECADO_DOCTYPE, resposta["name"])
		self.assertNotIn("<script", doc.conteudo)
		self.assertIn("Olá", doc.conteudo)
		self.assertEqual(doc.publicado_por, GESTOR)
		self.assertIsNotNone(doc.publicar_em)

	def test_publicar_exige_publico(self):
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{"doctype": RECADO_DOCTYPE, "titulo": f"{TITULO} sem público", "status": "Publicado"}
			).insert(ignore_permissions=True)

	# --- CA-10 / CA-13: gestão ----------------------------------------

	def test_endpoints_da_gestao_exigem_o_papel(self):
		name = _recado("protegido", status="Rascunho")
		frappe.set_user(SEM_PAPEL)
		chamadas = [
			lambda: gestao.salvar_recado(json.dumps({"titulo": "x"})),
			lambda: gestao.mudar_status(name, "Publicado"),
			lambda: gestao.alternar_fixado(name),
			lambda: gestao.reordenar(json.dumps([name])),
			lambda: gestao.excluir_recado(name),
			lambda: gestao.reenviar_whatsapp(name),
			lambda: gestao.previa_destinatarios(json.dumps({"publicos": []})),
			lambda: gestao.salvar_configuracoes(json.dumps({"limite_envio_individual": 5})),
			lambda: gestao.listar_grupos_disponiveis(),
		]
		for chamada in chamadas:
			with self.assertRaises(frappe.PermissionError):
				chamada()

	def test_grupo_fora_das_configuracoes_e_recusado(self):
		frappe.set_user(GESTOR)
		with self.assertRaises(frappe.ValidationError):
			gestao.salvar_recado(
				json.dumps({"titulo": f"{TITULO} grupo", "para_todos": True, "grupos": ["999@g.us"]})
			)
		resposta = gestao.salvar_recado(
			json.dumps({"titulo": f"{TITULO} grupo ok", "para_todos": True, "grupos": [GRUPO_JID]})
		)
		grupos = frappe.get_doc(RECADO_DOCTYPE, resposta["name"]).grupos_whatsapp
		self.assertEqual([(g.rotulo, g.grupo_jid) for g in grupos], [("Recados gerais", GRUPO_JID)])

	def test_reordenar_e_fixar(self):
		frappe.set_user(GESTOR)
		a = _recado("a", para_todos=1)
		b = _recado("b", para_todos=1)
		gestao.reordenar(json.dumps([b, a]))
		self.assertLess(
			frappe.db.get_value(RECADO_DOCTYPE, b, "ordem"), frappe.db.get_value(RECADO_DOCTYPE, a, "ordem")
		)
		gestao.alternar_fixado(a)
		self.assertEqual(_nomes(recados_visiveis(user="Guest"))[0], a)

	# --- CA-20..23: WhatsApp ------------------------------------------

	def test_envia_para_o_grupo_uma_vez_so(self):
		name = _recado(
			"whatsapp", para_todos=1, grupos_whatsapp=[{"rotulo": "Recados gerais", "grupo_jid": GRUPO_JID}]
		)
		self._enfileirar.assert_called_with(name)
		with (
			patch("gris.utils.whatsapp.enviar_para_grupo") as grupo,
			patch("gris.utils.whatsapp.enviar_texto") as texto,
		):
			envio.enviar_recado(name)
			envio.enviar_recado(name)
		self.assertEqual(grupo.call_count, 1)
		self.assertEqual(grupo.call_args.args[0], GRUPO_JID)
		self.assertIn("Teste Recados whatsapp", grupo.call_args.args[1])
		self.assertIn(f"/recados#recado-{name}", grupo.call_args.args[1])
		texto.assert_not_called()
		self.assertIsNotNone(frappe.db.get_value(RECADO_DOCTYPE, name, "whatsapp_enviado_em"))

	def test_individual_respeita_o_limite(self):
		_criar_associado("Esc 1", "Escotista", secao=OUTRA_SECAO, telefone="11911110001")
		_criar_associado("Esc 2", "Escotista", secao=OUTRA_SECAO, telefone="(11) 91111-0002")
		# Mesmo número de outro jeito: conta uma vez.
		_criar_associado("Esc 3", "Escotista", secao=OUTRA_SECAO, telefone="+55 11 91111-0002")
		publicos = [{"tipo": "Escotistas", "secao": OUTRA_SECAO}]
		self.assertEqual(len(destinatarios_individuais([frappe._dict(p) for p in publicos])), 2)

		frappe.db.set_single_value(SETTINGS_DOCTYPE, "limite_envio_individual", 1)
		acima = _recado("acima", publicos=publicos, enviar_individual=1)
		with patch("gris.utils.whatsapp.enviar_texto") as texto:
			resultado = envio.enviar_recado(acima)
		texto.assert_not_called()
		self.assertIn("limite", resultado["resumo"])

		frappe.db.set_single_value(SETTINGS_DOCTYPE, "limite_envio_individual", 5)
		dentro = _recado("dentro", publicos=publicos, enviar_individual=1)
		with patch("gris.utils.whatsapp.enviar_texto") as texto:
			envio.enviar_recado(dentro)
		self.assertEqual(texto.call_count, 2)

	def test_responsaveis_dos_jovens_da_secao_recebem(self):
		filho = _criar_associado("Filho", "Beneficiário", ramo="Lobinho", secao=OUTRA_SECAO)
		_criar_responsavel(MAE, [filho], celular="11955554444")
		destinatarios = destinatarios_individuais([frappe._dict(tipo="Responsáveis", secao=OUTRA_SECAO)])
		self.assertEqual([d.telefone for d in destinatarios], ["11955554444"])

	def test_whatsapp_desligado_nao_envia(self):
		frappe.db.set_single_value(SETTINGS_DOCTYPE, "whatsapp_habilitado", 0)
		self._enfileirar.reset_mock()
		name = _recado(
			"desligado", para_todos=1, grupos_whatsapp=[{"rotulo": "Recados gerais", "grupo_jid": GRUPO_JID}]
		)
		self._enfileirar.assert_not_called()
		with patch("gris.utils.whatsapp.enviar_para_grupo") as grupo:
			envio.enviar_recado(name)
		grupo.assert_not_called()

	def test_agendados_so_os_que_chegaram_na_hora(self):
		agora = now_datetime()
		grupos = [{"rotulo": "Recados gerais", "grupo_jid": GRUPO_JID}]
		self._enfileirar.reset_mock()
		chegou = _recado(
			"chegou", para_todos=1, grupos_whatsapp=grupos, publicar_em=add_to_date(agora, minutes=10)
		)
		futuro = _recado(
			"futuro", para_todos=1, grupos_whatsapp=grupos, publicar_em=add_to_date(agora, days=1)
		)
		antigo = _recado(
			"antigo", para_todos=1, grupos_whatsapp=grupos, publicar_em=add_to_date(agora, days=-3)
		)
		# O "antigo" já foi para a fila ao gravar (está no ar); aqui importa só o job.
		frappe.db.set_value(RECADO_DOCTYPE, chegou, "publicar_em", add_to_date(agora, minutes=-5))
		self._enfileirar.reset_mock()

		envio.enviar_agendados()

		enfileirados = {chamada.args[0] for chamada in self._enfileirar.call_args_list}
		self.assertIn(chegou, enfileirados)
		self.assertNotIn(futuro, enfileirados)
		self.assertNotIn(antigo, enfileirados)

	def test_reenviar_limpa_a_trava(self):
		grupos = [{"rotulo": "Recados gerais", "grupo_jid": GRUPO_JID}]
		name = _recado("reenviar", para_todos=1, grupos_whatsapp=grupos)
		with patch("gris.utils.whatsapp.enviar_para_grupo"):
			envio.enviar_recado(name)
		self._enfileirar.reset_mock()
		frappe.set_user(GESTOR)
		gestao.reenviar_whatsapp(name)
		self._enfileirar.assert_called_once_with(name)
		self.assertIsNone(frappe.db.get_value(RECADO_DOCTYPE, name, "whatsapp_enviado_em"))

	def test_mensagem_em_texto_simples(self):
		doc = frappe._dict(
			name="abc",
			titulo="Reunião",
			categoria="Aviso",
			conteudo="<p>Linha <strong>um</strong></p><ul><li>item</li></ul>",
		)
		mensagem = envio.montar_mensagem(doc)
		self.assertTrue(mensagem.startswith("*Aviso: Reunião*"))
		self.assertIn("Linha um", mensagem)
		self.assertIn("• item", mensagem)
		self.assertNotIn("<", mensagem)

	def test_no_ar_nao_traz_dados_da_gestao(self):
		_recado("serializado", para_todos=1)
		recado = next(r for r in recados_visiveis(user="Guest") if r["titulo"].startswith(TITULO))
		self.assertNotIn("publicos", recado)
		self.assertNotIn("whatsapp_resumo", recado)
		self.assertTrue(recados_no_ar())
