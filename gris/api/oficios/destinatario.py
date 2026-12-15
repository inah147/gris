"""Destinatário: tipo, endereçamento e saudação a partir do que foi preenchido.

O tipo sai do preenchimento: só pessoa, só entidade, pessoa e entidade, pessoa com cargo e
entidade. O gênero da pessoa **nunca** sai do nome: só do pronome de tratamento escolhido.
Sem pronome, as formas ficam neutras ("Prezado(a) Roberto Almeida,"). Para a entidade, a
saudação é coletiva ("Prezados,").
"""

from __future__ import annotations

from dataclasses import dataclass

from frappe.utils import cstr

from gris.api.oficios.redacao import com_artigo, com_preposicao, linha

# Pronome escolhido → (linha de endereçamento, gênero, forma da saudação).
TRATAMENTOS = {
	"Senhor": ("Ao Senhor", "m", "Senhor"),
	"Senhora": ("À Senhora", "f", "Senhora"),
	"Doutor": ("Ao Doutor", "m", "Doutor"),
	"Doutora": ("À Doutora", "f", "Doutora"),
	"Excelentíssimo Senhor": ("A Sua Excelência o Senhor", "m", "Excelentíssimo Senhor"),
	"Excelentíssima Senhora": ("A Sua Excelência a Senhora", "f", "Excelentíssima Senhora"),
}
OPCOES_DE_TRATAMENTO = ("", *TRATAMENTOS)

PESSOA = "pessoa"
ENTIDADE = "entidade"
PESSOA_ENTIDADE = "pessoa_entidade"
PESSOA_CARGO_ENTIDADE = "pessoa_cargo_entidade"

DESCRICOES = {
	PESSOA: "Ofício para a pessoa.",
	ENTIDADE: "Ofício para a entidade, de forma genérica.",
	PESSOA_ENTIDADE: "Ofício para a pessoa, no contexto da entidade.",
	PESSOA_CARGO_ENTIDADE: "Ofício para a pessoa, com o cargo e a entidade no endereçamento.",
}


def _cargo_na_saudacao(cargo: str) -> str:
	"""'Secretário Municipal de Esportes e Lazer' → 'Secretário'; cargos curtos ficam inteiros."""
	palavras = cargo.split()
	if len(palavras) <= 3:
		return cargo
	return palavras[0]


@dataclass
class Destinatario:
	nome: str = ""
	entidade: str = ""
	cargo: str = ""
	setor: str = ""
	tratamento: str = ""
	email: str = ""
	endereco: str = ""

	@classmethod
	def de(cls, dados: dict | None) -> Destinatario:
		dados = dados or {}
		tratamento = linha(dados.get("tratamento"))
		return cls(
			nome=linha(dados.get("nome")),
			entidade=linha(dados.get("entidade")),
			cargo=linha(dados.get("cargo")),
			setor=linha(dados.get("setor")),
			tratamento=tratamento if tratamento in TRATAMENTOS else "",
			email=linha(dados.get("email")),
			endereco=cstr(dados.get("endereco")).strip(),
		)

	# ------------------------------------------------------------ tipo

	@property
	def preenchido(self) -> bool:
		return bool(self.nome or self.entidade)

	@property
	def tipo(self) -> str:
		if not self.nome:
			return ENTIDADE
		if not self.entidade:
			return PESSOA
		return PESSOA_CARGO_ENTIDADE if self.cargo else PESSOA_ENTIDADE

	@property
	def descricao(self) -> str:
		if not self.preenchido:
			return "Preencha o nome da pessoa ou a entidade."
		return DESCRICOES[self.tipo]

	@property
	def genero(self) -> str | None:
		return TRATAMENTOS[self.tratamento][1] if self.tratamento else None

	# ------------------------------------------------------------ endereçamento

	def _linha_da_entidade(self) -> str:
		if self.setor and self.entidade:
			return f"{self.setor} \u2013 {self.entidade}"
		return self.setor or self.entidade

	def enderecamento(self) -> str:
		"""Bloco de endereçamento, uma informação por linha."""
		if not self.preenchido:
			return ""
		linhas: list[str] = []
		if self.nome:
			if self.tratamento:
				linhas.append(TRATAMENTOS[self.tratamento][0])
			linhas.append(self.nome)
			if self.cargo:
				linhas.append(self.cargo)
			if self.setor or self.entidade:
				linhas.append(self._linha_da_entidade())
		else:
			if self.setor:
				linhas.append(_ao(self.setor))
				linhas.append(self.entidade)
			else:
				linhas.append(_ao(self.entidade))
		if self.endereco:
			linhas.extend(p.strip() for p in self.endereco.splitlines() if p.strip())
		return "\n".join(linhas)

	def saudacao(self) -> str:
		if not self.preenchido:
			return ""
		if not self.nome:
			return "Prezados,"
		if not self.tratamento:
			return f"Prezado(a) {self.nome},"
		forma = TRATAMENTOS[self.tratamento][2]
		if self.tratamento in ("Doutor", "Doutora"):
			return f"{'Prezado' if self.genero == 'm' else 'Prezada'} {forma},"
		if self.cargo:
			return f"{forma} {_cargo_na_saudacao(self.cargo)},"
		if self.tratamento.startswith("Excelentíssim"):
			return f"{forma},"
		return f"{'Prezado' if self.genero == 'm' else 'Prezada'} {forma},"

	# ------------------------------------------------------------ no meio do texto

	@property
	def _excelencia(self) -> bool:
		return self.tratamento.startswith("Excelentíssim")

	def tratamento_direto(self) -> str:
		"""Quem lê, como objeto: 'Vossa Senhoria', 'Vossa Excelência' ou 'esta instituição'."""
		if self.nome:
			return "Vossa Excelência" if self._excelencia else "Vossa Senhoria"
		return "esta instituição"

	def de_quem(self) -> str:
		"""'desta instituição', 'de Vossa Senhoria'."""
		if self.entidade:
			return "desta instituição"
		alvo = self.tratamento_direto()
		return "desta instituição" if alvo == "esta instituição" else f"de {alvo}"

	def por_quem(self) -> str:
		"""Agente: 'pela Prefeitura de X', 'por Vossa Senhoria', 'por esta instituição'."""
		if self.nome:
			return f"por {self.tratamento_direto()}"
		if com_artigo(self.entidade) != self.entidade:
			return com_preposicao("por", self.entidade)
		return "por esta instituição"

	def para_dados(self) -> dict:
		return {
			"nome": self.nome,
			"entidade": self.entidade,
			"cargo": self.cargo,
			"setor": self.setor,
			"tratamento": self.tratamento,
			"email": self.email,
			"endereco": self.endereco,
		}


def _ao(nome: str) -> str:
	"""'Ao Gabinete', 'À Prefeitura de X'; sem gênero claro, o nome puro."""
	contraido = com_preposicao("a", nome)
	if contraido.startswith("a "):  # gênero desconhecido: sem preposição
		return nome
	return contraido[0].upper() + contraido[1:]
