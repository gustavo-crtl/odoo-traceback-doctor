# Odoo Traceback Doctor

**Paste an Odoo traceback, get the culprit module, model and method, the probable cause and a fix by inheritance, without touching the original code.**

[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Odoo](https://img.shields.io/badge/Odoo-17%20%7C%2018-714B67?logo=odoo&logoColor=white)](https://www.odoo.com/)
[![MCP](https://img.shields.io/badge/MCP-SDK%202.x-000000)](https://modelcontextprotocol.io)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

> 🇧🇷 [Versão em português abaixo](#-português)

![Claude Code diagnosing an Odoo "Expected singleton" error with odoo-traceback-doctor](docs/demo.gif)

## Why

An Odoo traceback is 40 lines of framework frames with one useful line hidden in the middle. Finding it, opening the right addon, checking field names and writing a clean override takes time, and when the module comes from a vendor or the OCA you **must not edit it**: the fix has to go into a new module that inherits from it.

`odoo-traceback-doctor` does the deterministic part of that work and leaves the reasoning to an AI assistant:

1. **Locates** the module, file, line, model, class and method, even when no frame points to custom code.
2. **Classifies** the error with rules for common Odoo failures and lists checkable facts (for example *"`isbn13` does not exist, did you mean `isbn`?"*).
3. **Drafts a fix module** that changes the code by inheritance (`_inherit`), ready to be completed and installed.

It works as a **CLI** and as an **MCP server**, so Claude Code (or any MCP client) can call it and write the final explanation and fix. No API key, no extra cost: the AI is the assistant you already use.

## How it works

```mermaid
flowchart LR
    T["Traceback or<br/>server log"] --> P["Parser"]
    P --> L["Locator"]
    I[("Addons index<br/>AST only, read-only")] --> L
    L --> C["Classifier<br/>rules + facts"]
    C --> F["Fix draft<br/>_inherit module"]
    F --> O["JSON / Markdown"]
    O -->|MCP tools| A["Claude Code<br/>explains and completes the fix"]
```

1. **Parser** reads plain tracebacks, server logs (with timestamps), `docker compose logs` output and XML-RPC faults, including chained exceptions and multi-line messages.
2. **Addons index** reads your addons paths with Python's `ast` module: models, fields, methods, `_inherit` chains and `ir.model.access.csv` rules. Addon code is **never imported or executed**.
3. **Locator** picks the innermost frame in custom or third-party code. When there is none (for example *"Compute method failed to assign"*), it finds the method from the error message.
4. **Classifier** matches the error against built-in rules, extracts facts and gives a confidence level.
5. **Fix draft** copies the located method into a new `<module>_fix` module with `_inherit`, keeps decorators and imports, and marks the line to change with `# FIX`. For access errors it drafts the `ir.model.access.csv` row instead.

## What it recognizes

| Category | Example message | Draft |
|---|---|---|
| `missing_field` | `'library.book' object has no attribute 'isbn13'` | method override, similar field names |
| `expected_singleton` | `Expected singleton: library.loan(1, 3)` | method override |
| `invalid_domain_field` | `Invalid field library.loan.book in leaf ...` | method override, similar field names |
| `compute_not_assigned` | `Compute method failed to assign library.book(3,).is_available` | compute override (found from the message) |
| `zero_division` | `ZeroDivisionError: division by zero` | method override |
| `access_error` | `You are not allowed to create 'Late Fee' (library.fine) records` | access rule for the group that lacks the right |
| `record_rule` | `... stumbled upon some top-secret records` | hints (data/configuration) |
| `missing_record` | `Record does not exist or has been deleted` | method override |
| `model_not_found` | `KeyError: 'sale.order'` | hints (`depends`) |
| `signature_mismatch` | `takes 1 positional argument but 2 were given` | method override |
| `database_constraint` | `NotNullViolation`, `UniqueViolation` | hints (data) |
| `business_rule` | `UserError`, `ValidationError` | hints (usually no code change) |

Anything else is still located and drafted, with `unknown` category and lower confidence.

## Security

The tool reads code. It never changes it and never runs it.

| Rule | How |
|---|---|
| **Read-only** | No tool writes files. Fixes are returned as text; you (or the assistant, when you ask) create the module. |
| **No code execution** | Addons are parsed with `ast`; nothing is imported. |
| **Restricted paths** | Only files inside the configured addons paths can be read. `..` and symlinks that escape a module are rejected. |
| **Never edits the original** | Fixes are always a separate module using `_inherit`, which keeps third-party and core code untouched and upgradable. |
| **No network** | Everything runs locally. Tracebacks are not sent anywhere by this tool (your MCP client's model still sees what you share with it). |
| **Bounded input and output** | Large logs keep only their last 200 KB; `read_source` returns at most 200 lines per call. |

> ⚠️ Tracebacks and logs may contain customer data. Share them with an AI assistant only if your company's policy allows it. Review every generated fix before installing it, especially access rights.

## Quick start

You need **Python 3.10+**. Docker is only needed for the demo Odoo.

### 1. Install

```bash
git clone https://github.com/gustavo-crtl/odoo-traceback-doctor.git
cd odoo-traceback-doctor
python -m venv .venv
.venv/bin/pip install -e .          # Windows: .venv\Scripts\pip install -e .
```

### 2. Point it at your addons

Set `ODOO_ADDONS_PATH` to the same folders as Odoo's `addons_path`, comma separated. Include the Odoo core addons if you want core frames to be recognized:

```bash
# macOS / Linux
export ODOO_ADDONS_PATH="/opt/odoo/odoo/addons,/opt/odoo/custom-addons"
# Windows PowerShell
$env:ODOO_ADDONS_PATH = "C:\odoo\odoo\addons,C:\odoo\custom-addons"
```

Odoo running in Docker? `python scripts/fetch_odoo_source.py` copies the core Python sources out of the container into `.odoo-src/<version>/odoo/addons`.

### 3. Use it

**From the terminal:**

```bash
odoo-doctor diagnose error.txt              # Markdown report
odoo-doctor diagnose error.txt --format json
cat odoo.log | odoo-doctor diagnose         # reads stdin
```

**From Claude Code (MCP):**

```bash
claude mcp add odoo-doctor --scope user \
  -e ODOO_ADDONS_PATH="/opt/odoo/odoo/addons,/opt/odoo/custom-addons" \
  -- /full/path/to/.venv/bin/odoo-doctor-mcp
```

On Windows the command is `C:\full\path\to\.venv\Scripts\odoo-doctor-mcp.exe`. Start a new conversation and ask: *"Using the odoo-doctor tools, diagnose the Odoo error in error.txt"*, or use the `diagnose_odoo_error` prompt.

Any MCP client that supports local (stdio) servers works the same way: Claude Desktop, Cursor, VS Code (Copilot agent mode), Gemini CLI and others. Development and testing were done with Claude Code.

## Example

Input: a real traceback from the demo addon (`tests/fixtures/bugs/03-invalid-domain-field/traceback.txt`).

```text
ValueError: Invalid field library.loan.book in leaf ('book', '=', 1)
```

Output of `odoo-doctor diagnose` (abridged):

````markdown
- Category: `invalid_domain_field`: Invalid field 'book' in a domain on library.loan
- Confidence: **HIGH**: Located from a traceback frame and matched the 'invalid_domain_field' rule.

## Where
- Module: `library_loans` (custom)
- File: `library_loans/models/library_book.py:23`
- model `library.book` · class `LibraryBook` · method `action_view_overdue_loans`

## Probable cause (hints)
- The domain uses 'book', which is not a field of library.loan.
- Similar names on library.loan: book_id.

## Fix by inheritance: module `library_loans_fix`
```python
class LibraryBook(models.Model):
    _inherit = "library.book"

    def action_view_overdue_loans(self):
        self.ensure_one()
        overdue = self.env["library.loan"].search([
            # FIX (invalid_domain_field): Invalid field 'book' in a domain on library.loan
            ("book", "=", self.id),
            ...
```
````

The assistant then replaces the `# FIX` line (`"book"` → `"book_id"`), explains the cause and tells you how to validate it.

## Demo environment

The repository ships a fictitious addon, `library_loans`, with six realistic bugs, and a Docker Compose file for **Odoo 18 on port 8070**. Each bug comes with its real traceback and the expected diagnosis in [`tests/fixtures/bugs/`](tests/fixtures/bugs/).

| # | Bug | Category |
|---|---|---|
| 01 | Field `isbn13` does not exist | `missing_field` |
| 02 | Button method called on several records | `expected_singleton` |
| 03 | Wrong field name in a search domain | `invalid_domain_field` |
| 04 | Compute method without an `else` branch | `compute_not_assigned` |
| 05 | Report divides by zero | `zero_division` |
| 06 | Librarian cannot create a fine | `access_error` |

End-to-end check: the drafts produced by the tool, with only the `# FIX` lines completed, were installed in a fresh database and all six actions succeeded. See [`demo/README.md`](demo/README.md) and [`demo/doctor_fixes/`](demo/doctor_fixes/) (two commits: raw drafts, then completed).

## MCP tools

| Tool | What it does |
|---|---|
| `analyze_traceback` | Full diagnosis: error, location with source, facts, hints, confidence and fix draft. Optional `fix_module` name. |
| `find_model` | Every class that defines or extends a model: module, file, fields, methods with line numbers, access rules. |
| `read_source` | Lines of an addon file (max 200 per call), only inside the configured paths. |
| `diagnose_odoo_error` (prompt) | Asks the assistant for a report with fixed sections: Error, Where, Probable cause, Fix by inheritance, Confidence, How to validate. |

All tools are annotated as read-only.

## Configuration

| Variable / flag | Default | Description |
|---|---|---|
| `ODOO_ADDONS_PATH` / `--addons-path` | required | Addons folders, comma separated, in Odoo's order (first wins on duplicates) |
| `ODOO_THIRD_PARTY_PATHS` / `--third-party` | none | Folders to label as third-party (OCA, vendors) |
| `--fix-module` | `<module>_fix` | Name of the drafted fix module |

Module origin is detected automatically: folders inside an Odoo source tree are `core`, folders listed as third-party are `third_party`, the rest are `custom`.

## Output (JSON)

| Key | Content |
|---|---|
| `error` | type, message, category, title, chained causes, server log record |
| `location` | module, module kind, file, line, model, class, method, how it was located, Odoo version, numbered source |
| `frames` | innermost frames with their origin (`custom`, `third_party`, `core`, `framework`, `library`) |
| `facts` / `hints` | what the rule extracted, and what to check |
| `confidence` | `high` / `medium` / `low` with the reason |
| `fix` | module name, files (path → content), notes |

## Project structure

```
src/odoo_traceback_doctor/
├── traceback_parser.py  # text -> frames, exception, log record
├── addons_index.py      # AST-only, read-only index of addons
├── locator.py           # culprit frame or message -> module/file/line/model/method
├── classifier.py        # rules, facts, hints, confidence
├── fix_skeleton.py      # fix module by inheritance (text only)
├── diagnosis.py         # one call, JSON-ready result
├── service.py           # logic shared by CLI and MCP (testable without MCP)
├── cli.py               # odoo-doctor
├── server.py            # odoo-doctor-mcp: tools + prompt
└── report.py            # Markdown rendering
demo/                    # fictitious buggy addon, reference fixes, drafted fixes
scripts/
├── trigger_bugs.py      # reproduce the demo bugs / verify fixes
├── fetch_odoo_source.py # copy core sources from the Odoo container
└── smoke_test.py        # MCP over stdio, like a real client
tests/                   # 94 tests, no Odoo needed
```

## Development

```bash
pip install -e ".[dev]"
pytest                                  # unit tests on real captured tracebacks
python scripts/smoke_test.py            # MCP end to end (ODOO_ADDONS_PATH set)
python scripts/trigger_bugs.py capture  # with the demo Odoo running
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `ODOO_ADDONS_PATH=... odoo-doctor` fails in PowerShell | That syntax is for bash. In PowerShell: `$env:ODOO_ADDONS_PATH = "..."` on one line, then the command. |
| *"Could not map any frame to the configured addons paths"* | The addons path is missing the module. Paths in the traceback can be from another machine or container: matching is by module folder name, not absolute path. |
| Core frames show as `framework`/`core` without a module | Add the Odoo core addons to `ODOO_ADDONS_PATH` (see `scripts/fetch_odoo_source.py`). |
| Requests to the demo Odoo hang on Windows | Use `http://127.0.0.1:8070`, not `localhost` (IPv6 issue with Docker port mapping). |
| `docker compose run` fails with odd paths in Git Bash | Prefix the command with `MSYS_NO_PATHCONV=1`. |
| `odoo-doctor` missing in `/mcp` | Start a new conversation; register with `--scope user` so it works in every folder. |

## Limitations

- Classification is rule-based: unknown errors are still located, but the hints are generic.
- Drafts are a starting point. Lines marked `# FIX` must be completed, by you or the assistant.
- XML views, QWeb templates and record rules are not indexed yet.
- Tested end to end on Odoo 18; Odoo 17 is covered by unit tests only.

## Roadmap

- [ ] Index XML views and `ir.rule` records
- [ ] Odoo 19 support
- [ ] More rules (QWeb rendering errors, `CacheMiss`, recursion in computes)
- [ ] Publish to PyPI

## Disclaimer

Independent project, not affiliated with or endorsed by Odoo S.A. or Anthropic. Odoo is a trademark of Odoo S.A.; Claude is a trademark of Anthropic. The demo addon, its data and its bugs are fictitious.

## License

[MIT](LICENSE)

---

## 🇧🇷 Português

**Cole um traceback do Odoo e receba o módulo, o modelo e o método com problema, a causa provável e uma correção por herança, sem mexer no código original.**

### Por quê

Um traceback do Odoo tem dezenas de linhas do framework e uma linha útil escondida no meio. Achar essa linha, abrir o addon certo, conferir nomes de campos e escrever uma sobrescrita limpa leva tempo. Quando o módulo é de terceiros ou da OCA, ele **não pode ser editado**: a correção precisa ir para um módulo novo que herda dele.

O `odoo-traceback-doctor` faz a parte determinística desse trabalho e deixa o raciocínio para um assistente de IA:

1. **Localiza** módulo, arquivo, linha, modelo, classe e método, mesmo quando nenhum frame aponta para código próprio.
2. **Classifica** o erro com regras para falhas comuns do Odoo e lista fatos verificáveis (por exemplo, *"`isbn13` não existe; você quis dizer `isbn`?"*).
3. **Gera o rascunho de um módulo de correção** por herança (`_inherit`), pronto para ser completado e instalado.

Funciona como **CLI** (linha de comando) e como **servidor MCP** (Model Context Protocol, o padrão que conecta assistentes de IA a ferramentas). Assim, o Claude Code ou outro cliente MCP chama a ferramenta e escreve a explicação e a correção final. Não precisa de chave de API nem tem custo extra.

### Segurança

- **Somente leitura:** nenhuma ferramenta grava arquivos. A correção volta como texto.
- **Não executa código:** os addons são lidos com `ast`, sem importar nada.
- **Caminhos restritos:** só lê arquivos dentro dos addons configurados.
- **Nunca altera o original:** a correção é sempre um módulo separado com `_inherit`.
- **Sem rede:** tudo roda localmente.

> ⚠️ Tracebacks e logs podem conter dados de clientes. Compartilhe com um assistente de IA só se a política da sua empresa permitir. Revise toda correção antes de instalar, principalmente regras de acesso.

### Como usar

1. **Instale:** crie um ambiente virtual e rode `pip install -e .`.
2. **Aponte para os addons:** defina `ODOO_ADDONS_PATH` com as mesmas pastas do `addons_path` do Odoo, separadas por vírgula. No PowerShell: `$env:ODOO_ADDONS_PATH = "C:\odoo\odoo\addons,C:\odoo\custom-addons"`.
3. **Use:** rode `odoo-doctor diagnose erro.txt` no terminal, ou registre o servidor no Claude Code com `claude mcp add` (veja [Quick start](#quick-start)) e peça o diagnóstico.

### Ambiente de demonstração

O repositório traz um addon fictício, `library_loans` (biblioteca com livros, empréstimos e multas), com seis bugs realistas, e um Docker Compose com **Odoo 18 na porta 8070**. Cada bug tem o traceback real e o diagnóstico esperado em `tests/fixtures/bugs/`.

Validação de ponta a ponta: os rascunhos gerados pela ferramenta, com só as linhas `# FIX` completadas, foram instalados num banco novo, e as seis ações passaram a funcionar.

### Limitações

- A classificação é por regras: erros desconhecidos são localizados, mas as dicas são genéricas.
- O rascunho é um ponto de partida. As linhas marcadas com `# FIX` precisam ser completadas.
- Views XML, templates QWeb e regras de registro ainda não são indexados.
- Testado de ponta a ponta no Odoo 18; o Odoo 17 tem só testes unitários.

### Aviso

Projeto independente, sem vínculo com a Odoo S.A. nem com a Anthropic. Odoo é marca da Odoo S.A.; Claude é marca da Anthropic. O addon de demonstração, os dados e os bugs são fictícios.

As tabelas de categorias, ferramentas, configuração e problemas comuns ficam na versão em inglês acima. Os nomes técnicos são os mesmos.
