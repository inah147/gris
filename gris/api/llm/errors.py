class LLMConfigurationError(Exception):
	"""Configuração ausente ou inválida (chave, URL, assistant)."""


class LLMRequestError(Exception):
	"""Falha ao consultar o provedor. A mensagem traz "HTTP <status>" quando houve resposta."""

	def __init__(self, message: str = "", *, status: int | None = None, code: str | None = None):
		super().__init__(message)
		self.status = status
		self.code = code


class LLMBudgetError(LLMRequestError):
	"""O orçamento de IA do mês acabou e o bloqueio está ligado."""
