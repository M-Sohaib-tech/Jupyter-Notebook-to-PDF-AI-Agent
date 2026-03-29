# nb2pdf · Jupyter Notebook to PDF AI Agent

Convert any `.ipynb` Jupyter Notebook into a **professionally formatted, ready-to-submit PDF report** in a single command.

---

## ✨ Features

| Feature | Details |
|---------|---------|
| **Markdown rendering** | Headings (H1–H4), bold, italic, lists, blockquotes, tables, inline code, horizontal rules |
| **Syntax highlighting** | Python code cells with full token-level colour coding (Catppuccin-inspired dark theme) |
| **Cell outputs** | Stdout, stderr, and `execute_result` outputs in styled output blocks |
| **Error tracebacks** | Red-bordered error blocks with stripped ANSI codes |
| **Image outputs** | Base64 PNG/JPEG figures rendered inline at correct aspect ratio |
| **Cover page** | Title, author, source file, and generation date |
| **Table of contents** | Auto-generated with page numbers |
| **Header & footer** | Report title in header, page numbers + date in footer |
| **Cell numbering** | `In [N]:` labels matching the original notebook |

---

## 🛠 Installation

### Requirements

- Python 3.10+
- pip

### Install dependencies

```bash
pip install reportlab pygments mistune
```

That's it — no Jupyter, no LaTeX, no nbconvert needed.

---

## 🚀 Usage

### Basic usage

```bash
python nb2pdf_agent.py notebook.ipynb
```

Produces `notebook.pdf` in the same directory.

### Full options

```bash
python nb2pdf_agent.py notebook.ipynb \
    --output  report.pdf \
    --title   "My Analysis Report" \
    --author  "Jane Smith"
```

### CLI Reference

| Argument | Short | Default | Description |
|----------|-------|---------|-------------|
| `notebook` | — | *(required)* | Path to the `.ipynb` file |
| `--output` | `-o` | `<notebook>.pdf` | Output PDF path |
| `--title` | `-t` | Derived from filename | Cover page title |
| `--author` | `-a` | *(empty)* | Author name on cover |

---

## 📦 Project Structure

```
.
├── nb2pdf_agent.py    # Main agent script
├── README.md          # This file
└── sample_output.pdf  # Demo PDF generated from sample_notebook.ipynb
```

---

## 🏗 Architecture

```
nb2pdf_agent.py
│
├── load_notebook()          Parse .ipynb JSON
├── extract_cells()          Normalise cells + outputs
│
├── markdown_to_flowables()  Markdown → ReportLab flowables
│   ├── _process_tokens()    Walk mistune AST
│   ├── _inline_markup()     Bold, italic, inline code, links
│   └── _process_table()     Markdown tables → styled Table
│
├── make_code_block()        Pygments tokenisation → coloured Paragraph
├── make_output_block()      stdout/stderr → styled output box
├── make_image_block()       base64 image → RLImage
│
├── NotebookDocTemplate      Custom SimpleDocTemplate with header/footer
├── build_cover()            Cover page flowables
├── build_toc_page()         Table of contents page
└── build_pdf()              Orchestrator: assemble and multiBuild()
```

---

## 🎨 Output Styling

- **Code blocks** — dark background (`#1e1e2e`) with Catppuccin syntax colours
- **Output blocks** — light grey with subtle border; errors in red
- **Headings** — H1 navy + underline, H2 dark blue + rule, H3 accent blue
- **Tables** — accent-coloured header row, alternating row backgrounds
- **Blockquotes** — light blue background with italic text

---

## 🔧 Extending the Agent

### Add a new cell output type

In `_parse_outputs()`, handle the new `output_type` string and append a normalised dict to `parsed`.

### Change the colour scheme

Edit the `PALETTE` dict at the top of `nb2pdf_agent.py`.

### Support other languages

`make_code_block()` uses Pygments `get_lexer_by_name()` — it automatically handles any language Pygments supports. Pass the language tag in the markdown fenced code block (e.g., ` ```javascript `).

---

## 📋 Requirements File

```
reportlab>=4.0
pygments>=2.16
mistune>=3.0
```

---

## 📝 License

MIT — use freely, attribution appreciated.
