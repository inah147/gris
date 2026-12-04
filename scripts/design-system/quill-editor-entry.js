// Pacote do editor de texto rico do portal: Quill 2 + conversão Markdown.
//
// Quill trabalha em HTML (Delta). Os campos que gravam Markdown (observações de tarefa,
// texto da ata da assembleia) passam por `marked` (Markdown → HTML) e `turndown`
// (HTML → Markdown); o HTML que vem do `marked` é limpo pelo DOMPurify antes de chegar
// ao Quill. O wrapper em design_system/js/components/editor.js usa o que fica em
// `window.grisEditorLibs`.
import Quill from "quill";
import { marked } from "marked";
import TurndownService from "turndown";
import DOMPurify from "dompurify";

const ns = typeof window !== "undefined" ? window : globalThis;
ns.Quill = Quill;
ns.grisEditorLibs = { Quill, marked, TurndownService, DOMPurify };
