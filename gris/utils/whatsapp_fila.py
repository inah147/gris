"""Drenador da fila de envio do WhatsApp: decide quando cada mensagem pode sair.

O GRIS fala com o WhatsApp pela Evolution API em modo Baileys (WhatsApp Web), e o WhatsApp não
publica limite para isso: ele desvincula o aparelho quando o padrão parece de robô. Aconteceu
duas vezes, as duas por rajada para contatos que nunca tinham falado com o GRIS:

- 24/10/2026: ~150 PDFs do lembrete da festa em dois minutos.
- 01/12/2026: 101 mensagens em nove minutos (cobrança do mês e régua de vencimento, às 9h),
  já com 4-6 s entre uma e outra, para 80 números frios e com texto quase igual. 78% ficaram
  com um tique só (SERVER_ACK) antes de o WhatsApp derrubar o aparelho.

Em 28/11, 623 avisos do calendário para 7 contatos conhecidos não derrubaram nada. O que pesa é o
ritmo de contatos frios, e é ele que a fila controla:

- janela de horário; intervalo aleatório entre mensagens, maior para contato frio; pausa longa
  a cada tantas mensagens;
- tetos por hora e por dia, no total e de contatos frios distintos;
- aquecimento (tetos a 40%, intervalos em dobro) nos 7 dias depois de uma reconexão;
- disjuntores: instância fora do ar (nada sai e nada vira "Falhou") e entrega degradada (a
  maioria das mensagens recentes sem confirmação, o sinal que antecede o bloqueio).

Roda a cada minuto (``scheduler_events``), segura o lock de envio e trabalha até 20 s. Os
números ficam em Configuracoes WhatsApp; campo vazio ou 0 usa o padrão daqui.

Festas e contribuições saem pela API oficial da Meta (``provedor = "Meta"`` no Log de
Mensagem). Lá não há aparelho para ser desvinculado: ``drenar_fila_meta`` manda essas linhas
sem intervalo nem teto, só dentro da janela de horário, e todo o ritmo acima vale apenas para
as linhas da Evolution.
"""

from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

import frappe
from frappe.utils import add_days, cint, flt, get_datetime, getdate, now_datetime

from gris.utils.job_logger import definir_resumo, obter_logger
from gris.utils.whatsapp import (
	ENVIO_BOTOES,
	ENVIO_GRUPO,
	ENVIO_MIDIA,
	ENVIO_MODELO,
	ENVIO_PARTICIPANTES,
	ENVIO_TEXTO,
	ESTADO_CONECTADO,
	LOCK_ENVIO,
	LOG_DOCTYPE,
	PROVEDOR_META,
	RETORNOS,
	SETTINGS_DOCTYPE,
	STATUS_CANCELADA,
	STATUS_ENVIADA,
	STATUS_FALHOU,
	STATUS_NA_FILA,
	_adicionar_participantes_no_grupo_sync,
	_e_grupo,
	_enviar_mensagem_formatada_sync,
	_enviar_midia_sync,
	_enviar_para_grupo_sync,
	_enviar_texto_sync,
	_get_config,
	_ultimo_envio_em,
	estado_da_conexao,
)
from gris.utils.whatsapp_errors import (
	WhatsAppConfigurationError,
	WhatsAppDesconectadoError,
	WhatsAppNumberNotFoundError,
	WhatsAppRequestError,
	WhatsAppTalvezEntregueError,
)

NOME_LOGGER = "whatsapp_fila"

# Uma rodada por minuto; a próxima continua de onde esta parou. Curta de propósito: a produção
# tem dois workers (compose.yaml), e a rodada não pode tomar um deles esperando o intervalo.
# Com uma rodada por minuto, isso dá no máximo ~60 mensagens por hora, acima do teto padrão.
DURACAO_DA_RODADA = 20
# A fila inteira é olhada (sem o payload): com o teto de frios estourado, a mensagem para um
# contato conhecido pode estar atrás de centenas de cobranças para contatos frios.
CANDIDATAS_POR_CONSULTA = 5000

# ─── API oficial da Meta ──────────────────────────────────────────────────────
LOCK_ENVIO_META = "gris_whatsapp_envio_meta"
DURACAO_DA_RODADA_META = 40
MAXIMO_POR_RODADA_META = 60

# ─── Ritmo padrão ─────────────────────────────────────────────────────────────
PADROES = {
	"hora_inicio_envio": 8,
	"hora_fim_envio": 20,
	"teto_por_hora": 40,
	"teto_frios_por_hora": 15,
	"teto_por_dia": 150,
	"teto_frios_por_dia": 50,
	"intervalo_quente_min": 20,
	"intervalo_quente_max": 40,
	"intervalo_frio_min": 60,
	"intervalo_frio_max": 150,
	"pausa_a_cada": 15,
	"pausa_min_minutos": 5,
	"pausa_max_minutos": 10,
}
FATOR_TETOS_NO_AQUECIMENTO = 0.4
FATOR_INTERVALOS_NO_AQUECIMENTO = 2
DIAS_DE_AQUECIMENTO = 7

# ─── Contato frio ou conhecido ────────────────────────────────────────────────
# Quem leu alguma mensagem do GRIS nesse período já tem a conversa aberta.
JANELA_CONTATO_CONHECIDO = timedelta(days=120)
# A segunda mensagem da mesma conversa (o PDF depois do texto) não é um contato novo.
JANELA_CONVERSA_EM_CURSO = timedelta(hours=6)

# ─── Disjuntor de entrega ─────────────────────────────────────────────────────
# Em 01/12, 78% das mensagens da rajada ficaram com um tique só antes da queda.
AMOSTRA_DE_ENTREGA = 20
AMOSTRA_MINIMA = 10
PROPORCAO_SEM_ENTREGA = 0.6
# A conciliação de entrega roda a cada 15 minutos: antes disso "aguardando" não diz nada.
IDADE_MINIMA_PARA_JULGAR = timedelta(minutes=30)
JANELA_DO_DISJUNTOR = timedelta(hours=24)
PAUSA_POR_ENTREGA = timedelta(hours=6)
ENTREGAS_RASTREAVEIS = ("Aguardando confirmação", "Entregue", "Lida", "Sem confirmação", "Erro na entrega")
ENTREGAS_PRESAS = ("Aguardando confirmação", "Sem confirmação")

# ─── Novas tentativas ─────────────────────────────────────────────────────────
# Só falha que garantidamente não entregou (Evolution fora do ar, 429/502/503/504) volta para
# a fila; um 500 ou um tempo esgotado podem ter entregado, e repetir duplicaria a mensagem.
ESPERA_ENTRE_TENTATIVAS = (timedelta(minutes=5), timedelta(minutes=15), timedelta(minutes=60))
STATUS_RETENTAVEIS = {429, 502, 503, 504}

LIMITE_DO_AGRUPAMENTO = 3500
SEPARADOR_DO_AGRUPAMENTO = "\n\n· · ·\n\n"


@dataclass(frozen=True)
class Ritmo:
	hora_inicio: int
	hora_fim: int
	teto_hora: int
	teto_frios_hora: int
	teto_dia: int
	teto_frios_dia: int
	quente: tuple[float, float]
	frio: tuple[float, float]
	pausa_a_cada: int
	pausa: tuple[float, float]
	aquecendo: bool


class _Parar(Exception):
	"""Encerra a rodada; a mensagem diz por quê."""


def _valor(config: dict, campo: str) -> int:
	return cint(config.get(campo)) or PADROES[campo]


def ritmo_configurado(config: dict, hoje=None) -> Ritmo:
	"""Os limites que valem hoje, com os padrões no lugar do que não foi preenchido."""
	hoje = getdate(hoje) if hoje else getdate()
	aquecimento_ate = config.get("aquecimento_ate")
	aquecendo = bool(aquecimento_ate) and getdate(aquecimento_ate) >= hoje
	tetos = FATOR_TETOS_NO_AQUECIMENTO if aquecendo else 1
	intervalos = FATOR_INTERVALOS_NO_AQUECIMENTO if aquecendo else 1

	def teto(campo: str) -> int:
		return max(1, int(_valor(config, campo) * tetos))

	def faixa(minimo: str, maximo: str, unidade: int = 1) -> tuple[float, float]:
		baixo = _valor(config, minimo) * unidade * intervalos
		alto = max(_valor(config, maximo) * unidade * intervalos, baixo)
		return float(baixo), float(alto)

	return Ritmo(
		hora_inicio=_valor(config, "hora_inicio_envio"),
		hora_fim=_valor(config, "hora_fim_envio"),
		teto_hora=teto("teto_por_hora"),
		teto_frios_hora=teto("teto_frios_por_hora"),
		teto_dia=teto("teto_por_dia"),
		teto_frios_dia=teto("teto_frios_por_dia"),
		quente=faixa("intervalo_quente_min", "intervalo_quente_max"),
		frio=faixa("intervalo_frio_min", "intervalo_frio_max"),
		pausa_a_cada=_valor(config, "pausa_a_cada"),
		pausa=faixa("pausa_min_minutos", "pausa_max_minutos", unidade=60),
		aquecendo=aquecendo,
	)


def _configuracao() -> dict:
	"""Lê a configuração direto do banco (sem cache), a cada mensagem."""
	return frappe.db.get_singles_dict(SETTINGS_DOCTYPE)


def _commit() -> None:
	# A fila é compartilhada entre rodadas e workers: o que esta rodada decidiu (enviada,
	# devolvida, pausada) precisa valer antes da próxima mensagem.
	frappe.db.commit()  # nosemgrep


# ─── Rodada ───────────────────────────────────────────────────────────────────


def drenar_fila() -> None:
	"""Scheduler (a cada minuto): manda as mensagens da fila que o ritmo permitir."""
	if not cint(frappe.db.get_single_value(SETTINGS_DOCTYPE, "habilitar_integracao")):
		definir_resumo("Integração com o WhatsApp desligada: a fila não anda.")
		return

	obtido = frappe.db.sql("SELECT GET_LOCK(%s, 0)", (LOCK_ENVIO,))
	if not obtido or obtido[0][0] != 1:
		definir_resumo("Outra rodada da fila ainda está enviando.")
		return
	try:
		enviadas, motivo = _drenar(time.monotonic() + DURACAO_DA_RODADA)
	finally:
		frappe.db.sql("SELECT RELEASE_LOCK(%s)", (LOCK_ENVIO,))
	definir_resumo(f"{enviadas} mensagem(ns) enviada(s). {motivo}")


def _drenar(limite: float) -> tuple[int, str]:
	"""Envia até o fim da rodada ou até o ritmo mandar parar. Devolve (enviadas, por que parou)."""
	logger = obter_logger(NOME_LOGGER)
	cancelar_vencidas()
	enviadas = 0
	try:
		config_evolution = _get_config()
	except WhatsAppConfigurationError as erro:
		return enviadas, str(erro)

	try:
		while True:
			agora = now_datetime()
			config = _configuracao()
			ritmo = ritmo_configurado(config, agora.date())
			_verificar_janela_e_pausa(config, ritmo, agora)

			linha, frio = proxima_linha(ritmo, agora)

			espera = (liberado_em(config, ritmo, frio, agora) - agora).total_seconds()
			if espera > 0:
				if time.monotonic() + espera > limite:
					raise _Parar(f"Próxima mensagem em {int(espera)} s.")
				time.sleep(espera)
				continue

			_verificar_conexao(config, config_evolution, agora)
			if entrega_degradada(config, agora):
				pausar(
					"A maioria das mensagens recentes ficou sem confirmação de entrega, o sinal que "
					"antecedeu os bloqueios do número.",
					PAUSA_POR_ENTREGA,
				)
				raise _Parar("Fila pausada: entrega degradada.")

			_registrar_vez(config, ritmo)
			if enviar_linha(linha, frio):
				enviadas += 1
			# O intervalo conta da última tentativa, deu certo ou não: as duas passaram pelo
			# WhatsApp (a Evolution consulta o número antes de mandar).
			frappe.db.set_single_value(SETTINGS_DOCTYPE, "ultimo_envio_em", now_datetime())
			_commit()
	except _Parar as parada:
		return enviadas, str(parada)
	except Exception:
		logger.exception("Falha inesperada na rodada da fila do WhatsApp.")
		frappe.log_error(frappe.get_traceback(), "WhatsApp: rodada da fila")
		return enviadas, "Rodada interrompida por erro; ver Error Log."


def _verificar_janela_e_pausa(config: dict, ritmo: Ritmo, agora: datetime) -> None:
	pausado_ate = config.get("pausado_ate")
	if pausado_ate and get_datetime(pausado_ate) > agora:
		raise _Parar(f"Fila pausada até {get_datetime(pausado_ate):%d/%m %H:%M}.")
	if not ritmo.hora_inicio <= agora.hour < ritmo.hora_fim:
		raise _Parar(f"Fora da janela de envio ({ritmo.hora_inicio}h-{ritmo.hora_fim}h).")


def _verificar_conexao(config: dict, config_evolution: dict, agora: datetime) -> None:
	"""Instância fora: nada sai e nada vira "Falhou". Na volta, começa o aquecimento."""
	try:
		estado = estado_da_conexao(config_evolution)
	except Exception as erro:
		raise _Parar(f"A Evolution não respondeu à consulta da conexão: {erro}") from erro

	if estado != ESTADO_CONECTADO:
		if not config.get("desconectado_desde"):
			frappe.db.set_single_value(SETTINGS_DOCTYPE, "desconectado_desde", agora)
			_commit()
		raise _Parar(f"WhatsApp desconectado (estado: {estado}); as mensagens esperam na fila.")

	if config.get("desconectado_desde"):
		ate = add_days(agora.date(), DIAS_DE_AQUECIMENTO)
		frappe.db.set_single_value(
			SETTINGS_DOCTYPE, {"desconectado_desde": None, "aquecimento_ate": ate, "envios_desde_pausa": 0}
		)
		_commit()
		obter_logger(NOME_LOGGER).info(f"WhatsApp reconectado; aquecimento até {ate}.")


# ─── Qual mensagem e quando ───────────────────────────────────────────────────


def proxima_linha(ritmo: Ritmo, agora: datetime) -> tuple[frappe._dict, bool]:
	"""A próxima mensagem que cabe nos tetos, e se ela vai para um contato frio.

	Ordem: prioridade, depois quem pode sair há mais tempo. Uma mensagem para contato frio que
	estoure o teto de frios fica para depois, e a fila segue com as de contato conhecido.
	"""
	candidatas = frappe.get_all(
		LOG_DOCTYPE,
		filters={"status": STATUS_NA_FILA, "nao_antes_de": ["<=", agora], "provedor": ["!=", PROVEDOR_META]},
		fields=["name", "tipo_envio", "destino"],
		order_by="prioridade desc, nao_antes_de asc, creation asc",
		limit=CANDIDATAS_POR_CONSULTA,
	)
	if not candidatas:
		raise _Parar("Fila vazia.")

	uso = uso_do_ritmo(agora)
	if uso["hora"] >= ritmo.teto_hora:
		raise _Parar(f"Teto de {ritmo.teto_hora} mensagens por hora atingido.")
	if uso["dia"] >= ritmo.teto_dia:
		raise _Parar(f"Teto de {ritmo.teto_dia} mensagens por dia atingido.")

	conhecidos = contatos_conhecidos([c.destino for c in candidatas], agora)
	for candidata in candidatas:
		frio = e_contato_frio(candidata, conhecidos)
		if frio:
			novo_na_hora = candidata.destino not in uso["frios_hora"]
			novo_no_dia = candidata.destino not in uso["frios_dia"]
			if (novo_na_hora and len(uso["frios_hora"]) >= ritmo.teto_frios_hora) or (
				novo_no_dia and len(uso["frios_dia"]) >= ritmo.teto_frios_dia
			):
				continue
		return _linha_completa(candidata.name), frio

	raise _Parar("Teto de contatos frios atingido; só há mensagens para contatos frios na fila.")


def _linha_completa(name: str) -> frappe._dict:
	return frappe.db.get_value(
		LOG_DOCTYPE,
		name,
		[
			"name",
			"tipo_envio",
			"destino",
			"destinatario_numero",
			"payload",
			"tentativas",
			"chave_agrupamento",
			"retorno",
			"referencia_name",
		],
		as_dict=True,
	)


def e_contato_frio(linha, conhecidos: set[str]) -> bool:
	if linha.tipo_envio in (ENVIO_GRUPO, ENVIO_PARTICIPANTES) or _e_grupo(linha.destino):
		return False
	return linha.destino not in conhecidos


def contatos_conhecidos(destinos: list[str], agora: datetime) -> set[str]:
	"""Dos destinos pedidos, os que leram mensagem do GRIS ou já estão numa conversa recente."""
	destinos = [d for d in set(destinos) if d]
	if not destinos:
		return set()
	linhas = frappe.db.sql(
		"""
		SELECT DISTINCT `destino`
		  FROM `tabLog de Mensagem`
		 WHERE `destino` IN %(destinos)s
		   AND `status` = %(enviada)s
		   AND IFNULL(`provedor`, '') != %(meta)s
		   AND (
		       (`entrega` = 'Lida' AND `enviada_em` >= %(desde_leitura)s)
		       OR `enviada_em` >= %(desde_conversa)s
		   )
		""",
		{
			"destinos": tuple(destinos),
			"enviada": STATUS_ENVIADA,
			"meta": PROVEDOR_META,
			"desde_leitura": agora - JANELA_CONTATO_CONHECIDO,
			"desde_conversa": agora - JANELA_CONVERSA_EM_CURSO,
		},
	)
	return {linha[0] for linha in linhas}


def uso_do_ritmo(agora: datetime) -> dict:
	"""Quanto já saiu na última hora e hoje: mensagens e contatos frios distintos.

	Conta tentativas reais (``tentativas > 0``), tenham dado certo ou não: cada uma passou pelo
	WhatsApp. Mensagens agrupadas contam uma vez só, pelo id que a Evolution devolveu.
	"""
	inicio_do_dia = datetime.combine(agora.date(), datetime.min.time())
	desde = min(agora - timedelta(hours=1), inicio_do_dia)
	linhas = frappe.db.sql(
		"""
		SELECT COALESCE(NULLIF(`id_mensagem`, ''), `name`) AS envio,
		       `enviada_em`, `contato_frio`, `destino`, `status`
		  FROM `tabLog de Mensagem`
		 WHERE `status` IN %(status)s
		   AND `tentativas` > 0
		   AND `enviada_em` >= %(desde)s
		   AND IFNULL(`provedor`, '') != %(meta)s
		""",
		{"status": (STATUS_ENVIADA, STATUS_FALHOU), "desde": desde, "meta": PROVEDOR_META},
		as_dict=True,
	)
	uma_hora = agora - timedelta(hours=1)
	envios_hora: set[str] = set()
	envios_dia: set[str] = set()
	frios_hora: set[str] = set()
	frios_dia: set[str] = set()
	for linha in linhas:
		enviada_em = get_datetime(linha.enviada_em)
		na_hora = enviada_em >= uma_hora
		no_dia = enviada_em >= inicio_do_dia
		if na_hora:
			envios_hora.add(linha.envio)
		if no_dia:
			envios_dia.add(linha.envio)
		if linha.contato_frio and linha.status == STATUS_ENVIADA:
			if na_hora:
				frios_hora.add(linha.destino)
			if no_dia:
				frios_dia.add(linha.destino)
	return {
		"hora": len(envios_hora),
		"dia": len(envios_dia),
		"frios_hora": frios_hora,
		"frios_dia": frios_dia,
	}


def liberado_em(config: dict, ritmo: Ritmo, frio: bool, agora: datetime) -> datetime:
	"""Quando a próxima mensagem pode sair, contado do último envio bem-sucedido.

	O sorteio do intervalo fica gravado (``sorteio_intervalo``): sortear de novo a cada rodada
	puxaria o intervalo para o mínimo, porque cada rodada teria uma chance nova de tirar pouco.
	"""
	ultimo = _ultimo_envio_em()
	if not ultimo:
		return agora
	sorteio = flt(config.get("sorteio_intervalo"))
	if not 0 <= sorteio <= 1:
		sorteio = random.random()
	if cint(config.get("envios_desde_pausa")) >= ritmo.pausa_a_cada:
		baixo, alto = ritmo.pausa
	else:
		baixo, alto = ritmo.frio if frio else ritmo.quente
	return get_datetime(ultimo) + timedelta(seconds=baixo + sorteio * (alto - baixo))


def _registrar_vez(config: dict, ritmo: Ritmo) -> None:
	"""Sorteia o próximo intervalo e conta a mensagem para a pausa longa."""
	contador = cint(config.get("envios_desde_pausa"))
	contador = 1 if contador >= ritmo.pausa_a_cada else contador + 1
	frappe.db.set_single_value(
		SETTINGS_DOCTYPE, {"sorteio_intervalo": random.random(), "envios_desde_pausa": contador}
	)


# ─── Disjuntor de entrega ─────────────────────────────────────────────────────


def entrega_degradada(config: dict, agora: datetime) -> bool:
	"""Se a maioria das últimas mensagens a pessoas ficou sem confirmação de entrega.

	Só olha o que saiu depois da última pausa: sem isso, as mesmas mensagens presas pausariam a
	fila de novo assim que a pausa acabasse.
	"""
	desde = agora - JANELA_DO_DISJUNTOR
	pausado_ate = config.get("pausado_ate")
	if pausado_ate and get_datetime(pausado_ate) > desde:
		desde = get_datetime(pausado_ate)
	entregas = frappe.get_all(
		LOG_DOCTYPE,
		filters=[
			["status", "=", STATUS_ENVIADA],
			["entrega", "in", ENTREGAS_RASTREAVEIS],
			["tentativas", ">", 0],
			["provedor", "!=", PROVEDOR_META],
			["enviada_em", ">=", desde],
			["enviada_em", "<=", agora - IDADE_MINIMA_PARA_JULGAR],
		],
		pluck="entrega",
		order_by="enviada_em desc",
		limit=AMOSTRA_DE_ENTREGA,
	)
	if len(entregas) < AMOSTRA_MINIMA:
		return False
	presas = sum(1 for entrega in entregas if entrega in ENTREGAS_PRESAS)
	return presas / len(entregas) >= PROPORCAO_SEM_ENTREGA


def pausar(motivo: str, duracao: timedelta) -> None:
	"""Pausa a fila e avisa por e-mail quem cuida do WhatsApp."""
	from gris.utils.whatsapp_monitor import avisar_fila_pausada

	ate = now_datetime() + duracao
	frappe.db.set_single_value(SETTINGS_DOCTYPE, {"pausado_ate": ate, "motivo_pausa": motivo})
	_commit()
	obter_logger(NOME_LOGGER).warning(f"Fila do WhatsApp pausada até {ate}: {motivo}")
	try:
		avisar_fila_pausada(motivo, ate)
	except Exception:
		frappe.log_error(frappe.get_traceback(), "WhatsApp: aviso de fila pausada")


# ─── Envio de uma linha ───────────────────────────────────────────────────────


def enviar_linha(linha, frio: bool) -> bool:
	"""Tenta mandar a linha. ``True`` se saiu; devolve para a fila o que pode tentar de novo."""
	tentativas = cint(linha.tentativas) + 1
	frappe.db.set_value(
		LOG_DOCTYPE,
		linha.name,
		{"tentativas": tentativas, "contato_frio": 1 if frio else 0},
		update_modified=False,
	)
	argumentos = json.loads(linha.payload or "{}")
	agrupadas: list[str] = []
	if linha.chave_agrupamento and linha.tipo_envio == ENVIO_TEXTO:
		argumentos["mensagem"], agrupadas = _juntar_agrupadas(linha, argumentos.get("mensagem") or "")

	observacao = ""
	try:
		try:
			_ENVIOS[linha.tipo_envio](argumentos, linha.name)
		except (WhatsAppDesconectadoError, WhatsAppNumberNotFoundError, WhatsAppTalvezEntregueError):
			raise
		except Exception as erro:
			alternativo = _envio_alternativo(linha.tipo_envio, argumentos)
			if not alternativo or _retentavel(erro):
				raise
			# A mídia foi recusada (arquivo grande, formato): vai o texto com o link no lugar.
			alternativo(linha.name)
			observacao = f"Arquivo não enviado ({erro}); enviado só o texto."
	except WhatsAppDesconectadoError as erro:
		_devolver(linha.name, tentativas - 1, agora_mais=None, erro=str(erro))
		_commit()
		raise _Parar("WhatsApp desconectado; as mensagens esperam na fila.") from erro
	except Exception as erro:
		if _retentavel(erro) and tentativas < len(ESPERA_ENTRE_TENTATIVAS) + 1:
			_devolver(
				linha.name, tentativas, agora_mais=ESPERA_ENTRE_TENTATIVAS[tentativas - 1], erro=str(erro)
			)
			return False
		frappe.db.set_value(LOG_DOCTYPE, linha.name, "payload", None, update_modified=False)
		_concluir(linha, {"enviado": False, "erro": str(erro)})
		return False

	if agrupadas:
		_marcar_agrupadas_como_enviadas(linha.name, agrupadas)
	_concluir(linha, {"enviado": True, "erro": "", "observacao": observacao})
	return True


def _envio_alternativo(tipo_envio: str, argumentos: dict):
	"""O envio que substitui a mídia recusada, ou ``None`` quando não há."""
	if tipo_envio == ENVIO_MIDIA and argumentos.get("texto_alternativo"):
		return lambda log_name: _enviar_texto_sync(
			argumentos["numero"], argumentos["texto_alternativo"], log_name=log_name
		)
	if tipo_envio == ENVIO_MODELO and argumentos.get("modelo_alternativo"):
		from gris.utils.whatsapp_meta import _enviar_modelo_sync

		return lambda log_name: _enviar_modelo_sync(
			argumentos["numero"],
			argumentos["modelo_alternativo"],
			argumentos.get("parametros_alternativos") or {},
			conteudo=_conteudo_da_linha(log_name),
			log_name=log_name,
		)
	return None


def _conteudo_da_linha(name: str) -> str:
	return frappe.db.get_value(LOG_DOCTYPE, name, "conteudo") or ""


def _retentavel(erro: Exception) -> bool:
	if isinstance(erro, WhatsAppTalvezEntregueError) or not isinstance(erro, WhatsAppRequestError):
		return False
	if erro.status_code is None:
		# Sem status HTTP, só a falha de conexão com a Evolution garante que o pedido nem
		# chegou (`_post`); tipo de mídia inválido e afins não mudam numa nova tentativa.
		return "Falha de conexão" in str(erro)
	return erro.status_code in STATUS_RETENTAVEIS


def _devolver(name: str, tentativas: int, *, agora_mais: timedelta | None, erro: str) -> None:
	valores = {"status": STATUS_NA_FILA, "tentativas": tentativas, "erro": erro[:2000]}
	if agora_mais:
		valores["nao_antes_de"] = now_datetime() + agora_mais
	frappe.db.set_value(LOG_DOCTYPE, name, valores, update_modified=False)


def _concluir(linha, resultado: dict) -> None:
	"""Avisa quem pediu a mensagem. Uma falha aqui não desfaz o envio."""
	if not linha.retorno:
		return
	caminho = RETORNOS.get(linha.retorno)
	if not caminho:
		return
	try:
		frappe.get_attr(caminho)(linha.referencia_name, {**resultado, "numero": linha.destinatario_numero})
	except Exception:
		frappe.log_error(frappe.get_traceback(), f"WhatsApp: retorno {linha.retorno} ({linha.name})")


def _juntar_agrupadas(linha, primeira: str) -> tuple[str, list[str]]:
	"""Junta numa mensagem só os textos na fila com a mesma chave, até o limite de tamanho."""
	outras = frappe.get_all(
		LOG_DOCTYPE,
		filters={
			"status": STATUS_NA_FILA,
			"chave_agrupamento": linha.chave_agrupamento,
			"tipo_envio": ENVIO_TEXTO,
			"name": ["!=", linha.name],
		},
		fields=["name", "payload"],
		order_by="creation asc",
	)
	partes = [primeira]
	juntadas: list[str] = []
	tamanho = len(primeira)
	for outra in outras:
		texto = json.loads(outra.payload or "{}").get("mensagem") or ""
		if tamanho + len(SEPARADOR_DO_AGRUPAMENTO) + len(texto) > LIMITE_DO_AGRUPAMENTO:
			break
		partes.append(texto)
		juntadas.append(outra.name)
		tamanho += len(SEPARADOR_DO_AGRUPAMENTO) + len(texto)
	return SEPARADOR_DO_AGRUPAMENTO.join(partes), juntadas


def _marcar_agrupadas_como_enviadas(principal: str, agrupadas: list[str]) -> None:
	enviada = frappe.db.get_value(
		LOG_DOCTYPE, principal, ["enviada_em", "id_mensagem", "jid_destino", "entrega"], as_dict=True
	)
	for name in agrupadas:
		frappe.db.set_value(
			LOG_DOCTYPE,
			name,
			{
				"status": STATUS_ENVIADA,
				"enviada_em": enviada.enviada_em,
				"id_mensagem": enviada.id_mensagem,
				"jid_destino": enviada.jid_destino,
				"entrega": enviada.entrega,
				"tentativas": 1,
				"payload": None,
			},
			update_modified=False,
		)


def _enviar_texto(argumentos: dict, log_name: str) -> None:
	_enviar_texto_sync(argumentos["numero"], argumentos["mensagem"], log_name=log_name)


def _enviar_midia(argumentos: dict, log_name: str) -> None:
	_enviar_midia_sync(
		argumentos["numero"],
		argumentos["tipo"],
		argumentos["url_ou_base64"],
		argumentos.get("caption") or "",
		nome_arquivo=argumentos.get("nome_arquivo") or "",
		mimetype=argumentos.get("mimetype") or "",
		log_name=log_name,
	)


def _enviar_grupo(argumentos: dict, log_name: str) -> None:
	_enviar_para_grupo_sync(
		argumentos["grupo_jid"],
		argumentos["mensagem"],
		mencionar_todos=bool(argumentos.get("mencionar_todos")),
		mencionar=argumentos.get("mencionar") or None,
		log_name=log_name,
	)


def _enviar_botoes(argumentos: dict, log_name: str) -> None:
	_enviar_mensagem_formatada_sync(
		argumentos["numero"],
		argumentos["titulo"],
		argumentos["descricao"],
		argumentos.get("botoes"),
		log_name=log_name,
	)


def _enviar_modelo(argumentos: dict, log_name: str) -> None:
	from gris.utils.whatsapp_meta import _enviar_modelo_sync

	_enviar_modelo_sync(
		argumentos["numero"],
		argumentos["modelo"],
		argumentos.get("parametros") or {},
		documento_base64=argumentos.get("documento_base64") or "",
		nome_arquivo=argumentos.get("nome_arquivo") or "",
		mimetype=argumentos.get("mimetype") or "application/pdf",
		conteudo=_conteudo_da_linha(log_name),
		log_name=log_name,
	)


def _adicionar_participantes(argumentos: dict, log_name: str) -> None:
	_adicionar_participantes_no_grupo_sync(argumentos["grupo_jid"], argumentos["numeros"], log_name=log_name)


_ENVIOS = {
	ENVIO_TEXTO: _enviar_texto,
	ENVIO_MIDIA: _enviar_midia,
	ENVIO_GRUPO: _enviar_grupo,
	ENVIO_BOTOES: _enviar_botoes,
	ENVIO_PARTICIPANTES: _adicionar_participantes,
	ENVIO_MODELO: _enviar_modelo,
}


# ─── API oficial da Meta ──────────────────────────────────────────────────────


def drenar_fila_meta() -> None:
	"""Scheduler (a cada minuto): manda as mensagens da Meta, sem intervalo nem teto.

	A janela de horário (``hora_inicio_envio``/``hora_fim_envio``) vale aqui também: ninguém
	quer receber a cobrança de madrugada. O resto do ritmo existe para proteger o aparelho da
	Evolution e não se aplica à API oficial, que tem limites próprios (por número e por dia) e
	responde com erro de limite, que devolve a mensagem para a fila.
	"""
	if not cint(frappe.db.get_single_value(SETTINGS_DOCTYPE, "habilitar_meta")):
		definir_resumo("API oficial da Meta desligada: a fila dela não anda.")
		return

	obtido = frappe.db.sql("SELECT GET_LOCK(%s, 0)", (LOCK_ENVIO_META,))
	if not obtido or obtido[0][0] != 1:
		definir_resumo("Outra rodada da fila da Meta ainda está enviando.")
		return
	try:
		enviadas, motivo = _drenar_meta(time.monotonic() + DURACAO_DA_RODADA_META)
	finally:
		frappe.db.sql("SELECT RELEASE_LOCK(%s)", (LOCK_ENVIO_META,))
	definir_resumo(f"{enviadas} mensagem(ns) enviada(s) pela Meta. {motivo}")


def _drenar_meta(limite: float, agora: datetime | None = None) -> tuple[int, str]:
	from gris.utils.whatsapp_meta import _get_config_meta

	logger = obter_logger(NOME_LOGGER)
	agora = agora or now_datetime()
	cancelar_vencidas(agora)
	try:
		_get_config_meta()
	except WhatsAppConfigurationError as erro:
		return 0, str(erro)

	ritmo = ritmo_configurado(_configuracao(), agora.date())
	if not ritmo.hora_inicio <= agora.hour < ritmo.hora_fim:
		return 0, f"Fora da janela de envio ({ritmo.hora_inicio}h-{ritmo.hora_fim}h)."

	nomes = frappe.get_all(
		LOG_DOCTYPE,
		filters={"status": STATUS_NA_FILA, "provedor": PROVEDOR_META, "nao_antes_de": ["<=", agora]},
		pluck="name",
		order_by="prioridade desc, nao_antes_de asc, creation asc",
		limit=MAXIMO_POR_RODADA_META,
	)
	if not nomes:
		return 0, "Fila vazia."

	enviadas = 0
	for name in nomes:
		if time.monotonic() > limite:
			return enviadas, "Fim do tempo da rodada; a próxima continua."
		# Outra rotina (o cancelamento por prazo) pode ter mexido na linha desde a consulta.
		if frappe.db.get_value(LOG_DOCTYPE, name, "status") != STATUS_NA_FILA:
			continue
		try:
			if enviar_linha(_linha_completa(name), frio=False):
				enviadas += 1
		except _Parar as parada:
			_commit()
			return enviadas, str(parada)
		except Exception:
			logger.exception(f"Falha inesperada ao enviar {name} pela Meta.")
			frappe.log_error(frappe.get_traceback(), f"WhatsApp Meta: {name}")
		_commit()
	return enviadas, "Fila da Meta em dia."


# ─── Vencidas ─────────────────────────────────────────────────────────────────


def cancelar_vencidas(agora: datetime | None = None) -> int:
	"""Cancela o que passou do prazo sem sair e avisa quem pediu."""
	agora = agora or now_datetime()
	vencidas = frappe.get_all(
		LOG_DOCTYPE,
		filters={"status": STATUS_NA_FILA, "expira_em": ["<", agora]},
		fields=["name", "expira_em", "erro", "retorno", "referencia_name", "destinatario_numero"],
		limit=200,
	)
	for linha in vencidas:
		motivo = f"Não saiu até {get_datetime(linha.expira_em):%d/%m/%Y %H:%M}, o prazo da mensagem."
		if linha.erro:
			motivo += f" Última falha: {linha.erro}"
		frappe.db.set_value(
			LOG_DOCTYPE,
			linha.name,
			{"status": STATUS_CANCELADA, "erro": motivo[:2000], "payload": None},
			update_modified=False,
		)
		_concluir(linha, {"enviado": False, "erro": motivo})
	if vencidas:
		_commit()
	return len(vencidas)


def resumo_da_fila() -> dict:
	"""Quantas mensagens esperam e desde quando (para o e-mail do monitor)."""
	linha = frappe.db.sql(
		"SELECT COUNT(*), MIN(`creation`) FROM `tabLog de Mensagem` WHERE `status` = %s",
		(STATUS_NA_FILA,),
	)
	total, desde = linha[0] if linha else (0, None)
	return {"na_fila": cint(total), "desde": desde}
