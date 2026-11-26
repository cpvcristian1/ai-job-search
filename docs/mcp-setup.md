# AutoJob Local MCP Server Setup

AutoJob incluye un **servidor Model Context Protocol (MCP) 100 % local** (`tools/mcp_server.py`) basado únicamente en la librería estándar de Python (`stdio` + JSON-RPC 2.0, sin dependencias externas ni llamadas LLM en la nube).

Permite usar el motor determinista de CV, escaneo de keywords, adaptación anti-alucinación, búsqueda de ofertas en España/Remoto, salarios `Levels.fyi` y entrenador de entrevistas STAR directamente desde **Antigravity**, **Claude Desktop** o **Cursor**.

---

## 1. Herramientas expuestas (8)

| Herramienta MCP | Propósito | IA requerida |
|---|---|---|
| `autojob_score_cv` | Auditoría determinista de **27 checks ATS** + inspección opcional de riesgos PDF (`verify_pdf`). | 0 tokens |
| `autojob_keyword_gap` | Escáner de keywords en 2 niveles (`En tu CV` vs `A reforzar`) frente a una descripción de puesto. | 0 tokens |
| `autojob_refine_bullet` | Diagnóstico de un bullet y generación de 3 variantes (`impact`, `concise`, `keywords`) sin inventar cifras. | Ollama/llama.cpp local (con fallback determinista) |
| `autojob_tailor_cv` | Adaptación de CV con lista blanca/negra de skills y compilación Typst PDF. | Ollama/llama.cpp local |
| `autojob_search_offers` | Consulta y filtrado geográfico sobre `seen_jobs.json` con `hiring_jurisdiction`, `ats_provider` y `% match`. | 0 tokens |
| `autojob_company_intel` | Benchmarks salariales en España (EUR) + última noticia empresarial verificada. | Opcional local |
| `autojob_interview_prep` | Generación de 6 preguntas STAR ancladas al CV real, evaluación STAR + `redo_gain` + veredicto `recap`. | 0 tokens (coach Ollama opcional) |
| `autojob_spontaneous_campaign` | Segmentación del mercado oculto (747 empresas tech ES por radio km), 4 capas de exclusión y borradores de outreach (sin envío automático). | 0 tokens (gancho Ollama opcional) |

---

## 2. Configuración rápida por cliente

Sustituye `C:/Users/cash/Desktop/Repos/ai-job-search` por la ruta absoluta de tu repositorio si usas otro directorio.

### Antigravity / Cursor (`~/.cursor/mcp.json` o `mcp_config.json`)

```json
{
  "mcpServers": {
    "autojob-local": {
      "command": "python",
      "args": [
        "C:/Users/cash/Desktop/Repos/ai-job-search/tools/mcp_server.py"
      ]
    }
  }
}
```

### Claude Desktop (`claude_desktop_config.json`)

- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "autojob-local": {
      "command": "python",
      "args": [
        "C:/Users/cash/Desktop/Repos/ai-job-search/tools/mcp_server.py"
      ]
    }
  }
}
```

---

## 3. Verificación rápida en terminal

Comprueba que el servidor carga sin dependencias rotas:

```bash
python tools/mcp_server.py --self-check
```

O prueba una llamada JSON-RPC completa por `stdin`:

```bash
printf '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05"}}\n{"jsonrpc":"2.0","id":2,"method":"tools/list"}\n' | python tools/mcp_server.py
```
