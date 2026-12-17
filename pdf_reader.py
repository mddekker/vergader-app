"""
Documentlezer voor de vergader-app.

Leest vrijwel elk bestandstype dat in een vergaderbundel kan zitten en levert per bestand een
DocumentResult: tekst met pagina- of slidemarkeringen, tabellen, eventuele afbeeldingen (voor
scans en foto's, die Claude als beeld meekrijgt), waarschuwingen en bij e-mails en zip-bestanden
de bijlagen als onderliggende documenten.

Ondersteund:
- PDF (tekst, tabellen; pagina's zonder tekst gaan als beeld mee)
- Word (.docx, .doc, .odt, .rtf), PowerPoint (.pptx, .ppt, .odp), Excel (.xlsx, .xlsm, .xls, .ods, .csv, .tsv)
- E-mail (.eml, .msg) inclusief bijlagen, recursief
- Tekst (.txt, .md, .json, .xml, .html, .htm, .log)
- Afbeeldingen (.png, .jpg, .jpeg, .webp, .gif, .bmp, .tif, .tiff) als beeld voor Claude
- Zip-bestanden (de inhoud wordt uitgepakt en gelezen)

Oude Office-formaten en OpenDocument worden omgezet met LibreOffice als dat aanwezig is
(op Streamlit Cloud via packages.txt).
"""

from __future__ import annotations

import email
import html as html_lib
import io
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from email import policy
from pathlib import Path
from typing import Optional

import pdfplumber
from docx import Document
from pptx import Presentation
from openpyxl import load_workbook

try:
    import extract_msg
except ImportError:  # pragma: no cover
    extract_msg = None

try:
    import pypdfium2 as pdfium
except ImportError:  # pragma: no cover
    pdfium = None

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None

try:
    import xlrd
except ImportError:  # pragma: no cover
    xlrd = None

try:
    from striprtf.striprtf import rtf_to_text
except ImportError:  # pragma: no cover
    rtf_to_text = None


MAX_AFBEELDINGEN_PER_DOC = 15      # pagina's zonder tekst die als beeld meegaan
MAX_AFBEELDING_PIXELS = 1600       # langste zijde
MAX_NESTING = 3                    # e-mail in zip in e-mail ...
MAX_RIJEN_PER_WERKBLAD = 500


@dataclass
class DocumentResult:
    name: str
    kind: str = ""
    text: str = ""
    pages: int = 0
    chars: int = 0
    warning: str = ""
    error: str = ""
    empty_pages: list = field(default_factory=list)
    images: list = field(default_factory=list)      # lijst van (label, media_type, bytes)
    children: list = field(default_factory=list)    # bijlagen (DocumentResult)
    parent: str = ""

    @property
    def ok(self) -> bool:
        return not self.error

    def alle(self) -> list:
        """Dit document plus alle bijlagen, in leesvolgorde."""
        out = [self]
        for c in self.children:
            out.extend(c.alle())
        return out

    @property
    def totaal_tekens(self) -> int:
        return sum(d.chars for d in self.alle())

    @property
    def totaal_afbeeldingen(self) -> int:
        return sum(len(d.images) for d in self.alle())


# ---------------------------------------------------------------------------
# Hulpfuncties
# ---------------------------------------------------------------------------

def _clean(text: str) -> str:
    lines = [ln.rstrip() for ln in text.splitlines()]
    out, blank = [], 0
    for ln in lines:
        if ln.strip():
            out.append(ln)
            blank = 0
        else:
            blank += 1
            if blank <= 1:
                out.append("")
    return "\n".join(out).strip()


def _table_to_text(table) -> str:
    rows = []
    for row in table or []:
        cells = [(c or "").replace("\n", " ").strip() for c in row]
        if any(cells):
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def _read_bytes(source) -> bytes:
    if isinstance(source, (bytes, bytearray)):
        return bytes(source)
    if hasattr(source, "read"):
        if hasattr(source, "seek"):
            source.seek(0)
        raw = source.read()
        if isinstance(raw, str):
            raw = raw.encode("utf-8", errors="ignore")
        return raw
    with open(source, "rb") as f:
        return f.read()


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def _strip_html(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|head).*?</\1>", "", html)
    html = re.sub(r"(?i)<br\s*/?>", "\n", html)
    html = re.sub(r"(?i)</(p|div|tr|li|h\d|table|section)>", "\n", html)
    html = re.sub(r"(?i)</t[dh]>", " | ", html)
    text = re.sub(r"<[^>]+>", "", html)
    return html_lib.unescape(text)


def _soffice() -> Optional[str]:
    return shutil.which("soffice") or shutil.which("libreoffice")


def _convert_with_soffice(raw: bytes, suffix: str, target: str) -> Optional[bytes]:
    """Zet een bestand om met LibreOffice (bijv. .doc -> docx). Geeft None als dat niet lukt."""
    exe = _soffice()
    if not exe:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / f"bron{suffix}"
        src.write_bytes(raw)
        try:
            subprocess.run(
                [exe, "--headless", "--convert-to", target, "--outdir", tmp, str(src)],
                check=True, capture_output=True, timeout=180,
                env={"HOME": tmp, "PATH": "/usr/bin:/bin:/usr/local/bin"},
            )
        except Exception:
            return None
        out = Path(tmp) / f"bron.{target.split(':')[0]}"
        if out.exists():
            return out.read_bytes()
    return None


def _afbeelding_bytes(img, label: str) -> tuple:
    """Schaal een PIL-afbeelding terug en geef (label, media_type, bytes)."""
    img = img.convert("RGB")
    w, h = img.size
    schaal = MAX_AFBEELDING_PIXELS / max(w, h)
    if schaal < 1:
        img = img.resize((max(1, int(w * schaal)), max(1, int(h * schaal))))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80, optimize=True)
    return (label, "image/jpeg", buf.getvalue())


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

def _extract_pdf(raw: bytes, result: DocumentResult) -> None:
    parts = []
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        result.pages = len(pdf.pages)
        for i, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            page_parts = [f"[Pagina {i}]"]
            if text.strip():
                page_parts.append(text)
            else:
                result.empty_pages.append(i)
            try:
                tables = page.extract_tables() or []
            except Exception:
                tables = []
            for t_idx, table in enumerate(tables, start=1):
                if len(table) >= 2:
                    ttext = _table_to_text(table)
                    if ttext:
                        page_parts.append(f"[Tabel {t_idx} op pagina {i}]\n{ttext}")
            parts.append("\n".join(page_parts))
    result.text = _clean("\n\n".join(parts))

    # Pagina's zonder tekst (scans, grafieken) als beeld meenemen
    if result.empty_pages and pdfium is not None and Image is not None:
        try:
            doc = pdfium.PdfDocument(raw)
            for i in result.empty_pages[:MAX_AFBEELDINGEN_PER_DOC]:
                page = doc[i - 1]
                bitmap = page.render(scale=1.4)
                pil = bitmap.to_pil()
                result.images.append(_afbeelding_bytes(pil, f"{result.name}, pagina {i}"))
            doc.close()
        except Exception:
            pass

    n_leeg = len(result.empty_pages)
    if result.pages and n_leeg == result.pages:
        if result.images:
            result.warning = (
                f"Geen leesbare tekst (scan). {len(result.images)} pagina's gaan als beeld mee naar de analyse."
                + (f" De overige {n_leeg - len(result.images)} pagina's niet." if n_leeg > len(result.images) else "")
            )
        else:
            result.warning = "Geen leesbare tekst gevonden (scan); de inhoud kan niet worden meegenomen."
    elif n_leeg >= 3 and result.images:
        result.warning = f"{n_leeg} van de {result.pages} pagina's zonder tekst gaan als beeld mee."


# ---------------------------------------------------------------------------
# Word / PowerPoint / Excel
# ---------------------------------------------------------------------------

def _extract_docx(raw: bytes, result: DocumentResult) -> None:
    doc = Document(io.BytesIO(raw))
    parts = []
    for p in doc.paragraphs:
        if p.text.strip():
            style = (p.style.name or "").lower() if p.style is not None else ""
            if style.startswith("heading") or style.startswith("kop") or style == "title":
                parts.append(f"\n## {p.text.strip()}")
            else:
                parts.append(p.text)
    for t_idx, table in enumerate(doc.tables, start=1):
        rows = []
        for row in table.rows:
            cells = [cell.text.replace("\n", " ").strip() for cell in row.cells]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            parts.append(f"[Tabel {t_idx}]\n" + "\n".join(rows))
    result.text = _clean("\n\n".join(parts))
    result.pages = max(1, round(len(result.text) / 3000)) if result.text else 0


def _extract_pptx(raw: bytes, result: DocumentResult) -> None:
    pres = Presentation(io.BytesIO(raw))
    parts = []
    for i, slide in enumerate(pres.slides, start=1):
        slide_parts = [f"[Slide {i}]"]
        for shape in slide.shapes:
            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    text = paragraph.text.strip()
                    if text:
                        slide_parts.append(text)
            if getattr(shape, "has_table", False) and shape.has_table:
                rows = []
                for row in shape.table.rows:
                    cells = [cell.text.replace("\n", " ").strip() for cell in row.cells]
                    if any(cells):
                        rows.append(" | ".join(cells))
                if rows:
                    slide_parts.append("[Tabel]\n" + "\n".join(rows))
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                slide_parts.append(f"[Notities: {notes}]")
        parts.append("\n".join(slide_parts))
    result.pages = len(pres.slides)
    result.text = _clean("\n\n".join(parts))


def _fmt_cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return f"{value:.2f}".rstrip("0").rstrip(".")
    return str(value).replace("\n", " ").strip()


def _rows_to_text(sheet_name: str, rows) -> str:
    sheet_parts = [f"[Werkblad: {sheet_name}]"]
    n = 0
    for row in rows:
        cells = [_fmt_cell(c) for c in row]
        if any(cells):
            while cells and not cells[-1]:
                cells.pop()
            sheet_parts.append(" | ".join(cells))
            n += 1
            if n >= MAX_RIJEN_PER_WERKBLAD:
                sheet_parts.append(f"[... werkblad ingekort na {MAX_RIJEN_PER_WERKBLAD} rijen ...]")
                break
    return "\n".join(sheet_parts)


def _extract_xlsx(raw: bytes, result: DocumentResult) -> None:
    wb = load_workbook(io.BytesIO(raw), data_only=True, read_only=True)
    parts = [_rows_to_text(name, wb[name].iter_rows(values_only=True)) for name in wb.sheetnames]
    result.pages = len(wb.sheetnames)
    result.text = _clean("\n\n".join(parts))


def _extract_xls(raw: bytes, result: DocumentResult) -> None:
    if xlrd is None:
        raise RuntimeError("xlrd ontbreekt")
    wb = xlrd.open_workbook(file_contents=raw)
    parts = []
    for sh in wb.sheets():
        parts.append(_rows_to_text(sh.name, (sh.row_values(r) for r in range(sh.nrows))))
    result.pages = wb.nsheets
    result.text = _clean("\n\n".join(parts))


def _extract_csv(raw: bytes, result: DocumentResult) -> None:
    import csv

    text = _decode(raw)
    try:
        dialect = csv.Sniffer().sniff(text[:4000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    result.text = _rows_to_text(result.name, rows)
    result.pages = 1


# ---------------------------------------------------------------------------
# Tekst, HTML, RTF, afbeeldingen
# ---------------------------------------------------------------------------

def _extract_text(raw: bytes, result: DocumentResult) -> None:
    result.text = _clean(_decode(raw))
    result.pages = 1


def _extract_html(raw: bytes, result: DocumentResult) -> None:
    result.text = _clean(_strip_html(_decode(raw)))
    result.pages = 1


def _extract_rtf(raw: bytes, result: DocumentResult) -> None:
    if rtf_to_text is not None:
        result.text = _clean(rtf_to_text(_decode(raw), errors="ignore"))
        result.pages = 1
        return
    converted = _convert_with_soffice(raw, ".rtf", "docx")
    if converted is None:
        raise RuntimeError("RTF kan niet worden gelezen (striprtf en LibreOffice ontbreken)")
    _extract_docx(converted, result)


def _extract_image(raw: bytes, result: DocumentResult) -> None:
    if Image is None:
        raise RuntimeError("Pillow ontbreekt")
    img = Image.open(io.BytesIO(raw))
    result.images.append(_afbeelding_bytes(img, result.name))
    result.pages = 1
    result.text = ""
    result.warning = "Afbeelding gaat als beeld mee naar de analyse."


def _extract_via_soffice(raw: bytes, result: DocumentResult, suffix: str, target: str, handler) -> None:
    converted = _convert_with_soffice(raw, suffix, target)
    if converted is None:
        raise RuntimeError(
            f"Dit formaat ({suffix}) vraagt LibreOffice voor conversie en dat is hier niet beschikbaar. "
            "Sla het bestand op als modern Office-formaat of PDF."
        )
    handler(converted, result)


# ---------------------------------------------------------------------------
# E-mail, Outlook, zip (met bijlagen)
# ---------------------------------------------------------------------------

def _headers(van, aan, cc, datum, onderwerp) -> str:
    regels = [f"Van: {van or ''}", f"Aan: {aan or ''}", f"Cc: {cc or ''}", f"Datum: {datum or ''}", f"Onderwerp: {onderwerp or ''}"]
    return "\n".join(r for r in regels if r.split(":", 1)[1].strip())


def _voeg_bijlage_toe(result: DocumentResult, naam: str, data: bytes, diepte: int) -> None:
    if not naam or not data:
        return
    if diepte >= MAX_NESTING:
        result.warning = (result.warning + " " if result.warning else "") + f"Bijlage {naam} te diep genest, overgeslagen."
        return
    child = extract_document(data, name=naam, diepte=diepte + 1)
    child.parent = result.name
    result.children.append(child)


_SKIP_BIJLAGEN = re.compile(r"^(image\d{3}\.(png|gif|jpg)|.*\.(ics|vcf|p7s|asc))$", re.IGNORECASE)


def _extract_eml(raw: bytes, result: DocumentResult, diepte: int = 0) -> None:
    msg = email.message_from_bytes(raw, policy=policy.default)
    head = _headers(msg.get("From"), msg.get("To"), msg.get("Cc"), msg.get("Date"), msg.get("Subject"))

    body_plain, body_html = "", ""
    bijlagen = []

    def loop(part):
        nonlocal body_plain, body_html
        ct = part.get_content_type()
        if part.is_multipart() and not ct.startswith("message/"):
            for sub in part.iter_parts():
                loop(sub)
            return
        fn = part.get_filename()
        disp = (part.get("Content-Disposition") or "").lower()
        if ct.startswith("message/"):
            try:
                inner = part.get_payload(0) if part.is_multipart() else None
                data = inner.as_bytes() if inner is not None else part.get_payload(decode=True)
                bijlagen.append((fn or "doorgestuurd_bericht.eml", data or b""))
            except Exception:
                pass
            return
        if fn and ("attachment" in disp or not ct.startswith("text/")):
            try:
                bijlagen.append((fn, part.get_payload(decode=True) or b""))
            except Exception:
                pass
            return
        if ct == "text/plain" and not body_plain:
            try:
                body_plain = part.get_content()
            except Exception:
                pass
        elif ct == "text/html" and not body_html:
            try:
                body_html = part.get_content()
            except Exception:
                pass

    loop(msg)
    body = body_plain or (_strip_html(body_html) if body_html else "")
    result.text = _clean(head + "\n\n" + body)
    result.pages = 1
    for fn, data in bijlagen:
        if _SKIP_BIJLAGEN.match(fn) and len(data) < 50_000:
            continue  # handtekening-plaatjes e.d.
        _voeg_bijlage_toe(result, fn, data, diepte)
    if result.children:
        result.text += "\n\n[Bijlagen: " + ", ".join(c.name for c in result.children) + "]"


def _extract_msg(raw: bytes, result: DocumentResult, diepte: int = 0) -> None:
    if extract_msg is None:
        raise RuntimeError("extract-msg ontbreekt")
    msg = extract_msg.Message(io.BytesIO(raw))
    head = _headers(msg.sender, msg.to, msg.cc, msg.date, msg.subject)
    body = (msg.body or "").strip()
    if not body and getattr(msg, "htmlBody", None):
        try:
            hb = msg.htmlBody
            body = _strip_html(hb.decode("utf-8", errors="ignore") if isinstance(hb, bytes) else hb)
        except Exception:
            pass
    result.text = _clean(head + "\n\n" + body)
    result.pages = 1
    for att in getattr(msg, "attachments", []) or []:
        try:
            naam = att.longFilename or att.shortFilename or ""
            data = att.data
            if hasattr(data, "exportBytes"):
                # Ingesloten bericht: als .eml uitlezen
                try:
                    data = data.exportBytes()
                    naam = (naam or "ingesloten_bericht").rsplit(".", 1)[0] + ".eml"
                except Exception:
                    continue
            if not isinstance(data, (bytes, bytearray)):
                continue
            if _SKIP_BIJLAGEN.match(naam) and len(data) < 50_000:
                continue
            _voeg_bijlage_toe(result, naam, bytes(data), diepte)
        except Exception:
            continue
    if result.children:
        result.text += "\n\n[Bijlagen: " + ", ".join(c.name for c in result.children) + "]"


def _extract_zip(raw: bytes, result: DocumentResult, diepte: int = 0) -> None:
    namen = []
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        for info in zf.infolist():
            if info.is_dir() or info.filename.startswith("__MACOSX") or Path(info.filename).name.startswith("."):
                continue
            if info.file_size > 200 * 1024 * 1024:
                continue
            data = zf.read(info)
            _voeg_bijlage_toe(result, Path(info.filename).name, data, diepte)
            namen.append(Path(info.filename).name)
    result.text = "[Zip-bestand met " + str(len(namen)) + " bestanden: " + ", ".join(namen) + "]" if namen else ""
    result.pages = len(namen)


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

_HANDLERS = {
    ".pdf": (lambda r, d, n: _extract_pdf(r, d), "PDF"),
    ".docx": (lambda r, d, n: _extract_docx(r, d), "Word"),
    ".docm": (lambda r, d, n: _extract_docx(r, d), "Word"),
    ".doc": (lambda r, d, n: _extract_via_soffice(r, d, ".doc", "docx", _extract_docx), "Word (oud)"),
    ".odt": (lambda r, d, n: _extract_via_soffice(r, d, ".odt", "docx", _extract_docx), "OpenDocument"),
    ".rtf": (lambda r, d, n: _extract_rtf(r, d), "RTF"),
    ".pptx": (lambda r, d, n: _extract_pptx(r, d), "PowerPoint"),
    ".pptm": (lambda r, d, n: _extract_pptx(r, d), "PowerPoint"),
    ".ppt": (lambda r, d, n: _extract_via_soffice(r, d, ".ppt", "pptx", _extract_pptx), "PowerPoint (oud)"),
    ".odp": (lambda r, d, n: _extract_via_soffice(r, d, ".odp", "pptx", _extract_pptx), "OpenDocument"),
    ".xlsx": (lambda r, d, n: _extract_xlsx(r, d), "Excel"),
    ".xlsm": (lambda r, d, n: _extract_xlsx(r, d), "Excel"),
    ".xls": (lambda r, d, n: _extract_xls(r, d), "Excel (oud)"),
    ".ods": (lambda r, d, n: _extract_via_soffice(r, d, ".ods", "xlsx", _extract_xlsx), "OpenDocument"),
    ".csv": (lambda r, d, n: _extract_csv(r, d), "CSV"),
    ".tsv": (lambda r, d, n: _extract_csv(r, d), "CSV"),
    ".txt": (lambda r, d, n: _extract_text(r, d), "Tekst"),
    ".md": (lambda r, d, n: _extract_text(r, d), "Tekst"),
    ".log": (lambda r, d, n: _extract_text(r, d), "Tekst"),
    ".json": (lambda r, d, n: _extract_text(r, d), "Tekst"),
    ".xml": (lambda r, d, n: _extract_text(r, d), "Tekst"),
    ".html": (lambda r, d, n: _extract_html(r, d), "HTML"),
    ".htm": (lambda r, d, n: _extract_html(r, d), "HTML"),
    ".mht": (lambda r, d, n: _extract_eml(r, d, n), "HTML"),
    ".eml": (lambda r, d, n: _extract_eml(r, d, n), "E-mail"),
    ".msg": (lambda r, d, n: _extract_msg(r, d, n), "E-mail"),
    ".zip": (lambda r, d, n: _extract_zip(r, d, n), "Zip"),
    ".png": (lambda r, d, n: _extract_image(r, d), "Afbeelding"),
    ".jpg": (lambda r, d, n: _extract_image(r, d), "Afbeelding"),
    ".jpeg": (lambda r, d, n: _extract_image(r, d), "Afbeelding"),
    ".webp": (lambda r, d, n: _extract_image(r, d), "Afbeelding"),
    ".gif": (lambda r, d, n: _extract_image(r, d), "Afbeelding"),
    ".bmp": (lambda r, d, n: _extract_image(r, d), "Afbeelding"),
    ".tif": (lambda r, d, n: _extract_image(r, d), "Afbeelding"),
    ".tiff": (lambda r, d, n: _extract_image(r, d), "Afbeelding"),
}

SUPPORTED_EXTENSIONS = sorted(ext.lstrip(".") for ext in _HANDLERS)


def _gok_type(raw: bytes) -> str:
    """Raad het type op basis van de inhoud als de extensie onbekend is."""
    if raw.startswith(b"%PDF"):
        return ".pdf"
    if raw.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                namen = zf.namelist()
            if any(n.startswith("word/") for n in namen):
                return ".docx"
            if any(n.startswith("ppt/") for n in namen):
                return ".pptx"
            if any(n.startswith("xl/") for n in namen):
                return ".xlsx"
            return ".zip"
        except zipfile.BadZipFile:
            return ""
    if raw.startswith(b"\xd0\xcf\x11\xe0"):
        return ".msg"
    if raw.startswith(b"{\\rtf"):
        return ".rtf"
    if raw[:4] in (b"\x89PNG",) or raw[:3] == b"\xff\xd8\xff" or raw[:4] == b"RIFF":
        return ".png"
    kop = raw[:2000].lower()
    if b"<html" in kop or b"<!doctype html" in kop:
        return ".html"
    if re.match(rb"^(from|received|return-path|subject|date|to):", raw[:200], re.IGNORECASE):
        return ".eml"
    try:
        raw[:4000].decode("utf-8")
        return ".txt"
    except UnicodeDecodeError:
        return ""


def extract_document(source, name: str = "", diepte: int = 0) -> DocumentResult:
    """Lees een bestand (bytes, Streamlit UploadedFile of pad) en geef een DocumentResult terug."""
    if not name:
        name = getattr(source, "name", "") or (str(source) if not isinstance(source, (bytes, bytearray)) else "bestand")
    name = Path(name).name
    result = DocumentResult(name=name)

    try:
        raw = _read_bytes(source)
    except Exception as e:  # noqa: BLE001
        result.error = f"Kon bestand niet openen: {e}"
        return result

    suffix = Path(name).suffix.lower()
    if suffix not in _HANDLERS:
        gok = _gok_type(raw)
        if gok:
            suffix = gok
    handler, kind = _HANDLERS.get(suffix, (None, ""))
    result.kind = kind or (Path(name).suffix.lstrip(".").upper() or "Onbekend")

    if handler is None:
        result.error = f"Bestandstype '{Path(name).suffix or 'onbekend'}' wordt niet ondersteund."
        return result

    try:
        handler(raw, result, diepte)
    except Exception as e:  # noqa: BLE001
        # Laatste redmiddel: via LibreOffice naar PDF
        converted = _convert_with_soffice(raw, suffix or ".bin", "pdf") if suffix not in (".pdf", ".zip", ".eml", ".msg") else None
        if converted:
            try:
                _extract_pdf(converted, result)
            except Exception:
                result.error = f"Kon bestand niet lezen: {e}"
                return result
        else:
            result.error = f"Kon bestand niet lezen: {e}"
            return result

    result.chars = len(result.text)
    if not result.text and not result.images and not result.children and not result.warning:
        result.warning = "Bestand is leeg of bevat geen leesbare tekst."
    return result


def combine_documents(docs: list, sectie: str = "Vergaderstukken") -> str:
    """Bundel de tekst van alle documenten en bijlagen met duidelijke koppen."""
    blocks = []
    teller = 0
    for top in docs:
        for d in top.alle():
            if not d.ok or not (d.text or d.images):
                continue
            teller += 1
            meta = d.kind
            eenheid = {"PowerPoint": "slides", "Excel": "werkbladen", "PDF": "pagina's", "Zip": "bestanden"}.get(d.kind.split(" ")[0])
            if d.pages and eenheid:
                meta += f", {d.pages} {eenheid}"
            soort = f"BIJLAGE (bij {d.parent})" if d.parent else "BESTAND"
            header = f"===== {sectie.upper()} | {soort} {teller}: {d.name} ({meta}) ====="
            body = d.text or ""
            if d.images:
                body += ("\n\n" if body else "") + "[" + str(len(d.images)) + " pagina's/afbeeldingen van dit bestand zijn als beeld meegestuurd: " + ", ".join(lbl for lbl, _, _ in d.images) + "]"
            blocks.append(f"{header}\n\n{body}\n\n===== EINDE {teller}: {d.name} =====")
    return "\n\n\n".join(blocks)


def verzamel_afbeeldingen(docs: list, maximum: int = 40) -> list:
    """Alle afbeeldingen (label, media_type, bytes) uit documenten en bijlagen, tot een maximum."""
    out = []
    for top in docs:
        for d in top.alle():
            for item in d.images:
                if len(out) >= maximum:
                    return out
                out.append(item)
    return out


def platte_lijst(docs: list) -> list:
    """Alle documenten inclusief bijlagen, plat."""
    out = []
    for top in docs:
        out.extend(top.alle())
    return out


# --- Backwards compatible helpers -------------------------------------------

def extract_text(uploaded_file) -> str:
    r = extract_document(uploaded_file)
    if r.error:
        raise RuntimeError(r.error)
    return combine_documents([r])


def extract_text_from_path(path: str) -> str:
    return extract_text(path)
