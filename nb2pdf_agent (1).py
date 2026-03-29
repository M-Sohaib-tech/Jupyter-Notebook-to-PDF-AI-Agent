#!/usr/bin/env python3
"""
nb2pdf_agent.py — Jupyter Notebook to PDF AI Agent
Converts any .ipynb file into a professionally formatted PDF report.

Usage:
    python nb2pdf_agent.py notebook.ipynb
    python nb2pdf_agent.py notebook.ipynb --output report.pdf
    python nb2pdf_agent.py notebook.ipynb --title "My Report" --author "Jane Smith"
"""

import json
import sys
import os
import re
import argparse
import base64
import io
from datetime import datetime

# ── ReportLab ──────────────────────────────────────────────────────────────
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm, mm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, HRFlowable, KeepTogether, Image as RLImage,
    Preformatted
)
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.lib.utils import ImageReader

# ── Pygments (syntax highlighting) ─────────────────────────────────────────
from pygments import highlight
from pygments.lexers import PythonLexer, get_lexer_by_name, TextLexer
from pygments.formatters import HtmlFormatter
from pygments.token import Token

# ── Mistune (Markdown → HTML → ReportLab) ──────────────────────────────────
import mistune

# ═══════════════════════════════════════════════════════════════════════════
# COLOUR PALETTE
# ═══════════════════════════════════════════════════════════════════════════
PALETTE = {
    "primary":       colors.HexColor("#1a1a2e"),
    "accent":        colors.HexColor("#4361ee"),
    "accent_light":  colors.HexColor("#e8edff"),
    "code_bg":       colors.HexColor("#1e1e2e"),
    "code_fg":       colors.white,
    "output_bg":     colors.HexColor("#f8f9fa"),
    "output_border": colors.HexColor("#dee2e6"),
    "error_bg":      colors.HexColor("#fff0f0"),
    "error_border":  colors.HexColor("#ff4d4d"),
    "error_fg":      colors.HexColor("#c0392b"),
    "table_header":  colors.HexColor("#4361ee"),
    "table_alt":     colors.HexColor("#f0f4ff"),
    "rule":          colors.HexColor("#e0e0e0"),
    "h1":            colors.HexColor("#1a1a2e"),
    "h2":            colors.HexColor("#2d3561"),
    "h3":            colors.HexColor("#4361ee"),
    "blockquote_bg": colors.HexColor("#f0f4ff"),
    "blockquote_bar":colors.HexColor("#4361ee"),
}

PAGE_W, PAGE_H = A4
MARGIN = 2.2 * cm


# ═══════════════════════════════════════════════════════════════════════════
# CUSTOM FLOWABLES
# ═══════════════════════════════════════════════════════════════════════════

class ColorBox(Table):
    """A single-cell table used as a coloured background box."""
    pass


def make_code_block(code_text: str, language: str = "python") -> list:
    """Return a list of flowables representing a styled code block."""
    # Tokenise with Pygments for colour mapping
    try:
        lexer = get_lexer_by_name(language)
    except Exception:
        lexer = TextLexer()

    tokens = list(lexer.get_tokens(code_text))

    # Build a single Paragraph with inline XML colour spans
    xml_parts = []
    for ttype, value in tokens:
        value = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        colour = _token_colour(ttype)
        if colour:
            xml_parts.append(f'<font color="{colour}">{value}</font>')
        else:
            xml_parts.append(value)

    xml_code = "".join(xml_parts)
    # Preserve newlines: ReportLab Paragraph does NOT honour \n inside XML,
    # so we split lines and join with <br/>.
    lines = xml_code.split("\n")
    xml_code = "<br/>".join(lines)

    code_style = ParagraphStyle(
        "CodeStyle",
        fontName="Courier",
        fontSize=8.5,
        leading=13,
        textColor=colors.HexColor("#cdd6f4"),
        backColor=PALETTE["code_bg"],
        leftIndent=10,
        rightIndent=10,
        spaceBefore=0,
        spaceAfter=0,
        borderPadding=(8, 10, 8, 10),
    )

    para = Paragraph(xml_code, code_style)

    data = [[para]]
    tbl = Table(data, colWidths=[PAGE_W - 2 * MARGIN])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALETTE["code_bg"]),
        ("LEFTPADDING",  (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING",   (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 8),
        ("ROUNDEDCORNERS", [4]),
    ]))

    label_style = ParagraphStyle(
        "CodeLabel",
        fontName="Helvetica-Oblique",
        fontSize=7.5,
        textColor=colors.HexColor("#888888"),
        spaceAfter=1,
    )
    label = Paragraph(f"● {language.upper()}", label_style)

    return [Spacer(1, 6), label, tbl, Spacer(1, 10)]


def _token_colour(ttype) -> str | None:
    """Map Pygments token type to a hex colour string."""
    MAP = {
        Token.Keyword:            "#cba6f7",
        Token.Keyword.Namespace:  "#cba6f7",
        Token.Name.Builtin:       "#89b4fa",
        Token.Name.Function:      "#89dceb",
        Token.Name.Class:         "#f9e2af",
        Token.Literal.String:     "#a6e3a1",
        Token.Literal.String.Doc: "#6c7086",
        Token.Literal.Number:     "#fab387",
        Token.Comment:            "#6c7086",
        Token.Comment.Single:     "#6c7086",
        Token.Operator:           "#89dceb",
        Token.Punctuation:        "#cdd6f4",
        Token.Name.Decorator:     "#f38ba8",
    }
    for k, v in MAP.items():
        if ttype is k or ttype in k:
            return v
    return None


def make_output_block(text: str, is_error: bool = False) -> list:
    """Return flowables for a cell output (stdout / stderr / error)."""
    bg     = PALETTE["error_bg"]     if is_error else PALETTE["output_bg"]
    border = PALETTE["error_border"] if is_error else PALETTE["output_border"]
    fg     = PALETTE["error_fg"]     if is_error else PALETTE["primary"]

    label_text = "✖ ERROR" if is_error else "▶ OUTPUT"
    label_colour = PALETTE["error_fg"] if is_error else PALETTE["accent"]

    label_style = ParagraphStyle(
        "OutLabel",
        fontName="Helvetica-Bold",
        fontSize=7.5,
        textColor=label_colour,
        spaceAfter=1,
    )
    label = Paragraph(label_text, label_style)

    out_style = ParagraphStyle(
        "OutputStyle",
        fontName="Courier",
        fontSize=8,
        leading=12,
        textColor=fg,
    )

    # Sanitise text
    safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    lines = safe.split("\n")
    safe = "<br/>".join(lines)
    para = Paragraph(safe, out_style)

    data = [[para]]
    tbl = Table(data, colWidths=[PAGE_W - 2 * MARGIN])
    tbl.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, -1), bg),
        ("BOX",          (0, 0), (-1, -1), 0.75, border),
        ("LEFTPADDING",  (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING",   (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 7),
    ]))

    return [label, tbl, Spacer(1, 10)]


def make_image_block(image_data: str, mime: str = "image/png") -> list:
    """Return flowables for a base64-encoded image output."""
    try:
        raw = base64.b64decode(image_data)
        buf = io.BytesIO(raw)
        img_reader = ImageReader(buf)
        iw, ih = img_reader.getSize()

        max_w = PAGE_W - 2 * MARGIN - 2 * cm
        max_h = 12 * cm
        scale = min(max_w / iw, max_h / ih, 1.0)
        final_w, final_h = iw * scale, ih * scale

        buf.seek(0)
        img = RLImage(buf, width=final_w, height=final_h)

        label_style = ParagraphStyle(
            "ImgLabel",
            fontName="Helvetica-Oblique",
            fontSize=7.5,
            textColor=colors.HexColor("#888888"),
            spaceAfter=2,
        )
        label = Paragraph("◈ FIGURE OUTPUT", label_style)
        return [Spacer(1, 4), label, img, Spacer(1, 10)]
    except Exception as e:
        err_style = ParagraphStyle("err", fontName="Helvetica-Oblique",
                                   fontSize=8, textColor=PALETTE["error_fg"])
        return [Paragraph(f"[Image could not be rendered: {e}]", err_style)]


# ═══════════════════════════════════════════════════════════════════════════
# MARKDOWN → REPORTLAB CONVERTER
# ═══════════════════════════════════════════════════════════════════════════

def _build_styles() -> dict:
    base = getSampleStyleSheet()
    s = {}

    def add(name, **kw):
        s[name] = ParagraphStyle(name, **kw)

    add("h1", fontName="Helvetica-Bold", fontSize=18, leading=24,
        textColor=PALETTE["h1"], spaceBefore=16, spaceAfter=6,
        borderPadding=(0, 0, 4, 0))
    add("h2", fontName="Helvetica-Bold", fontSize=14, leading=18,
        textColor=PALETTE["h2"], spaceBefore=14, spaceAfter=5)
    add("h3", fontName="Helvetica-Bold", fontSize=11.5, leading=15,
        textColor=PALETTE["h3"], spaceBefore=10, spaceAfter=4)
    add("h4", fontName="Helvetica-Bold", fontSize=10, leading=14,
        textColor=PALETTE["h2"], spaceBefore=8, spaceAfter=3)
    add("body", fontName="Helvetica", fontSize=9.5, leading=15,
        textColor=PALETTE["primary"], spaceBefore=0, spaceAfter=6,
        alignment=TA_JUSTIFY)
    add("bullet", fontName="Helvetica", fontSize=9.5, leading=15,
        textColor=PALETTE["primary"], leftIndent=18, bulletIndent=6,
        spaceBefore=1, spaceAfter=2)
    add("blockquote", fontName="Helvetica-Oblique", fontSize=9.5, leading=15,
        textColor=colors.HexColor("#555577"), leftIndent=20,
        backColor=PALETTE["blockquote_bg"], spaceBefore=6, spaceAfter=6,
        borderPadding=(6, 8, 6, 12))
    add("inlinecode", fontName="Courier", fontSize=8.5, leading=13,
        textColor=PALETTE["h3"], backColor=PALETTE["accent_light"],
        spaceBefore=0, spaceAfter=0)
    return s


STYLES = _build_styles()


def _strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences."""
    return re.sub(r'\x1b\[[0-9;]*[mK]', '', text)


def _safe_para(text: str, style) -> Paragraph:
    """Create a Paragraph, escaping stray XML characters."""
    text = text.replace("&", "&amp;")
    # Re-allow intentional tags like <b>, <i>, <font ...>, <br/>
    # by un-escaping them selectively — here we keep it simple
    try:
        return Paragraph(text, style)
    except Exception:
        safe = re.sub(r'<[^>]+>', '', text)
        return Paragraph(safe, style)


def markdown_to_flowables(md_source: str) -> list:
    """Convert a markdown string to a list of ReportLab flowables."""
    flowables = []

    # Use mistune to get an AST-like token stream
    md = mistune.create_markdown(renderer=None)  # returns tokens
    tokens = md(md_source)

    _process_tokens(tokens, flowables)
    return flowables


def _inline_markup(text: str) -> str:
    """Convert inline markdown to ReportLab XML."""
    # Bold + Italic
    text = re.sub(r'\*\*\*(.+?)\*\*\*', r'<b><i>\1</i></b>', text)
    # Bold
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    text = re.sub(r'__(.+?)__',    r'<b>\1</b>', text)
    # Italic
    text = re.sub(r'\*(.+?)\*',    r'<i>\1</i>', text)
    text = re.sub(r'_(.+?)_',      r'<i>\1</i>', text)
    # Inline code
    text = re.sub(r'`([^`]+)`',
                  r'<font name="Courier" color="#4361ee">\1</font>', text)
    # Links (keep label, drop URL)
    text = re.sub(r'\[([^\]]+)\]\([^\)]+\)',
                  r'<font color="#4361ee"><u>\1</u></font>', text)
    return text


def _process_tokens(tokens, flowables: list):
    """Recursively walk mistune AST tokens into flowables."""
    if not tokens:
        return

    for token in tokens:
        t = token.get("type", "")

        if t == "heading":
            level = token.get("attrs", {}).get("level", 1)
            raw = _extract_text(token.get("children", []))
            style_key = f"h{min(level, 4)}"
            style = STYLES.get(style_key, STYLES["body"])
            text = _inline_markup(raw.replace("&", "&amp;"))
            flowables.append(_safe_para(text, style))
            if level == 1:
                flowables.append(HRFlowable(
                    width="100%", thickness=1.5,
                    color=PALETTE["accent"], spaceAfter=8
                ))
            elif level == 2:
                flowables.append(HRFlowable(
                    width="100%", thickness=0.5,
                    color=PALETTE["rule"], spaceAfter=6
                ))

        elif t == "paragraph":
            raw = _extract_text(token.get("children", []))
            text = _inline_markup(raw.replace("&", "&amp;"))
            flowables.append(_safe_para(text, STYLES["body"]))
            flowables.append(Spacer(1, 3))

        elif t == "list":
            ordered = token.get("attrs", {}).get("ordered", False)
            items = token.get("children", [])
            for idx, item in enumerate(items):
                raw = _extract_text_deep(item)
                text = _inline_markup(raw.replace("&", "&amp;"))
                prefix = f"{idx+1}." if ordered else "•"
                style = STYLES["bullet"]
                flowables.append(_safe_para(f"{prefix}  {text}", style))
            flowables.append(Spacer(1, 4))

        elif t == "block_quote":
            raw = _extract_text_deep(token)
            text = _inline_markup(raw.replace("&", "&amp;"))
            flowables.append(_safe_para(f'<i>{text}</i>', STYLES["blockquote"]))
            flowables.append(Spacer(1, 4))

        elif t == "block_code":
            code = token.get("raw", "")
            lang = (token.get("attrs", {}) or {}).get("info", "python") or "python"
            flowables.extend(make_code_block(code, lang.strip()))

        elif t == "table":
            _process_table(token, flowables)

        elif t == "thematic_break":
            flowables.append(HRFlowable(
                width="100%", thickness=1,
                color=PALETTE["rule"],
                spaceBefore=8, spaceAfter=8
            ))

        elif t == "blank_line":
            flowables.append(Spacer(1, 4))

        else:
            # Fall back: try to extract any text
            raw = _extract_text_deep(token)
            if raw.strip():
                text = _inline_markup(raw.replace("&", "&amp;"))
                flowables.append(_safe_para(text, STYLES["body"]))


def _extract_text(children: list) -> str:
    parts = []
    for child in children:
        ct = child.get("type", "")
        if ct == "text":
            parts.append(child.get("raw", ""))
        elif ct == "softline":
            parts.append(" ")
        elif ct == "linebreak":
            parts.append("<br/>")
        elif ct in ("strong", "emphasis", "link", "codespan"):
            inner = _extract_text(child.get("children", []))
            if ct == "strong":
                parts.append(f"**{inner}**")
            elif ct == "emphasis":
                parts.append(f"*{inner}*")
            elif ct == "codespan":
                parts.append(f"`{child.get('raw','')}`")
            else:
                parts.append(inner)
        else:
            parts.append(_extract_text(child.get("children", [])))
    return "".join(parts)


def _extract_text_deep(token) -> str:
    if isinstance(token, str):
        return token
    if isinstance(token, list):
        return "".join(_extract_text_deep(t) for t in token)
    children = token.get("children", [])
    raw = token.get("raw", "")
    if children:
        return _extract_text(children)
    return raw


def _process_table(token, flowables: list):
    """Render a markdown table as a ReportLab Table."""
    head_row = token.get("children", [{}])[0]
    body_rows = token.get("children", [])[1:]

    def cells_from(row_token):
        cells = []
        for cell in row_token.get("children", []):
            raw = _extract_text(cell.get("children", []))
            cells.append(raw)
        return cells

    header_cells = cells_from(head_row)
    data = [header_cells]
    for row in body_rows:
        data.append(cells_from(row))

    col_count = len(header_cells)
    avail_w = PAGE_W - 2 * MARGIN
    col_w = avail_w / col_count

    th_style = ParagraphStyle("TH", fontName="Helvetica-Bold",
                               fontSize=9, textColor=colors.white)
    td_style = ParagraphStyle("TD", fontName="Helvetica",
                               fontSize=9, textColor=PALETTE["primary"])

    table_data = []
    for r_idx, row in enumerate(data):
        row_cells = []
        for cell in row:
            st = th_style if r_idx == 0 else td_style
            row_cells.append(Paragraph(_inline_markup(cell), st))
        table_data.append(row_cells)

    tbl = Table(table_data, colWidths=[col_w] * col_count)
    style_cmds = [
        ("BACKGROUND",   (0, 0), (-1, 0),  PALETTE["table_header"]),
        ("TEXTCOLOR",    (0, 0), (-1, 0),  colors.white),
        ("FONTNAME",     (0, 0), (-1, 0),  "Helvetica-Bold"),
        ("FONTSIZE",     (0, 0), (-1, -1), 9),
        ("GRID",         (0, 0), (-1, -1), 0.5, PALETTE["rule"]),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALETTE["table_alt"]]),
        ("LEFTPADDING",  (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING",   (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 5),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
    ]
    tbl.setStyle(TableStyle(style_cmds))
    flowables.append(Spacer(1, 6))
    flowables.append(tbl)
    flowables.append(Spacer(1, 8))


# ═══════════════════════════════════════════════════════════════════════════
# NOTEBOOK PARSER
# ═══════════════════════════════════════════════════════════════════════════

def load_notebook(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        nb = json.load(f)
    if nb.get("nbformat", 0) < 4:
        raise ValueError("Only nbformat v4+ notebooks are supported.")
    return nb


def extract_cells(nb: dict) -> list:
    """Return list of normalised cell dicts."""
    cells = []
    for raw in nb.get("cells", []):
        ctype = raw.get("cell_type", "")
        source = raw.get("source", [])
        source_text = "".join(source) if isinstance(source, list) else source
        outputs = _parse_outputs(raw.get("outputs", []))
        cells.append({"type": ctype, "source": source_text, "outputs": outputs})
    return cells


def _parse_outputs(raw_outputs: list) -> list:
    """Normalise cell outputs into {kind, text, mime, data} dicts."""
    parsed = []
    for out in raw_outputs:
        otype = out.get("output_type", "")

        if otype in ("stream",):
            txt = out.get("text", [])
            txt = "".join(txt) if isinstance(txt, list) else txt
            parsed.append({"kind": "stream", "text": _strip_ansi(txt)})

        elif otype == "error":
            tb = out.get("traceback", [])
            tb_text = "\n".join(_strip_ansi(line) for line in tb)
            ename = out.get("ename", "Error")
            evalue = out.get("evalue", "")
            parsed.append({
                "kind": "error",
                "text": f"{ename}: {evalue}\n\n{tb_text}"
            })

        elif otype in ("display_data", "execute_result"):
            data = out.get("data", {})
            # Prefer image output
            for mime in ("image/png", "image/jpeg", "image/svg+xml"):
                if mime in data:
                    parsed.append({
                        "kind": "image", "mime": mime, "data": data[mime]
                    })
                    break
            else:
                # Fall back to text/plain
                txt = data.get("text/plain", "")
                if isinstance(txt, list):
                    txt = "".join(txt)
                if txt.strip():
                    parsed.append({"kind": "stream", "text": _strip_ansi(txt)})

    return parsed


# ═══════════════════════════════════════════════════════════════════════════
# PAGE TEMPLATE (header / footer / page numbers)
# ═══════════════════════════════════════════════════════════════════════════

class NotebookDocTemplate(SimpleDocTemplate):
    def __init__(self, *args, report_title="Notebook Report", **kwargs):
        super().__init__(*args, **kwargs)
        self.report_title = report_title

    def handle_pageBegin(self):
        super().handle_pageBegin()

    def afterPage(self):
        canvas = self.canv
        page_num = canvas.getPageNumber()
        w, h = A4

        # Header bar
        canvas.saveState()
        canvas.setFillColor(PALETTE["primary"])
        canvas.rect(0, h - 1.2 * cm, w, 1.2 * cm, fill=1, stroke=0)

        canvas.setFont("Helvetica-Bold", 8)
        canvas.setFillColor(colors.white)
        canvas.drawString(MARGIN, h - 0.82 * cm, self.report_title)

        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(w - MARGIN, h - 0.82 * cm, "nb2pdf · AI Report Agent")

        # Footer
        canvas.setFillColor(PALETTE["rule"])
        canvas.rect(MARGIN, 0.9 * cm, w - 2 * MARGIN, 0.4, fill=1, stroke=0)

        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#888888"))
        canvas.drawString(MARGIN, 0.55 * cm,
                          f"Generated: {datetime.now().strftime('%B %d, %Y')}")
        canvas.drawRightString(w - MARGIN, 0.55 * cm, f"Page {page_num}")
        canvas.restoreState()


# ═══════════════════════════════════════════════════════════════════════════
# COVER PAGE
# ═══════════════════════════════════════════════════════════════════════════

def build_cover(title: str, author: str, nb_path: str) -> list:
    flowables = []
    flowables.append(Spacer(1, 3 * cm))

    # Accent bar
    tbl = Table([[""]], colWidths=[PAGE_W - 2 * MARGIN], rowHeights=[6])
    tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PALETTE["accent"])]))
    flowables.append(tbl)
    flowables.append(Spacer(1, 0.5 * cm))

    # Title
    title_style = ParagraphStyle(
        "CoverTitle", fontName="Helvetica-Bold", fontSize=26, leading=34,
        textColor=PALETTE["primary"], spaceAfter=10, alignment=TA_LEFT
    )
    flowables.append(Paragraph(title, title_style))

    # Subtitle
    sub_style = ParagraphStyle(
        "CoverSub", fontName="Helvetica", fontSize=12, leading=18,
        textColor=PALETTE["accent"], spaceAfter=4
    )
    flowables.append(Paragraph("Jupyter Notebook Report", sub_style))
    flowables.append(Spacer(1, 0.3 * cm))

    # Thin rule
    flowables.append(HRFlowable(width="100%", thickness=0.5, color=PALETTE["rule"],
                                spaceBefore=4, spaceAfter=12))

    # Meta info
    meta_style = ParagraphStyle(
        "Meta", fontName="Helvetica", fontSize=10, leading=18,
        textColor=PALETTE["h2"], spaceAfter=3
    )
    if author:
        flowables.append(Paragraph(f"<b>Author:</b>  {author}", meta_style))
    flowables.append(Paragraph(
        f"<b>Source:</b>  {os.path.basename(nb_path)}", meta_style))
    flowables.append(Paragraph(
        f"<b>Date:</b>    {datetime.now().strftime('%B %d, %Y')}", meta_style))

    flowables.append(Spacer(1, 2 * cm))

    # Tag badge
    badge_style = ParagraphStyle(
        "Badge", fontName="Helvetica-Bold", fontSize=8, textColor=colors.white,
        backColor=PALETTE["accent"], borderPadding=(4, 8, 4, 8)
    )
    badge_tbl = Table([["  nb2pdf · AI-Powered Report  "]],
                      colWidths=[5.5 * cm])
    badge_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALETTE["accent"]),
        ("TEXTCOLOR",  (0, 0), (-1, -1), colors.white),
        ("FONTNAME",   (0, 0), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE",   (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("ROUNDEDCORNERS", [3]),
    ]))
    flowables.append(badge_tbl)

    flowables.append(PageBreak())
    return flowables


# ═══════════════════════════════════════════════════════════════════════════
# TABLE OF CONTENTS
# ═══════════════════════════════════════════════════════════════════════════

def build_toc_page(toc: TableOfContents) -> list:
    flowables = []

    heading_style = ParagraphStyle(
        "TOCHeading", fontName="Helvetica-Bold", fontSize=16,
        textColor=PALETTE["h1"], spaceAfter=6
    )
    flowables.append(Paragraph("Table of Contents", heading_style))
    flowables.append(HRFlowable(width="100%", thickness=1.5,
                                color=PALETTE["accent"], spaceAfter=12))
    flowables.append(toc)
    flowables.append(PageBreak())
    return flowables


# ═══════════════════════════════════════════════════════════════════════════
# MAIN BUILDER
# ═══════════════════════════════════════════════════════════════════════════

def build_pdf(nb_path: str, output_path: str, title: str = None, author: str = "") -> str:
    print(f"[nb2pdf] Loading notebook: {nb_path}")
    nb = load_notebook(nb_path)
    cells = extract_cells(nb)

    nb_name = os.path.splitext(os.path.basename(nb_path))[0]
    report_title = title or nb_name.replace("_", " ").replace("-", " ").title()

    print(f"[nb2pdf] Parsed {len(cells)} cells")
    print(f"[nb2pdf] Building PDF: {output_path}")

    doc = NotebookDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        report_title=report_title,
    )

    # TOC object
    toc = TableOfContents()
    toc.levelStyles = [
        ParagraphStyle("TOCEntry1", fontName="Helvetica-Bold", fontSize=10,
                       leftIndent=0, leading=16, textColor=PALETTE["h2"],
                       spaceAfter=2),
        ParagraphStyle("TOCEntry2", fontName="Helvetica", fontSize=9,
                       leftIndent=16, leading=14, textColor=PALETTE["primary"],
                       spaceAfter=1),
    ]

    story = []
    story += build_cover(report_title, author, nb_path)
    story += build_toc_page(toc)

    cell_num = 0
    for cell in cells:
        ctype = cell["type"]
        source = cell["source"].strip()
        outputs = cell["outputs"]

        if not source and not outputs:
            continue

        if ctype == "markdown":
            md_flowables = markdown_to_flowables(source)
            story += md_flowables

        elif ctype == "code":
            cell_num += 1
            # Code cell label
            label_style = ParagraphStyle(
                "CellLabel", fontName="Helvetica-Bold", fontSize=7.5,
                textColor=PALETTE["accent"], spaceBefore=8, spaceAfter=0
            )
            story.append(Paragraph(f"In [{cell_num}]:", label_style))
            story += make_code_block(source, "python")

            # Outputs
            for out in outputs:
                kind = out.get("kind")
                if kind == "image":
                    story += make_image_block(out["data"], out.get("mime", "image/png"))
                elif kind == "error":
                    story += make_output_block(out["text"], is_error=True)
                elif kind == "stream":
                    story += make_output_block(out["text"], is_error=False)

        elif ctype == "raw":
            raw_style = ParagraphStyle(
                "Raw", fontName="Courier", fontSize=8, leading=12,
                textColor=colors.HexColor("#555555"), leftIndent=10
            )
            safe = source.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            lines = safe.split("\n")
            story.append(Paragraph("<br/>".join(lines), raw_style))
            story.append(Spacer(1, 6))

    # Hook TOC into headings
    def on_later_pages(canvas, doc):
        pass  # handled by afterPage

    def _add_toc_entries(canvas, doc, story_items):
        pass

    # Build with multi-pass for TOC
    doc.multiBuild(story)

    print(f"[nb2pdf] ✓ PDF written to: {output_path}")
    return output_path


# ═══════════════════════════════════════════════════════════════════════════
# CLI ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="nb2pdf · Convert Jupyter Notebooks to professional PDF reports",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python nb2pdf_agent.py analysis.ipynb
  python nb2pdf_agent.py analysis.ipynb --output report.pdf
  python nb2pdf_agent.py analysis.ipynb --title "Q3 Analysis" --author "Alice Chen"
        """
    )
    parser.add_argument("notebook", help="Path to the .ipynb file")
    parser.add_argument("--output", "-o", default=None,
                        help="Output PDF path (default: <notebook_name>.pdf)")
    parser.add_argument("--title",  "-t", default=None,
                        help="Report title (default: derived from filename)")
    parser.add_argument("--author", "-a", default="",
                        help="Author name shown on the cover page")

    args = parser.parse_args()

    if not os.path.isfile(args.notebook):
        print(f"[nb2pdf] ERROR: File not found: {args.notebook}")
        sys.exit(1)

    if not args.notebook.endswith(".ipynb"):
        print("[nb2pdf] WARNING: File does not have .ipynb extension, proceeding anyway.")

    out = args.output or os.path.splitext(args.notebook)[0] + ".pdf"
    build_pdf(args.notebook, out, title=args.title, author=args.author)


if __name__ == "__main__":
    main()
