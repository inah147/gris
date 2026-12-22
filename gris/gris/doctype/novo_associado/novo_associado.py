# Copyright (c) 2025, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

import hashlib
import re

import frappe
from frappe.model.document import Document
from frappe.utils import getdate, now_datetime, today

from gris.api.recepcao_fila import (
	CAMPO_HISTORICO,
	DOCTYPE_FILA,
	STATUS_FILA,
	passagem_aberta,
	proxima_posicao,
)
from gris.api.recepcao_funil import CAMPOS_DE_ETAPA
from gris.utils.job_logger import definir_resumo, metrica, obter_logger

# Ramos em ordem crescente de idade e o campo do Single ``Vagas`` que guarda a
# idade de transição (limite superior) de cada um. O último ramo (Pioneiro)
# acolhe qualquer idade acima da sua própria transição.
CAMPOS_DE_TRANSICAO = (
	("Filhotes", "idade_transicao_filhotes"),
	("Lobinho", "idade_transicao_lobinho"),
	("Escoteiro", "idade_transicao_escoteiro"),
	("Sênior", "idade_transicao_senior"),
	("Pioneiro", "idade_transicao_pioneiro"),
)

STATUS_AGUARDAR_DADOS = "Aguardar Dados"

# Etapa de efetivação -> boleto que a precede. Os dois registros são pagos: não existe
# registro efetivado sem o boleto dele emitido.
BOLETO_POR_EFETIVACAO = {
	"registro_provisorio_efetivado": "boleto_provisorio_gerado",
	"registro_definitivo_efetivado": "boleto_definitivo_gerado",
}

# Etapa -> carimbos de mensagem a limpar quando ela é desmarcada.
#
# Os carimbos existem para não repetir mensagem. Desmarcar uma etapa é dizer que ela não
# aconteceu — manter o carimbo deixaria o jovem num limbo: a etapa volta a ser cobrada na
# tela, mas a mensagem que a acompanha nunca mais sai. Os de ``primeira_visita_realizada``
# são de envio único; os demais controlam a cadência dos lembretes recorrentes.
CARIMBOS_POR_ETAPA = {
	"primeira_visita_realizada": ("data_mensagem_visita_realizada", "data_mensagem_orientacao_visita"),
	"pesquisa_de_novos_associados_respondida": ("data_lembrete_pesquisa",),
	"ficha_medica_preenchida": ("data_lembrete_ficha_medica",),
	"id_escoteiros_criado": ("data_lembrete_id_escoteiros",),
	"reuniao_de_acolhida_realizada": ("data_lembrete_acolhida",),
}


class NovoAssociado(Document):
	def autoname(self):
		if self.cpf:
			cpf_clean = re.sub(r"\D", "", self.cpf)
			self.name = hashlib.md5(cpf_clean.encode("utf-8")).hexdigest()

	def before_insert(self):
		ramo = ramo_por_data_de_nascimento(self.data_de_nascimento)
		if ramo:
			self.ramo = ramo

	def validate(self):
		self._sincronizar_data_registro_provisorio()
		self._sincronizar_data_aguardar_dados()
		self._implicar_boleto_da_efetivacao()
		self._sincronizar_historico_de_etapas()
		self._limpar_carimbos_de_etapa_desmarcada()
		self._sincronizar_passagem_pela_fila()

	def on_update(self):
		self._remover_da_fila_ao_sair()

	def _status_antes_do_save(self):
		anterior = self.get_doc_before_save()
		return anterior.status if anterior else None

	def _sincronizar_passagem_pela_fila(self):
		"""Abre e fecha a passagem pela fila de espera junto com o ``status``.

		Entrar na fila grava o status de onde o jovem veio: é para ele que o jovem volta
		quando é chamado (ver ``gris.api.recepcao_fila.status_de_retorno``). Sair grava
		quando e para onde. Mora no ``validate`` pelo mesmo motivo do histórico de etapas:
		portal, MCP e Desk passam todos por aqui. Etapas não são tocadas.
		"""
		antes = self._status_antes_do_save()
		if self.status == antes:
			return

		if self.status == STATUS_FILA:
			if not passagem_aberta(self):
				self.append(
					CAMPO_HISTORICO,
					{"entrada_em": now_datetime(), "status_anterior": antes or ""},
				)
		elif antes == STATUS_FILA:
			linha = passagem_aberta(self)
			if linha:
				linha.saida_em = now_datetime()
				linha.status_posterior = self.status

	def _remover_da_fila_ao_sair(self):
		"""Quem deixou o status "Fila de espera" não ocupa mais lugar na fila.

		Cobre a saída por qualquer caminho — inclusive trocar o status pelo Desk —, para a
		entrada não ficar órfã na página da fila.
		"""
		if self._status_antes_do_save() == STATUS_FILA and self.status != STATUS_FILA:
			frappe.db.delete(DOCTYPE_FILA, {"associado": self.name})

	def _implicar_boleto_da_efetivacao(self):
		"""Registro efetivado implica o boleto daquele registro gerado.

		O boleto é a etapa imediatamente anterior à efetivação, no provisório e no
		definitivo: não existe registro efetivado sem boleto emitido e pago. Quem marca a
		efetivação direto — a bolinha da timeline, o Desk, o MCP ou, no provisório, a criação
		do Associado —
		deixaria a etapa do boleto aberta, e o funil cobraria um boleto de quem já está
		registrado. Justamente a lista que a etapa existe para mostrar (boletos emitidos
		esperando pagamento) é a que ficaria errada.

		Mora no ``validate``, antes do histórico de etapas, pelo mesmo motivo dele: é o único
		ponto por onde todos esses caminhos passam. Desmarcar a efetivação não desmarca o
		boleto — ele continua tendo sido emitido.
		"""
		for efetivacao, boleto in BOLETO_POR_EFETIVACAO.items():
			if self.get(efetivacao) and not self.get(boleto):
				self.set(boleto, 1)

	def _limpar_carimbos_de_etapa_desmarcada(self):
		"""Solta as mensagens da etapa que acabou de ser desmarcada.

		Mora no ``validate`` pelo mesmo motivo do histórico de etapas: é por aqui que passam
		todos os caminhos que desmarcam (bolinha da timeline, ferramentas MCP e o Desk), e
		nenhum deles precisa lembrar de limpar carimbo.
		"""
		anterior = self.get_doc_before_save()
		if not anterior:
			return

		for campo, carimbos in CARIMBOS_POR_ETAPA.items():
			if self.get(campo) or not anterior.get(campo):
				continue
			for carimbo in carimbos:
				self.set(carimbo, None)

	def _sincronizar_historico_de_etapas(self):
		"""Carimba quem concluiu cada etapa e quando, para o ícone de informação da timeline.

		Mora no ``validate`` de propósito: é o único ponto por onde passam todos os
		caminhos que marcam etapa (bolinha da timeline, botões da visão geral, formulário
		do responsável, criação do Associado e as ferramentas MCP), então nenhum deles
		precisa lembrar de registrar o histórico.

		Desmarcar apaga a linha, para que remarcar produza um carimbo novo em vez de
		ressuscitar o antigo. Etapas que já estavam concluídas antes desta rotina existir
		entram sem data nem autor: a interface diz que o dado não foi registrado em vez de
		atribuir a conclusão a quem apenas salvou o documento depois.
		"""
		anterior = self.get_doc_before_save()
		registradas = {linha.etapa: linha for linha in self.historico_de_etapas}

		for campo in CAMPOS_DE_ETAPA:
			if self.get(campo):
				if campo in registradas:
					continue
				ja_estava_concluida = bool(anterior.get(campo)) if anterior else False
				self.append(
					"historico_de_etapas",
					{
						"etapa": campo,
						"concluida_em": None if ja_estava_concluida else now_datetime(),
						"concluido_por": None if ja_estava_concluida else frappe.session.user,
					},
				)
			elif campo in registradas:
				self.historico_de_etapas.remove(registradas[campo])

	def _sincronizar_data_aguardar_dados(self):
		"""Marca desde quando o jovem está parado em "Aguardar Dados".

		A data é a base da escada de lembretes de preenchimento (ver
		``gris.api.recepcao_mensagens.enviar_lembretes_dados_registro``). Sair do status
		zera a data e o controle de envio para que um retorno recomece a cadência do zero.
		"""
		if self.status == STATUS_AGUARDAR_DADOS:
			if not self.data_status_aguardar_dados:
				self.data_status_aguardar_dados = today()
		else:
			self.data_status_aguardar_dados = None
			self.data_lembrete_dados = None

	def _sincronizar_data_registro_provisorio(self):
		"""Mantém a data de ativação do registro provisório em sincronia com o flag.

		A data alimenta o aviso automático de seguimento (ver
		``gris.api.registro_provisorio_notificacoes``). Ao desmarcar o flag, a data e o
		controle de aviso são limpos para que um novo ciclo recomece do zero.
		"""
		if self.registro_provisorio_efetivado:
			if not self.data_registro_provisorio_efetivado:
				self.data_registro_provisorio_efetivado = today()
		else:
			self.data_registro_provisorio_efetivado = None
			self.data_aviso_seguimento_provisorio = None

	def on_trash(self):
		"""Limpa referências em Responsavel Vinculo ao excluir Novo Associado."""
		vinculos = frappe.get_all(
			"Responsavel Vinculo",
			filters={"beneficiario_novo_associado": self.name},
			pluck="name",
		)
		for vinculo_name in vinculos:
			frappe.db.set_value("Responsavel Vinculo", vinculo_name, "beneficiario_novo_associado", None)

		# O log guarda o texto das mensagens, com nome e telefone de quem recebeu. Sair do
		# funil (desistência ou recepção finalizada) apaga o jovem; o histórico das mensagens
		# dele não pode sobreviver a isso.
		frappe.db.delete("Log de Mensagem", {"novo_associado": self.name})
		# E as notificações da central (do responsável) que falam deste jovem.
		from gris.utils.notificacoes import apagar_notificacoes_de

		apagar_notificacoes_de("Novo Associado", self.name)


def obter_faixas_de_ramo():
	"""Idades de transição configuradas no Single ``Vagas``, do ramo mais novo ao mais velho.

	Lida uma vez por rotina e repassada para ``ramo_por_data_de_nascimento`` para
	evitar uma consulta ao Single por registro avaliado.
	"""
	vagas = frappe.get_single("Vagas")
	return [(ramo, float(vagas.get(campo) or 0)) for ramo, campo in CAMPOS_DE_TRANSICAO]


def idade_decimal(data_de_nascimento, hoje=None):
	"""Idade em anos com a fração de meses (10 anos e 6 meses -> 10.5)."""
	nascimento = getdate(data_de_nascimento)
	hoje = getdate(hoje or today())

	anos = hoje.year - nascimento.year
	meses = hoje.month - nascimento.month
	if hoje.day < nascimento.day:
		meses -= 1
	if meses < 0:
		anos -= 1
		meses += 12

	return anos + meses / 12


def ramo_por_data_de_nascimento(data_de_nascimento, faixas=None, hoje=None):
	"""Retorna o ramo correspondente à idade decimal calculada da data de nascimento.

	Usa as idades de transição definidas no Single ``Vagas`` como limite superior
	de cada ramo: se a idade for maior que a idade de transição, o jovem é
	promovido ao próximo ramo. O último ramo (Pioneiro) acolhe qualquer idade acima.
	"""
	if not data_de_nascimento:
		return None

	faixas = faixas or obter_faixas_de_ramo()
	idade = idade_decimal(data_de_nascimento, hoje)

	for nome, idade_transicao in faixas[:-1]:
		if idade <= idade_transicao:
			return nome
	return faixas[-1][0]


def atualizar_ramos_por_idade():
	"""Recalcula diariamente o ramo de todos os Novo Associado pela idade atual.

	O ramo é gravado uma vez em ``before_insert`` e envelhece junto com o jovem: sem
	esta rotina, quem cruza a idade de transição continua registrado no ramo antigo e
	distorce a ocupação de vagas e a fila de espera. As linhas de ``Fila de Espera``
	que apontam para o registro são sincronizadas com o mesmo ramo.

	Rodada pelo scheduler (``daily`` em ``hooks.py``). Recalcular é a regra: um ramo
	definido manualmente (ex.: pela recepção em ``gris.api.recepcao``) volta para o
	ramo da idade no próximo ciclo.
	"""
	logger = obter_logger("novos_associados")
	faixas = obter_faixas_de_ramo()
	hoje = getdate(today())

	registros = frappe.get_all(
		"Novo Associado",
		fields=["name", "nome_completo", "data_de_nascimento", "ramo"],
	)

	# Uma consulta só: a fila é pequena e evita um get_value por registro avaliado.
	fila_por_associado = {}
	for linha in frappe.get_all("Fila de Espera", fields=["name", "associado", "ramo"]):
		if linha.associado:
			fila_por_associado.setdefault(linha.associado, []).append(linha)

	logger.info(f"Avaliando o ramo de {len(registros)} novo(s) associado(s).")

	promovidos = 0
	sem_dados = 0
	fila_sincronizada = 0
	for registro in registros:
		if not registro.data_de_nascimento:
			sem_dados += 1
			logger.warning(
				f"{registro.nome_completo or registro.name} sem data de nascimento — ramo nao recalculado."
			)
			continue

		ramo = ramo_por_data_de_nascimento(registro.data_de_nascimento, faixas, hoje)
		linhas_desatualizadas = [
			linha for linha in fila_por_associado.get(registro.name, []) if linha.ramo != ramo
		]
		if registro.ramo == ramo and not linhas_desatualizadas:
			continue

		if registro.ramo != ramo:
			frappe.db.set_value("Novo Associado", registro.name, "ramo", ramo)
			promovidos += 1
			logger.info(
				f"{registro.nome_completo or registro.name} mudou de {registro.ramo or '—'} "
				f"para {ramo} ({idade_decimal(registro.data_de_nascimento, hoje):.1f} anos)."
			)

		for linha in linhas_desatualizadas:
			# Mudou de ramo, entra no fim da fila do ramo novo.
			frappe.db.set_value(
				"Fila de Espera", linha.name, {"ramo": ramo, "posicao": proxima_posicao(ramo)}
			)
			fila_sincronizada += 1

		# Commit por registro: a promoção de ramo de cada jovem é independente.
		# Um erro em um registro adiante não pode desfazer os já promovidos.
		frappe.db.commit()  # nosemgrep

	metrica("avaliados", len(registros), incrementar=False)
	metrica("promovidos", promovidos, incrementar=False)
	metrica("fila_sincronizada", fila_sincronizada, incrementar=False)
	metrica("sem_dados", sem_dados, incrementar=False)
	definir_resumo(
		f"{promovidos} novo(s) associado(s) mudaram de ramo (de {len(registros)} avaliados; "
		f"{fila_sincronizada} linha(s) da fila de espera sincronizada(s); "
		f"{sem_dados} sem data de nascimento)."
	)
