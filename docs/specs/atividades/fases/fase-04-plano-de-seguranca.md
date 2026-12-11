# Fase 4 — Plano de segurança

> RFs: 16–23, 47 (resumo da visita), 50 · Plano §3.4 · Conteúdo: [../riscos-padrao.md](../riscos-padrao.md)

## Objetivo

Aba Segurança completa e PDF do plano, com os anexos do manual e os serviços de emergência buscados no Google.

## Entregas

1. **DocType** `Plano de Seguranca` e filhas. O plano é criado na primeira abertura da aba, com os riscos e o checklist
   semeados de `riscos-padrao.md` (as constantes ficam em `gris/api/atividades/seguranca_padrao.py`).
2. **Serviços próximos**: `buscar_servicos(atividade)`. Para cada tipo, `google_maps.proximos` (com o raio de
   `configuracoes_de_atividades.raio_de_busca_km()`) mais
   `rotas_para_varios` a partir da atividade, até 3 por tipo, ordenados por tempo. Substitui só as linhas não
   conferidas e não manuais. Grava `buscado_em`.
3. **Aba Segurança**, em blocos que podem ser recolhidos:
   - serviços (com "Ligar" `tel:` no celular e "conferido");
   - transporte até o hospital;
   - riscos (tabela editável; os que não se aplicam ficam recolhidos);
   - checklist;
   - escotistas (derivados de `Participante` adulto com `acompanha = 1`, com telefone);
   - apoio;
   - transporte (switch + campos, CNPJ validado com dígito);
   - resumo da última visita técnica do local (se houver).

   Autosave por bloco.
4. **PDF** `exportar_plano(atividade)`: WeasyPrint, A4, telefones em destaque, "conferido em", QR do link do Maps
   (`segno` ou `qrcode`, se já for dependência; senão, só o link) e a lista "documentos a anexar".
5. **Visualização**: Visualizador vê o plano sem os telefones pessoais dos participantes (os dos serviços públicos
   ficam visíveis).

## Testes

Seed idempotente; busca com Maps mockado e preservação dos conferidos; validação do CNPJ; o PDF gera sem erro e com os
campos vazios; telefones ocultos para o Visualizador.

## Critérios de aceite

- [ ] Com uma atividade de endereço real (chave configurada), a busca traz os 5 tipos com telefone.
- [x] O PDF abre no celular e cabe em até 3 páginas numa atividade típica.

## Decisões na implementação

- **Atividade para adultos** (`Calendario.publico = "Adultos"`): o plano nasce com os 4 riscos próprios de jovens
  (perda de jovens, conflitos ou choro, contato com desconhecidos, violência entre pares) marcados como "não se
  aplica", sem o item "Pais informados" no checklist, e o bloco de pessoas se chama "Adultos na atividade". Vale só na
  criação: trocar o público depois não mexe no plano (os riscos recolhidos podem ser reativados).
- **Quem acompanha** é a "Equipe responsável" da aba Participantes. Atividade sem lista (abertura geral, reunião) tem
  os escotistas informados à mão no próprio plano.
- **Gravação**: cada campo grava ao sair dele; o servidor trava a linha do plano (`for_update`) e o cliente manda uma
  gravação por vez, para uma resposta antiga não devolver o valor velho de outro campo.
- **PDF**: QR com `qrcode` (já dependência); o PDF só carrega data-URIs e arquivos de `gris/public/` (o plano tem texto
  digitado por gente).

## Prompt de abertura

```text
Vamos executar a Fase 4 da spec docs/specs/atividades (Plano de segurança). Confira que as fases 1 e 2 estão em
origin/main. Leia fases/README.md, spec.md, plano.md, riscos-padrao.md, design.md (canvas: página Segurança) e
fases/fase-04-plano-de-seguranca.md. Crie feat/atividades-f04-seguranca e implemente. Termine com testes, lint, PDF de
exemplo com dados fictícios nas evidências e PR.
```
