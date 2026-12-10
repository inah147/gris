# Fase 5 — Ofícios

> RFs: 24–26 · Plano §3.6 · Modelos: [../oficios.md](../oficios.md)

## Entregas

1. **DocTypes** `Modelo de Oficio` e `Oficio`; patch com os 4 modelos.
2. **`oficios.py`**:
   - `VARIAVEIS` (dicionário fechado);
   - `valores_automaticos(atividade)`: contagem por consulta agregada e idade na data de início;
   - `renderizar(modelo, valores)` → markdown → HTML;
   - `exportar_pdf(oficio)` e `exportar_google_docs(oficio)`, este em `api/google_workspace/oficio_drive.py` seguindo
     `assembleia_drive.py`.
3. **`/calendario/oficios`**:
   - lista de modelos e de ofícios gerados;
   - fluxo "Novo ofício" (modelo → atividade → formulário com prévia ao lado);
   - marca "alterado" e "voltar ao automático";
   - número atribuído no primeiro export.
4. **Na página da atividade**: ação "Gerar ofício", que já entra com a atividade escolhida.

## Testes

Contagem de crianças e adultos; variável desconhecida no modelo (validação ao salvar o modelo); número sequencial sem
corrida (duas exportações simultâneas); valores alterados não mudam os participantes; Google Docs com o cliente
mockado.

## Critérios de aceite

- [ ] PDF fiel à prévia, com cabeçalho da UEL.
- [ ] O Google Docs abre editável na pasta configurada.
- [ ] Um ofício gerado de novo mantém o número.

## Prompt de abertura

```text
Vamos executar a Fase 5 da spec docs/specs/atividades (Ofícios). Confira que a fase 2 está em origin/main. Leia
fases/README.md, spec.md, plano.md, oficios.md, design.md (canvas: página Ofícios) e fases/fase-05-oficios.md. Crie
feat/atividades-f05-oficios e implemente. Termine com testes, lint, PDF de exemplo fictício e PR.
```
