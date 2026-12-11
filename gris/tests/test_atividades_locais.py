# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Locais de atividade e visitas técnicas (fase 3 das atividades do calendário)."""

import io
import os
import unittest
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, today

from gris.api.atividades import locais, permissoes, visitas
from gris.api.atividades import visita_checklist as checklist

DOMINIO = "example.com"
GESTOR = f"zz-lcl-gestor@{DOMINIO}"
VISUALIZADOR = f"zz-lcl-visualizador@{DOMINIO}"
SEM_PAPEL = f"zz-lcl-sem-papel@{DOMINIO}"
COORDENADORA = f"zz-lcl-coordenadora@{DOMINIO}"
COORDENADOR_ANTIGO = f"zz-lcl-coordenador-antigo@{DOMINIO}"
PLACE_ID = "ChIJ" + "x" * 23


# ------------------------------------------------------------------ funções puras


class TestContatosESituacao(unittest.TestCase):
	def test_contato_precisa_de_telefone_ou_email(self):
		self.assertEqual(
			locais.problemas_dos_contatos([{"pessoa": "Caseiro"}]),
			["O Caseiro precisa de telefone ou e-mail."],
		)
		self.assertEqual(
			locais.problemas_dos_contatos([{"funcao": "Recepção", "telefone": "(41) 3000-0200"}]), []
		)
		self.assertEqual(locais.problemas_dos_contatos([{"email": "reservas@sitio.invalid"}]), [])

	def test_contato_com_email_invalido_ou_telefone_curto(self):
		self.assertIn("e-mail", locais.problemas_dos_contatos([{"pessoa": "Ana", "email": "ana@"}])[0])
		self.assertIn("telefone", locais.problemas_dos_contatos([{"pessoa": "Ana", "telefone": "1234"}])[0])

	def test_situacao_da_visita(self):
		hoje = "2027-03-01"
		self.assertEqual(locais.situacao_da_visita(None, hoje), {"estado": "sem", "texto": "Sem visita"})
		self.assertEqual(locais.situacao_da_visita("2027-01-12", hoje), {"estado": "ok", "texto": "Jan/2027"})
		self.assertEqual(locais.situacao_da_visita("2026-03-01", hoje)["estado"], "ok")
		vencida = locais.situacao_da_visita("2025-03-08", hoje)
		self.assertEqual(vencida, {"estado": "vencida", "texto": "Mar/2025 · mais de 1 ano"})


class TestChecklist(unittest.TestCase):
	def test_limpar_campos_ignora_o_que_nao_e_do_checklist(self):
		limpos = checklist.limpar_campos(
			{
				"estacionamento": "Sim",
				"agua_potavel": "Talvez",
				"sinal_tim": "Fraco",
				"qtd_banheiros": "2000",
				"qtd_chuveiros": "-3",
				"status": "Concluída",
				"local": "LOC-99999",
			}
		)
		self.assertEqual(
			limpos,
			{
				"estacionamento": "Sim",
				"agua_potavel": "",
				"sinal_tim": "Fraco",
				"qtd_banheiros": 999,
				"qtd_chuveiros": 0,
			},
		)

	def test_copia_as_respostas_sem_comentarios(self):
		copia = checklist.copiar_respostas(
			{
				"estacionamento": "Sim",
				"estacionamento_obs": "2 ônibus",
				"comentarios": "Daquela visita",
				"qtd_banheiros": 6,
			}
		)
		self.assertEqual(
			copia, {"estacionamento": "Sim", "estacionamento_obs": "2 ônibus", "qtd_banheiros": 6}
		)

	def test_ponto_de_atencao_respeita_o_sentido_da_pergunta(self):
		visita = {
			"areas_risco": "Sim",
			"areas_risco_obs": "Açude sem cerca",
			"estacionamento": "Sim",
			"chuveiros_ok": "Não",
		}
		pontos = {p["campo"]: p for p in checklist.pontos_de_atencao(visita)}
		self.assertEqual(set(pontos), {"areas_risco", "chuveiros_ok"})
		self.assertEqual(pontos["areas_risco"]["obs"], "Açude sem cerca")

	def test_sinal_sem_nenhuma_operadora_boa_pede_atencao(self):
		self.assertEqual(
			checklist.situacao_da_pergunta({"campo": "sinal", "tipo": "sinal"}, {"sinal_tim": "Fraco"}),
			"atencao",
		)
		visita = {"sinal_vivo": "Bom", "sinal_claro": "Bom", "sinal_tim": "Fraco"}
		self.assertEqual(checklist.situacao_da_pergunta({"campo": "sinal", "tipo": "sinal"}, visita), "ok")
		self.assertEqual(checklist._texto_do_sinal(visita), "Vivo e Claro bom · TIM fraco")

	def test_diferencas_entre_visitas(self):
		antes = {"chuveiros_ok": "Sim", "qtd_banheiros": 4, "condicoes_acesso": "Terra"}
		depois = {"chuveiros_ok": "Não", "qtd_banheiros": 6, "condicoes_acesso": "Asfalto"}
		mudou = checklist.diferencas(antes, depois)
		self.assertIn({"texto": "Chuveiros em boas condições", "antes": "Sim", "depois": "Não"}, mudou)
		self.assertIn({"texto": "Banheiros", "antes": "4", "depois": "6"}, mudou)
		# Texto livre não entra no resumo de diferenças.
		self.assertFalse(any(m["texto"] == "Acesso" for m in mudou))
		self.assertEqual(checklist.diferencas(None, depois), [])

	def test_fotos_agrupadas_na_ordem_do_checklist_com_geral_no_fim(self):
		fotos = [
			{"name": "f1", "item": "Banheiros", "atual": True},
			{"name": "f2", "item": "Geral", "atual": True},
			{"name": "f3", "item": "Acesso", "atual": False},
			{"name": "f4", "item": "", "atual": False},
			{"name": "f5", "item": "Item que saiu do checklist", "atual": True},
			{"name": "f6", "item": "Banheiros", "atual": False},
		]

		grupos = visitas.agrupar_fotos_por_item(fotos)

		self.assertEqual([g["item"] for g in grupos], ["Acesso", "Banheiros", "Geral"])
		self.assertEqual([f["name"] for f in grupos[1]["fotos"]], ["f1", "f6"])
		# Sem item ou com item desconhecido cai em Geral.
		self.assertEqual([f["name"] for f in grupos[2]["fotos"]], ["f2", "f4", "f5"])
		self.assertEqual([g["da_ultima"] for g in grupos], [0, 1, 2])
		self.assertEqual(len({g["chave"] for g in grupos}), 3)

	def test_campos_do_checklist_existem_no_doctype(self):
		meta = frappe.get_meta("Visita Tecnica")
		for campo in checklist.CAMPOS:
			self.assertTrue(meta.has_field(campo), campo)
		opcoes = frappe.get_meta("Foto da Visita").get_field("item").options.split("\n")
		self.assertEqual(set(opcoes) - {""}, set(checklist.ITENS_DE_FOTO))


# ------------------------------------------------------------------ com banco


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


def _associado(email: str) -> str:
	doc = frappe.get_doc(
		{
			"doctype": "Associado",
			"nome_completo": f"ZZ Adulto {email.split('@')[0]}",
			"cpf": frappe.generate_hash(length=32),
			"data_de_nascimento": "1990-01-01",
			"categoria": "Escotista",
			"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
		}
	).insert(ignore_permissions=True)
	frappe.db.set_value("Associado", doc.name, "id_escoteiros", email, update_modified=False)
	return doc.name


def _png() -> bytes:
	"""PNG com cor aleatória: conteúdo único (o File deduplica por hash)."""
	from PIL import Image

	cor = tuple(int(c, 16) for c in (frappe.generate_hash(length=6)[i : i + 2] for i in (0, 2, 4)))
	saida = io.BytesIO()
	Image.new("RGB", (40, 30), cor).save(saida, "PNG")
	return saida.getvalue()


class TestLocaisEVisitas(FrappeTestCase):
	def setUp(self):
		for alvo in (
			"gris.api.calendario_notificacoes.notificar_alteracao_calendario",
			"gris.api.atividades.mapas.enfileirar_rota_da_sede",
		):
			patcher = patch(alvo)
			self.addCleanup(patcher.stop)
			patcher.start()
		frappe.set_user("Administrator")
		_usuario(GESTOR, ("Gestor Calendario",))
		_usuario(VISUALIZADOR, ("Visualizador Calendario",))
		_usuario(SEM_PAPEL)
		_usuario(COORDENADORA)
		_usuario(COORDENADOR_ANTIGO)
		self.arquivos = []

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		# O rollback desfaz o File, não o arquivo no disco.
		for caminho in self.arquivos:
			if os.path.exists(caminho):
				os.remove(caminho)

	# ---------------------------------------------------------------- apoio

	def _local(self, nome="ZZ Sítio Exemplo", **campos) -> str:
		r = locais.salvar_local(
			{
				"nome": nome,
				"tipo": "Particular",
				"endereco": {"texto": "Estrada do Exemplo, km 12", "cidade": "Campo Largo", "uf": "PR"},
				"contatos": [{"pessoa": "Sr. Exemplo", "funcao": "Caseiro", "telefone": "(41) 90000-0010"}],
				**campos,
			}
		)
		self.assertTrue(r["ok"], r)
		return r["name"]

	def _atividade(self, nome, dias=10, **campos) -> str:
		dia = add_days(today(), dias)
		return (
			frappe.get_doc(
				{
					"doctype": "Calendario",
					"atividade": nome,
					"inicio": f"{dia} 08:00:00",
					"termino": f"{dia} 18:00:00",
					"todo_o_grupo": 1,
					**campos,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def _foto(self, visita: str, legenda="Banheiros", item="Banheiros") -> dict:
		frappe.form_dict = frappe._dict(visita=visita, legenda=legenda, item=item)
		frappe.local.uploaded_file = _png()
		frappe.local.uploaded_filename = "foto.png"
		r = visitas.receber_foto()
		arquivo = frappe.db.get_value("Foto da Visita", r["foto"]["name"], "arquivo")
		self.arquivos.append(frappe.get_site_path(arquivo.strip("/")))
		return r["foto"]

	def _concluir(self, visita: str, **respostas) -> None:
		modified = frappe.db.get_value("Visita Tecnica", visita, "modified")
		if respostas:
			modified = visitas.salvar_visita(visita, respostas, str(modified))["modified"]
		r = visitas.concluir_visita(visita, str(modified))
		self.assertTrue(r["ok"], r)

	# ---------------------------------------------------------------- local

	def test_contato_sem_telefone_e_sem_email_e_recusado(self):
		r = locais.salvar_local(
			{"nome": "ZZ Sem contato", "contatos": [{"pessoa": "Dona Exemplo", "funcao": "Proprietária"}]}
		)
		self.assertFalse(r["ok"])
		self.assertEqual(r["campo"], "contatos")
		self.assertFalse(frappe.db.exists("Local de Atividade", {"nome": "ZZ Sem contato"}))
		# O controller recusa também pelo Desk.
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{"doctype": "Local de Atividade", "nome": "ZZ Desk", "contatos": [{"pessoa": "Sem nada"}]}
			).insert()

	def test_nome_repetido_volta_como_dado(self):
		self._local()
		r = locais.salvar_local({"nome": "ZZ  Sítio   Exemplo"})
		self.assertFalse(r["ok"])
		self.assertEqual(r["campo"], "nome")

	def test_edicao_com_versao_velha_e_recusada(self):
		nome = self._local()
		velha = "2020-01-01 00:00:00"
		r = locais.salvar_local({"name": nome, "nome": "ZZ Sítio Renomeado"}, velha)
		self.assertTrue(r.get("conflito"))

	# ---------------------------------------------------------------- permissões

	def test_quem_ve_e_quem_edita_locais(self):
		self.assertTrue(permissoes.pode_ver_locais(VISUALIZADOR))
		self.assertFalse(permissoes.pode_editar_locais(VISUALIZADOR))
		self.assertTrue(permissoes.pode_editar_locais(GESTOR))
		self.assertFalse(permissoes.pode_ver_locais(SEM_PAPEL))

		# Coordenadora de atividade por vir edita; quem só coordenou atividade passada, não.
		self._atividade("ZZ Futura", 10, coordenadores=[{"associado": _associado(COORDENADORA)}])
		self._atividade("ZZ Passada", -10, coordenadores=[{"associado": _associado(COORDENADOR_ANTIGO)}])
		self.assertTrue(permissoes.pode_editar_locais(COORDENADORA))
		self.assertFalse(permissoes.pode_ver_locais(COORDENADOR_ANTIGO))

		frappe.set_user(VISUALIZADOR)
		with self.assertRaises(frappe.PermissionError):
			locais.salvar_local({"nome": "ZZ Do visualizador", "contatos": []})

	def test_coordenadora_cria_local_sem_papel_no_doctype(self):
		self._atividade("ZZ Futura", 10, coordenadores=[{"associado": _associado(COORDENADORA)}])
		frappe.set_user(COORDENADORA)
		nome = self._local("ZZ Local da coordenadora")
		visita = visitas.iniciar_visita(nome)
		self.assertTrue(visita["ok"])

	# ---------------------------------------------------------------- visita

	def test_iniciar_retoma_o_rascunho(self):
		nome = self._local()
		primeira = visitas.iniciar_visita(nome)
		segunda = visitas.iniciar_visita(nome)
		self.assertFalse(primeira["retomada"])
		self.assertTrue(segunda["retomada"])
		self.assertEqual(primeira["visita"], segunda["visita"])

	def test_autosave_com_conflito_de_modified(self):
		nome = self._local()
		visita = visitas.iniciar_visita(nome)["visita"]
		modified = str(frappe.db.get_value("Visita Tecnica", visita, "modified"))

		r = visitas.salvar_visita(visita, {"estacionamento": "Sim", "status": "Concluída"}, modified)
		self.assertTrue(r["ok"])
		gravado = frappe.db.get_value("Visita Tecnica", visita, ["estacionamento", "status"], as_dict=True)
		self.assertEqual((gravado.estacionamento, gravado.status), ("Sim", "Rascunho"))

		# Outro aparelho grava com o modified antigo: conflito, nada sobrescrito.
		r = visitas.salvar_visita(visita, {"estacionamento": "Não"}, modified)
		self.assertTrue(r.get("conflito"))
		self.assertEqual(frappe.db.get_value("Visita Tecnica", visita, "estacionamento"), "Sim")

	def test_autosave_nao_apaga_foto_enviada_no_meio(self):
		nome = self._local()
		visita = visitas.iniciar_visita(nome)["visita"]
		modified = str(frappe.db.get_value("Visita Tecnica", visita, "modified"))
		self._foto(visita)
		# A foto não mexe no modified: a gravação seguinte não cai em conflito.
		r = visitas.salvar_visita(visita, {"agua_potavel": "Sim"}, modified)
		self.assertTrue(r["ok"])
		self.assertEqual(frappe.db.count("Foto da Visita", {"parent": visita}), 1)

	def test_concluir_grava_ultima_visita_e_trava_a_edicao(self):
		nome = self._local()
		visita = visitas.iniciar_visita(nome)["visita"]
		self._concluir(visita, estacionamento="Sim")

		self.assertEqual(
			getdate(frappe.db.get_value("Local de Atividade", nome, "ultima_visita")), getdate(today())
		)
		modified = str(frappe.db.get_value("Visita Tecnica", visita, "modified"))
		self.assertEqual(
			visitas.salvar_visita(visita, {"estacionamento": "Não"}, modified)["codigo"], "concluida"
		)
		with self.assertRaises(frappe.ValidationError):
			doc = frappe.get_doc("Visita Tecnica", visita)
			doc.estacionamento = "Não"
			doc.save()

	def test_ultima_visita_e_a_mais_recente_concluida(self):
		nome = self._local()
		antiga = visitas.iniciar_visita(nome)["visita"]
		frappe.db.set_value("Visita Tecnica", antiga, "data", "2025-03-08")
		self._concluir(antiga)
		nova = visitas.iniciar_visita(nome)["visita"]
		frappe.db.set_value("Visita Tecnica", nova, "data", "2027-01-12")
		self._concluir(nova)
		self.assertEqual(str(frappe.db.get_value("Local de Atividade", nome, "ultima_visita")), "2027-01-12")

		# Rascunho não conta.
		visitas.iniciar_visita(nome)
		self.assertEqual(str(frappe.db.get_value("Local de Atividade", nome, "ultima_visita")), "2027-01-12")

	def test_atualizar_copia_as_respostas_sem_fotos_e_mantem_a_anterior(self):
		nome = self._local()
		primeira = visitas.iniciar_visita(nome)["visita"]
		self._foto(primeira)
		self._concluir(
			primeira,
			estacionamento="Sim",
			estacionamento_obs="2 ônibus",
			qtd_banheiros=6,
			sinal_tim="Fraco",
			comentarios="Bom local",
		)

		r = visitas.iniciar_visita(nome)
		self.assertFalse(r["retomada"])
		segunda = frappe.get_doc("Visita Tecnica", r["visita"])
		self.assertEqual(segunda.copiada_de, primeira)
		self.assertEqual(
			(segunda.estacionamento, segunda.estacionamento_obs, segunda.qtd_banheiros, segunda.sinal_tim),
			("Sim", "2 ônibus", 6, "Fraco"),
		)
		self.assertFalse(segunda.comentarios)
		self.assertFalse(segunda.fotos)

		# Mudar a nova não toca na anterior.
		visitas.salvar_visita(
			segunda.name, {"estacionamento": "Não", "chuveiros_ok": "Não"}, str(segunda.modified)
		)
		anterior = frappe.get_doc("Visita Tecnica", primeira)
		self.assertEqual(
			(anterior.estacionamento, anterior.status, len(anterior.fotos)), ("Sim", "Concluída", 1)
		)

		self._concluir(segunda.name)
		historico = visitas.historico_do_local(nome)
		self.assertEqual([v["name"] for v in historico], [segunda.name, primeira])
		self.assertTrue(historico[0]["atual"])
		self.assertIn("Estacionamento: Sim → Não", historico[0]["resumo_mudancas"])

	# ---------------------------------------------------------------- fotos

	def test_aba_fotos_junta_as_visitas_concluidas_por_item(self):
		nome = self._local()
		antiga = visitas.iniciar_visita(nome)["visita"]
		frappe.db.set_value("Visita Tecnica", antiga, "data", "2025-03-08")
		self._foto(antiga, legenda="Banheiro antigo")
		self._foto(antiga, legenda="Entrada", item="Acesso")
		self._concluir(antiga)
		nova = visitas.iniciar_visita(nome)["visita"]
		frappe.db.set_value("Visita Tecnica", nova, "data", "2027-01-12")
		self._foto(nova, legenda="Banheiro reformado")
		self._concluir(nova)
		# Rascunho não entra na aba.
		rascunho = visitas.iniciar_visita(nome)["visita"]
		self._foto(rascunho, legenda="Ainda não concluída")

		fotos = visitas.fotos_do_local(nome)

		self.assertEqual((fotos["total"], fotos["da_ultima"], fotos["visitas"]), (3, 1, 2))
		self.assertEqual([g["item"] for g in fotos["grupos"]], ["Acesso", "Banheiros"])
		banheiros = fotos["grupos"][1]["fotos"]
		# Mais recente primeiro, com a data e a marca da última visita.
		self.assertEqual(
			[(f["legenda"], f["data_br"], f["atual"]) for f in banheiros],
			[("Banheiro reformado", "12/01/2027", True), ("Banheiro antigo", "08/03/2025", False)],
		)
		self.assertTrue(all("gris.api.atividades.visitas.foto?nome=" in f["url"] for f in banheiros))
		self.assertEqual(locais.contexto_do_local(nome)["fotos"]["total"], 3)

	def test_local_sem_visita_concluida_nao_tem_fotos(self):
		nome = self._local()
		visita = visitas.iniciar_visita(nome)["visita"]
		self._foto(visita)

		self.assertEqual(
			visitas.fotos_do_local(nome), {"grupos": [], "total": 0, "da_ultima": 0, "visitas": 0}
		)

	def test_fotos_privadas_so_para_quem_ve_locais(self):
		nome = self._local()
		visita = visitas.iniciar_visita(nome)["visita"]
		foto = self._foto(visita)
		arquivo = frappe.db.get_value("Foto da Visita", foto["name"], "arquivo")
		self.assertTrue(arquivo.startswith("/private/files/"))
		self.assertEqual(
			frappe.db.get_value("File", {"file_url": arquivo}, ["is_private", "attached_to_name"]),
			(1, visita),
		)

		frappe.set_user(VISUALIZADOR)
		resposta = visitas.foto(foto["name"])
		self.assertEqual(resposta.status_code, 200)
		self.assertTrue(resposta.mimetype.startswith("image/"))

		frappe.set_user(SEM_PAPEL)
		with self.assertRaises(frappe.PermissionError):
			visitas.foto(foto["name"])

		# Quem só vê não envia nem remove foto.
		frappe.set_user(VISUALIZADOR)
		with self.assertRaises(frappe.PermissionError):
			visitas.remover_foto(foto["name"])

	def test_remover_foto_apaga_o_arquivo(self):
		nome = self._local()
		visita = visitas.iniciar_visita(nome)["visita"]
		foto = self._foto(visita)
		arquivo = frappe.db.get_value("Foto da Visita", foto["name"], "arquivo")
		self.assertTrue(visitas.remover_foto(foto["name"])["ok"])
		self.assertFalse(frappe.db.exists("Foto da Visita", foto["name"]))
		self.assertFalse(frappe.db.exists("File", {"file_url": arquivo}))

	def test_foto_que_nao_e_imagem_e_recusada(self):
		nome = self._local()
		visita = visitas.iniciar_visita(nome)["visita"]
		frappe.form_dict = frappe._dict(visita=visita)
		frappe.local.uploaded_file = b"%PDF-1.4 nada"
		frappe.local.uploaded_filename = "planilha.pdf"
		with self.assertRaises(frappe.ValidationError):
			visitas.receber_foto()

	# ---------------------------------------------------------------- vínculo com a atividade

	def test_local_escolhido_na_atividade(self):
		from gris.api.calendario.atividades import salvar_atividade, serializar

		nome = self._local(
			endereco={"texto": "Estrada do Exemplo, km 12", "place_id": PLACE_ID, "lat": -25.4, "lng": -49.5}
		)
		self.assertEqual(
			[item["name"] for item in locais.buscar_locais("Estrada do Exemplo")["locais"]], [nome]
		)

		atividade = self._atividade("ZZ Acampamento")
		doc = frappe.get_doc("Calendario", atividade)
		dados = serializar(doc)
		endereco = locais.buscar_locais("ZZ Sítio")["locais"][0]["endereco"]
		dados["endereco"] = {**endereco, "local_atividade": nome}
		salvar_atividade(dados, previa=0, versao=dados["versao"])
		self.assertEqual(frappe.db.get_value("Calendario", atividade, "local_atividade"), nome)

		contexto = locais.contexto_do_local(nome)
		self.assertEqual([a["name"] for a in contexto["atividades"]], [atividade])

		# Endereço mudado à mão depois da escolha solta o vínculo.
		doc = frappe.get_doc("Calendario", atividade)
		dados = serializar(doc)
		dados["endereco"] = {"texto": "Outro lugar, 100"}
		salvar_atividade(dados, previa=0, versao=dados["versao"])
		self.assertFalse(frappe.db.get_value("Calendario", atividade, "local_atividade"))

	def test_salvar_como_local(self):
		atividade = self._atividade("ZZ Excursão", endereco="Parque Exemplo, s/n", cidade="Curitiba", uf="PR")
		r = locais.salvar_como_local(atividade, "ZZ Parque Exemplo", "Público")
		self.assertTrue(r["ok"], r)
		local = frappe.get_doc("Local de Atividade", r["name"])
		self.assertEqual(
			(local.endereco, local.cidade, local.tipo), ("Parque Exemplo, s/n", "Curitiba", "Público")
		)
		self.assertEqual(frappe.db.get_value("Calendario", atividade, "local_atividade"), r["name"])
		self.assertFalse(locais.salvar_como_local(atividade, "ZZ Outro nome")["ok"])

	def test_lista_conta_atividades_sem_n_mais_1(self):
		nome = self._local()
		self._atividade("ZZ Um", local_atividade=nome)
		self._atividade("ZZ Dois", local_atividade=nome)
		item = next(local for local in locais.listar_locais()["locais"] if local["name"] == nome)
		self.assertEqual(item["atividades"], 2)
		self.assertEqual(item["visita"]["estado"], "sem")
