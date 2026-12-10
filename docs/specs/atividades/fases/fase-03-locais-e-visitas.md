# Fase 3 — Locais de atividade e visitas técnicas

> RFs: 07, 43–47 · Plano §3.5 · Checklist: [../riscos-padrao.md](../riscos-padrao.md) (Visita técnica)

## Objetivo

Curadoria de locais já usados e registro de visitas técnicas pelo celular, com fotos e histórico.

## Entregas

1. **DocTypes**: `Local de Atividade` + `Contato do Local`, `Visita Tecnica` + `Foto da Visita`. Validações: contato
   com telefone ou e-mail; visita concluída atualiza `ultima_visita`; visita concluída não é editável.
2. **Páginas**:
   - `/calendario/locais` (lista, busca, filtro e "Novo local");
   - `/calendario/locais/<nome>`, com as abas Dados, Visita técnica e Atividades;
   - cadastro e edição em diálogo (folha no celular), com o autocomplete da fase 1 e a lista de contatos editável;
   - `/calendario/locais/<nome>/visita?v=<visita>`: checklist em etapas, autosave (`salvar_visita`), fotos com
     `file-upload` (privadas), revisão e "Concluir visita";
   - "Atualizar visita técnica" cria uma visita nova copiando as respostas da última (sem as fotos).
3. **Vínculo com a atividade**:
   - cria o campo `Calendario.local_atividade` (Link `Local de Atividade`, §3.1 do plano). Ficou fora da fase 1 porque o
     Frappe recusa Link para um DocType que ainda não existe;
   - o combobox de endereço ganha a seção "Locais salvos";
   - o local escolhido preenche o endereço e grava `local_atividade`;
   - "Salvar como local" na página da atividade;
   - a aba Atividades do local lista os `Calendario` com aquele `local_atividade`.
4. **Permissões**: ver = papéis do calendário; criar e editar locais e visitas = quem edita o calendário ou é
   coordenador de alguma atividade futura.

## Testes

Validação de contato; cópia ao atualizar; autosave com conflito de `modified`; `ultima_visita`; permissão das fotos
privadas.

## Critérios de aceite

- [ ] Uma visita feita inteira no celular (390 px), com 2 fotos, sobrevive a recarregar a página no meio.
- [ ] O histórico mostra as duas visitas, e a anterior fica intacta.
- [ ] O local escolhido na atividade aparece na página da atividade.

## Prompt de abertura

```text
Vamos executar a Fase 3 da spec docs/specs/atividades (Locais e visitas). Confira que a fase 1 está em origin/main.
Leia fases/README.md, spec.md, plano.md, riscos-padrao.md, design.md (canvas: página Locais e visitas) e
fases/fase-03-locais-e-visitas.md. Crie feat/atividades-f03-locais e implemente. Termine com testes, lint, prints
mobile da visita e PR.
```
