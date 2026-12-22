"""Dublê de ``notificar`` para os testes que já dublavam o ``enviar_texto`` de um módulo.

Desde a central de notificações, os envios pessoais passam por
``gris.utils.notificacoes.notificar``. Os testes antigos conferem número, texto, contexto e
``enqueue`` do WhatsApp: com este adaptador eles continuam conferindo o mesmo, e ainda podem
olhar o que foi para a central (``avisos``).
"""

from __future__ import annotations

from collections.abc import Callable


def notificar_como_enviar_texto(enviar_texto: Callable, avisos: list | None = None) -> Callable:
	"""Um ``notificar`` falso que repassa o WhatsApp para ``enviar_texto(numero, mensagem, ...)``.

	``enqueue`` e as opções da fila só são repassados quando o chamador os mandou, como na
	chamada direta de antes.
	"""

	def _notificar(usuario, tipo, *, whatsapp=None, **campos):
		if avisos is not None:
			avisos.append({"usuario": usuario, "tipo": tipo, **campos})
		if not whatsapp:
			return None
		extra = dict(whatsapp.get("fila") or {})
		if "enqueue" in whatsapp:
			extra["enqueue"] = whatsapp["enqueue"]
		if "contexto" in whatsapp:
			extra["contexto"] = whatsapp["contexto"]
		if whatsapp.get("midia"):
			return enviar_texto(whatsapp["numero"], whatsapp["midia"], **extra)
		return enviar_texto(whatsapp["numero"], whatsapp["mensagem"], **extra)

	return _notificar
