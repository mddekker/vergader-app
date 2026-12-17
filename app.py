import base64
import hashlib
import html
import re
from datetime import date, datetime
from pathlib import Path

import streamlit as st

from config import VERGADER_TYPES, APP_VERSIE, WAARSCHUW_TEKENS, MAX_TEKENS, MAX_AFBEELDINGEN
from pdf_reader import extract_document, combine_documents, verzamel_afbeeldingen, platte_lijst, SUPPORTED_EXTENSIONS
from analyzer import analyseer_vergadering, stel_vervolgvraag, historie_tekst
from word_exporter import export_to_word_bytes
import archief
import kennis


# ---------------------------------------------------------------------------
# Pagina en stijl
# ---------------------------------------------------------------------------

st.set_page_config(page_title="Vergadervoorbereiding", page_icon="📋", layout="wide", initial_sidebar_state="collapsed")

STYLES = """
<style>
    #MainMenu, footer, header, .stDeployButton, [data-testid="stSidebarCollapsedControl"] { display: none !important; }
    [data-testid="stSidebar"] { display: none !important; }

    :root {
        --navy: #1F3864; --navy-2: #2E5496; --ink: #1F2937; --muted: #6B7280; --line: #E5E7EB; --soft: #F5F7FA;
        --red: #B42318; --red-soft: #FDECEA; --green: #2F6B3A; --orange: #B45309; --blue-soft: #EEF2FF;
    }
    .block-container { padding-top: 1.1rem !important; padding-bottom: 2.5rem !important; max-width: 1360px !important; }
    html, body, [data-testid="stAppViewContainer"] { color: var(--ink); -webkit-font-smoothing: antialiased; }

    /* Kopregel */
    .topbar { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 4px 0 12px 0; border-bottom: 1px solid var(--line); margin-bottom: 14px; }
    .topbar h1 { font-size: 21px; font-weight: 700; margin: 0; color: var(--navy); letter-spacing: -0.3px; line-height: 1.2; }
    .topbar .sub { font-size: 13px; color: var(--muted); margin: 2px 0 0 0; }
    .topbar .logo img { max-height: 40px; max-width: 170px; object-fit: contain; }

    /* Secties */
    .sec { font-size: 11.5px; font-weight: 700; letter-spacing: 1px; text-transform: uppercase; color: var(--navy); margin: 10px 0 4px 0; }
    .sec .opt { font-weight: 500; text-transform: none; letter-spacing: 0; color: var(--muted); margin-left: 6px; }
    .hint { font-size: 12.5px; color: var(--muted); margin: 0 0 6px 0; line-height: 1.4; }
    .rol { font-size: 13px; color: var(--muted); margin: -4px 0 8px 0; }
    .rol b { color: var(--ink); font-weight: 600; }

    /* Compacte widgets */
    [data-testid="stVerticalBlockBorderWrapper"] { border-color: var(--line) !important; border-radius: 10px !important; }
    [data-testid="stFileUploader"] section { padding: 10px 12px !important; background: var(--soft) !important; border: 1px dashed #C9D2DF !important; border-radius: 8px !important; }
    [data-testid="stFileUploader"] section:hover { border-color: var(--navy) !important; }
    [data-testid="stFileUploaderDropzoneInstructions"] small { display: none !important; }
    [data-testid="stFileUploaderDropzoneInstructions"] span { font-size: 12.5px !important; }
    [data-testid="stTextArea"] textarea { font-size: 13.5px !important; border-radius: 8px !important; }
    [data-testid="stExpander"] { border: 1px solid var(--line) !important; border-radius: 8px !important; }
    [data-testid="stExpander"] summary { font-size: 13.5px; font-weight: 600; color: var(--navy); padding: 8px 12px; }
    [data-testid="stExpander"] summary:hover { color: var(--navy-2); }
    .stTabs [data-baseweb="tab-list"] { gap: 4px; border-bottom: 1px solid var(--line); }
    .stTabs [data-baseweb="tab"] { height: 38px; padding: 0 14px; font-size: 14px; font-weight: 600; color: var(--muted); }
    .stTabs [aria-selected="true"] { color: var(--navy) !important; }
    .stTabs [data-baseweb="tab-highlight"] { background-color: var(--navy) !important; }

    .stButton > button[kind="primary"] { background: var(--navy) !important; border: none !important; border-radius: 8px !important; font-weight: 600 !important; padding: 10px 18px !important; }
    .stButton > button[kind="primary"]:hover { background: var(--navy-2) !important; }
    .stButton > button[kind="primary"]:disabled { background: #C9D2DF !important; color: white !important; }
    .stButton > button:not([kind="primary"]), .stDownloadButton > button { border: 1px solid #C9D2DF !important; border-radius: 8px !important; color: var(--navy) !important; font-weight: 600 !important; background: white !important; }
    .stButton > button:not([kind="primary"]):hover, .stDownloadButton > button:hover { border-color: var(--navy) !important; background: var(--soft) !important; }

    /* Bestandenlijst */
    .files { border: 1px solid var(--line); border-radius: 8px; overflow: hidden; margin: 6px 0 4px 0; font-size: 12.5px; }
    .files .row { display: flex; justify-content: space-between; gap: 10px; padding: 6px 10px; border-top: 1px solid var(--line); align-items: baseline; }
    .files .row:first-child { border-top: none; }
    .files .row.child { padding-left: 24px; background: #FAFBFC; }
    .files .name { font-weight: 500; overflow-wrap: anywhere; }
    .files .name.child::before { content: "↳ "; color: var(--muted); }
    .files .meta { color: var(--muted); white-space: nowrap; font-size: 11.5px; }
    .files .warn { display: block; color: var(--orange); font-size: 11.5px; font-weight: 400; }
    .files .err { display: block; color: var(--red); font-size: 11.5px; font-weight: 400; }
    .files .total { background: var(--soft); color: var(--muted); font-size: 11.5px; padding: 5px 10px; border-top: 1px solid var(--line); }

    /* Briefing */
    .block-container .stMarkdown h2 { font-size: 18px; font-weight: 700; color: var(--navy); margin: 24px 0 8px 0; padding-top: 14px; border-top: 1px solid var(--line); }
    .block-container .stMarkdown > div > h2:first-child, .block-container .stMarkdown h2:first-child { border-top: none; padding-top: 2px; margin-top: 4px; }
    .block-container .stMarkdown h3 { font-size: 15.5px; font-weight: 700; color: var(--navy-2); margin: 20px 0 4px 0; }
    .block-container .stMarkdown p, .block-container .stMarkdown li { font-size: 14.5px; line-height: 1.6; }
    .block-container .stMarkdown blockquote { border-left: 3px solid var(--navy-2); background: var(--blue-soft); padding: 8px 14px; border-radius: 0 8px 8px 0; margin: 6px 0 10px 0; color: #1E1B4B; }
    .block-container .stMarkdown blockquote p { font-style: italic; margin: 0; }
    .badge { display: inline-block; font-size: 10.5px; font-weight: 700; letter-spacing: 0.8px; text-transform: uppercase; padding: 2px 8px; border-radius: 999px; margin: 2px 0 2px 0; }
    .badge-besluit { background: var(--red-soft); color: var(--red); }
    .badge-bespreking { background: var(--blue-soft); color: var(--navy-2); }
    .badge-informatie { background: #EAF4EA; color: var(--green); }
    .badge-kennisname { background: var(--soft); color: var(--muted); }
    .bron { font-size: 12px; color: var(--muted); font-style: italic; margin: 0 0 6px 0; }
    .besluit { background: var(--red-soft); border-left: 4px solid var(--red); padding: 8px 12px; border-radius: 0 8px 8px 0; margin: 6px 0 8px 0; font-size: 14px; line-height: 1.5; }
    .besluit b { color: var(--red); letter-spacing: 0.5px; margin-right: 6px; }
    .onzeker { color: var(--orange); font-style: italic; }
    .meta-line { font-size: 12.5px; color: var(--muted); margin: 0 0 8px 0; }

    .empty { border: 1px dashed #C9D2DF; border-radius: 10px; padding: 48px 24px; text-align: center; color: var(--muted); background: var(--soft); }
    .empty .t { font-size: 16px; font-weight: 600; color: var(--navy); margin-bottom: 4px; }
    .empty .s { font-size: 13.5px; max-width: 380px; margin: 0 auto; line-height: 1.5; }

    .vraag { background: var(--soft); border-radius: 8px; padding: 8px 12px; margin: 10px 0 4px 0; font-size: 14px; font-weight: 600; color: var(--navy); }
    .arch { font-size: 14px; padding: 4px 0; line-height: 1.4; }
    .arch b { color: var(--navy); }
    .arch .meta { display: block; font-size: 12px; color: var(--muted); }
    .footer { text-align: center; color: var(--muted); font-size: 11.5px; margin-top: 36px; padding-top: 12px; border-top: 1px solid var(--line); }

    @media (max-width: 640px) {
        .topbar h1 { font-size: 19px; }
        .topbar .logo img { max-height: 30px; max-width: 110px; }
    }
</style>
"""
st.markdown(STYLES, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Hulpfuncties
# ---------------------------------------------------------------------------

def logo_as_data_uri(path: str) -> str:
    try:
        p = Path(path)
        if not p.exists():
            return ""
        mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "svg": "image/svg+xml"}.get(p.suffix.lower().lstrip("."), "image/png")
        return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"
    except Exception:
        return ""


def key_uit_secrets() -> str:
    try:
        if "ANTHROPIC_API_KEY" in st.secrets:
            return str(st.secrets["ANTHROPIC_API_KEY"]).strip()
    except Exception:
        pass
    return ""


def load_api_key() -> str:
    return key_uit_secrets() or st.session_state.get("api_key_invoer", "").strip()


@st.cache_data(show_spinner=False, max_entries=64)
def _lees_bestand(data: bytes, naam: str, _hash: str):
    return extract_document(data, name=naam)


def lees_bestanden(files) -> list:
    docs = []
    for f in files or []:
        data = f.getvalue()
        docs.append(_lees_bestand(data, f.name, hashlib.sha1(data).hexdigest()))
    return docs


def toon_bestanden(docs: list):
    if not docs:
        return
    rows, totaal, afb = [], 0, 0
    for top in docs:
        for d in top.alle():
            meta = d.kind
            eenheid = {"PDF": "pag.", "PowerPoint": "slides", "Excel": "werkbl.", "Zip": "best."}.get(d.kind.split(" ")[0])
            if d.pages and eenheid:
                meta += f" · {d.pages} {eenheid}"
            if d.chars:
                meta += f" · {d.chars // 1000}k tekens" if d.chars >= 1000 else " · <1k tekens"
            if d.images:
                meta += f" · {len(d.images)} beeld"
            totaal += d.chars
            afb += len(d.images)
            extra = ""
            if d.error:
                extra = f'<span class="err">{html.escape(d.error)}</span>'
            elif d.warning:
                extra = f'<span class="warn">{html.escape(d.warning)}</span>'
            cls = " child" if d.parent else ""
            rows.append(f'<div class="row{cls}"><div class="name{cls}">{html.escape(d.name)}{extra}</div><div class="meta">{html.escape(meta)}</div></div>')
    tot = f"{len(docs)} bestand(en) · " + (f"{totaal // 1000}k" if totaal >= 1000 else "<1k") + " tekens leesbaar" + (f" · {afb} pagina's/afbeeldingen als beeld" if afb else "")
    st.markdown(f'<div class="files">{"".join(rows)}<div class="total">{html.escape(tot)}</div></div>', unsafe_allow_html=True)


def verfraai(md: str) -> str:
    """Markdown-briefing met nette accenten (badges, bron, besluitblok, onzekerheden)."""
    out = []
    for line in md.splitlines():
        s = line.strip()
        m = re.match(r"^\**Type:?\**\s*:?\s*(.+)$", s, flags=re.IGNORECASE)
        if m and len(s) < 60:
            waarde = m.group(1).strip("* ").strip()
            key = waarde.lower()
            cls = "badge-kennisname"
            if "besluit" in key:
                cls = "badge-besluit"
            elif "bespreking" in key or "discussie" in key:
                cls = "badge-bespreking"
            elif "informatie" in key:
                cls = "badge-informatie"
            out.extend(["", f'<span class="badge {cls}">{html.escape(waarde)}</span>', ""])
            continue
        m = re.match(r"^\**Bron:?\**\s*:?\s*(.+)$", s, flags=re.IGNORECASE)
        if m:
            out.extend(["", f'<div class="bron">Bron: {html.escape(m.group(1).strip("* "))}</div>', ""])
            continue
        m = re.match(r"^[\W_]*\**BESLUIT VEREIST\**[\W_]*:?\s*(.*)$", s, flags=re.IGNORECASE)
        if m:
            out.extend(["", f'<div class="besluit"><b>BESLUIT VEREIST</b>{html.escape(m.group(1))}</div>', ""])
            continue
        line = re.sub(r"\[(Niet geverifieerd|Afleiding|Schatting|Speculatie|Aanname)([^\]]*)\]", r'<span class="onzeker">[\1\2]</span>', line)
        out.append(line)
    return "\n".join(out)


def bestandsnaam(vt: str, datum_iso: str, ext: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", vt.lower()).strip("_")
    return f"vergadervoorbereiding_{slug}_{datum_iso or datetime.now().strftime('%Y-%m-%d')}.{ext}"


def datum_tekst(d) -> str:
    if not d:
        return ""
    maanden = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober", "november", "december"]
    return f"{d.day} {maanden[d.month - 1]} {d.year}"


def reset_resultaat():
    for k in ("resultaat", "vervolg", "docx_bytes", "archief_id", "agenda_tekst", "notulen_tekst", "rbt_tekst", "afbeeldingen", "kennis_tekst", "historie_tekst"):
        st.session_state.pop(k, None)


@st.cache_data(show_spinner=False, ttl=60)
def laad_archief(zoek: str = "") -> list:
    return archief.zoeken(zoek) if zoek else archief.lijst()


@st.cache_data(show_spinner=False, ttl=60)
def laad_kennis() -> list:
    return kennis.lijst()


def fout_melding(e: Exception) -> str:
    fout = str(e)
    f = fout.lower()
    if "authentication" in f or "api key" in f or "401" in fout:
        return "De API key wordt niet geaccepteerd. Controleer de key (tab Instellingen)."
    if "overloaded" in f or "529" in fout:
        return "Claude is op dit moment overbelast. Probeer het over een minuut opnieuw."
    if "rate" in f and "limit" in f:
        return "Te veel verzoeken in korte tijd. Wacht even en probeer opnieuw."
    if "too many" in f and "image" in f:
        return "Te veel afbeeldingen in de stukken. Laat enkele scans of foto's weg."
    return f"Fout bij analyse: {fout}"


# ---------------------------------------------------------------------------
# Kopregel
# ---------------------------------------------------------------------------

api_key = load_api_key()
current_type = st.session_state.get("vergader_select", list(VERGADER_TYPES.keys())[0])
logo_uri = logo_as_data_uri(VERGADER_TYPES[current_type].get("logo", ""))
logo_html = f'<div class="logo"><img src="{logo_uri}" alt="logo"></div>' if logo_uri else ""
st.markdown(
    f'<div class="topbar"><div><h1>Vergadervoorbereiding</h1><p class="sub">Briefing per agendapunt, afgestemd op jouw rol en wat er speelt.</p></div>{logo_html}</div>',
    unsafe_allow_html=True,
)

col_in, col_out = st.columns([5, 8], gap="large")

# ---------------------------------------------------------------------------
# Links: invoer
# ---------------------------------------------------------------------------

with col_in:
    with st.container(border=True):
        c1, c2 = st.columns([3, 2])
        with c1:
            st.markdown('<div class="sec">Vergadering</div>', unsafe_allow_html=True)
            vergader_type = st.selectbox("Vergadertype", options=list(VERGADER_TYPES.keys()), format_func=lambda x: VERGADER_TYPES[x]["label"], label_visibility="collapsed", key="vergader_select")
        with c2:
            st.markdown('<div class="sec">Datum</div>', unsafe_allow_html=True)
            vergaderdatum = st.date_input("Datum", value=date.today(), format="DD-MM-YYYY", key="datum_input", label_visibility="collapsed")
        st.markdown(f'<div class="rol"><b>Jouw rol:</b> {html.escape(VERGADER_TYPES[vergader_type]["rol"])}</div>', unsafe_allow_html=True)

        st.markdown('<div class="sec">Stukken</div>', unsafe_allow_html=True)
        st.markdown('<div class="hint">Agenda, stukken, e-mails met bijlagen, zip, scans of foto\'s. Bijlagen van e-mails worden automatisch uitgelezen.</div>', unsafe_allow_html=True)
        agenda_files = st.file_uploader("Vergaderstukken", type=SUPPORTED_EXTENSIONS, accept_multiple_files=True, label_visibility="collapsed", key="agenda_files")
        agenda_docs = lees_bestanden(agenda_files)
        toon_bestanden(agenda_docs)

        with st.expander("Vorige notulen (optioneel)"):
            st.markdown('<div class="hint">De briefing checkt dan of openstaande acties uit de vorige vergadering terugkomen.</div>', unsafe_allow_html=True)
            notulen_files = st.file_uploader("Vorige notulen", type=SUPPORTED_EXTENSIONS, accept_multiple_files=True, key="notulen_files", label_visibility="collapsed")
            notulen_docs = lees_bestanden(notulen_files)
            toon_bestanden(notulen_docs)

        rbt_docs = []
        if vergader_type == "LMT":
            with st.expander("RBT-stukken voor je mededeling (optioneel)"):
                st.markdown('<div class="hint">De briefing begint dan met een spreektekst voor je RBT-mededeling.</div>', unsafe_allow_html=True)
                rbt_files = st.file_uploader("RBT-stukken", type=SUPPORTED_EXTENSIONS, accept_multiple_files=True, key="rbt_files", label_visibility="collapsed")
                rbt_docs = lees_bestanden(rbt_files)
                toon_bestanden(rbt_docs)

        st.markdown('<div class="sec">Jouw opmerkingen<span class="opt">optioneel</span></div>', unsafe_allow_html=True)
        opmerkingen = st.text_area("Opmerkingen", placeholder="Bijv. 'Even aandacht voor het budget Q3' of 'Mededeling: nieuwe stafarts start 1 januari'", height=80, key="opmerkingen", label_visibility="collapsed")

        kennis_aan = st.toggle("Werkcontext en eerdere briefings meenemen", value=True, key="kennis_aan", help="Wat de app over jou, je organisaties en lopende dossiers weet (tab Kennisbank), plus de kern van je laatste briefings voor dit overleg.")

        # Omvang en knop
        alle_docs = platte_lijst(agenda_docs)
        leesbare_docs = [d for d in alle_docs if d.ok and (d.text or d.images)]
        totaal_tekens = sum(d.chars for d in alle_docs + platte_lijst(notulen_docs) + platte_lijst(rbt_docs) if d.ok)
        n_afb = sum(len(d.images) for d in alle_docs + platte_lijst(notulen_docs) + platte_lijst(rbt_docs) if d.ok)
        te_groot = totaal_tekens > MAX_TEKENS

        analyseer_btn = st.button("Maak briefing", type="primary", disabled=not leesbare_docs or not api_key or te_groot, use_container_width=True)

        if not api_key:
            st.warning("Geen API key gevonden. Vul die in bij Instellingen.")
        elif agenda_files and not leesbare_docs:
            st.error("Geen van de bestanden bevat leesbare inhoud.")
        elif te_groot:
            st.error(f"De stukken zijn te omvangrijk ({totaal_tekens // 1000}k tekens). Splits de bundel of laat bijlagen weg.")
        elif totaal_tekens > WAARSCHUW_TEKENS:
            st.warning(f"Grote bundel ({totaal_tekens // 1000}k tekens). De analyse kan enkele minuten duren.")
        if n_afb > MAX_AFBEELDINGEN:
            st.warning(f"{n_afb} pagina's/afbeeldingen als beeld; alleen de eerste {MAX_AFBEELDINGEN} gaan mee.")


# ---------------------------------------------------------------------------
# Rechts: briefing, archief, kennisbank, instellingen
# ---------------------------------------------------------------------------

with col_out:
    tab_briefing, tab_archief, tab_kennis, tab_instellingen = st.tabs(["Briefing", "Archief", "Kennisbank", "Instellingen"])

    # ---------------------------------------------------------------- Briefing
    with tab_briefing:
        if analyseer_btn and leesbare_docs and api_key and not te_groot:
            reset_resultaat()
            agenda_tekst = combine_documents(agenda_docs, "Vergaderstukken")
            notulen_tekst = combine_documents(notulen_docs, "Vorige notulen")
            rbt_tekst = combine_documents(rbt_docs, "RBT-stukken")
            afbeeldingen = verzamel_afbeeldingen(agenda_docs + notulen_docs + rbt_docs, maximum=MAX_AFBEELDINGEN)
            datum_str = datum_tekst(vergaderdatum)

            kennis_tekst, hist_tekst = "", ""
            if kennis_aan and archief.is_beschikbaar():
                try:
                    kennis_tekst = kennis.als_tekst(kennis.voor_overleg(vergader_type))
                    hist_tekst = historie_tekst(archief.recente(vergader_type, n=3))
                except Exception as e:  # noqa: BLE001
                    st.warning(f"Werkcontext kon niet worden geladen, de briefing gaat zonder: {e}")

            st.session_state.update(
                {
                    "agenda_tekst": agenda_tekst, "notulen_tekst": notulen_tekst, "rbt_tekst": rbt_tekst,
                    "afbeeldingen": afbeeldingen, "kennis_tekst": kennis_tekst, "historie_tekst": hist_tekst,
                    "vergader_type": vergader_type, "briefing_datum": datum_str,
                    "briefing_datum_iso": vergaderdatum.isoformat() if vergaderdatum else "", "vervolg": [],
                }
            )

            st.markdown(f'<div class="meta-line">Briefing {html.escape(vergader_type)} · {html.escape(datum_str)} · wordt geschreven, dit duurt één tot enkele minuten.</div>', unsafe_allow_html=True)
            klaar = False
            try:
                with st.container(border=True):
                    resultaat = st.write_stream(
                        analyseer_vergadering(
                            api_key=api_key, vergader_type=vergader_type, agenda_tekst=agenda_tekst,
                            notulen_tekst=notulen_tekst, rbt_tekst=rbt_tekst, opmerkingen=opmerkingen,
                            vergaderdatum=datum_str, kennis_tekst=kennis_tekst, historie_tekst=hist_tekst,
                            afbeeldingen=afbeeldingen,
                        )
                    )
                st.session_state["resultaat"] = resultaat if isinstance(resultaat, str) else "".join(map(str, resultaat))
                if archief.is_beschikbaar():
                    try:
                        st.session_state["archief_id"] = archief.opslaan(
                            vergader_type=vergader_type, vergaderdatum_iso=st.session_state.get("briefing_datum_iso", ""),
                            briefing=st.session_state["resultaat"], bestanden=[d.name for d in leesbare_docs],
                            titel=f"{vergader_type} {datum_str}".strip(),
                        )
                        laad_archief.clear()
                    except Exception as e:  # noqa: BLE001
                        st.warning(f"Briefing is gemaakt, maar opslaan in het archief lukte niet: {e}")
                klaar = True
            except Exception as e:  # noqa: BLE001
                st.error(fout_melding(e))
            if klaar:
                st.rerun()

        elif "resultaat" in st.session_state:
            resultaat = st.session_state["resultaat"]
            vt = st.session_state.get("vergader_type", vergader_type)
            datum_str = st.session_state.get("briefing_datum", "")
            datum_iso = st.session_state.get("briefing_datum_iso", "")

            if "docx_bytes" not in st.session_state:
                try:
                    st.session_state["docx_bytes"] = export_to_word_bytes(resultaat, vt, vergaderdatum=datum_str)
                except Exception as e:  # noqa: BLE001
                    st.session_state["docx_bytes"] = None
                    st.warning(f"Word-export mislukt: {e}")

            k1, k2, k3, k4 = st.columns([5, 2, 2, 2])
            with k1:
                extra = []
                if st.session_state.get("kennis_tekst"):
                    extra.append("met werkcontext")
                if st.session_state.get("historie_tekst"):
                    extra.append("met eerdere briefings")
                st.markdown(f'<div class="meta-line"><b>{html.escape(vt)}</b> · {html.escape(datum_str)}' + (" · " + ", ".join(extra) if extra else "") + "</div>", unsafe_allow_html=True)
            with k2:
                if st.session_state.get("docx_bytes"):
                    st.download_button("Word", data=st.session_state["docx_bytes"], file_name=bestandsnaam(vt, datum_iso, "docx"), mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", use_container_width=True)
            with k3:
                st.download_button("Tekst", data=resultaat, file_name=bestandsnaam(vt, datum_iso, "md"), mime="text/markdown", use_container_width=True)
            with k4:
                if st.button("Nieuw", use_container_width=True, help="Resultaat wissen"):
                    reset_resultaat()
                    st.rerun()

            with st.container(border=True):
                st.markdown(verfraai(resultaat), unsafe_allow_html=True)

            st.markdown('<div class="sec" style="margin-top:18px">Vervolgvraag</div>', unsafe_allow_html=True)
            if not st.session_state.get("agenda_tekst"):
                st.caption("Deze briefing komt uit het archief. Vervolgvragen gaan dan over de briefing zelf; de originele stukken zijn niet meer beschikbaar.")
            else:
                st.markdown('<div class="hint">Vraag door op de stukken of de briefing, of vraag om een scherpere spreektekst, een mail of een notitie.</div>', unsafe_allow_html=True)

            for beurt in st.session_state.get("vervolg", []):
                st.markdown(f'<div class="vraag">{html.escape(beurt["vraag"])}</div>', unsafe_allow_html=True)
                with st.container(border=True):
                    st.markdown(verfraai(beurt["antwoord"]), unsafe_allow_html=True)

            with st.form("vervolg_form", clear_on_submit=True):
                fc1, fc2 = st.columns([6, 1])
                vraag = fc1.text_input("Vervolgvraag", placeholder="Typ je vraag en druk op Enter", label_visibility="collapsed")
                verstuur = fc2.form_submit_button("Stel", use_container_width=True)

            if verstuur and vraag.strip():
                geschiedenis = []
                for beurt in st.session_state.get("vervolg", []):
                    geschiedenis.append({"role": "user", "content": beurt["vraag"]})
                    geschiedenis.append({"role": "assistant", "content": beurt["antwoord"]})
                st.markdown(f'<div class="vraag">{html.escape(vraag)}</div>', unsafe_allow_html=True)
                beantwoord = False
                try:
                    with st.container(border=True):
                        antwoord = st.write_stream(
                            stel_vervolgvraag(
                                api_key=api_key, agenda_tekst=st.session_state.get("agenda_tekst", ""), briefing=resultaat,
                                geschiedenis=geschiedenis, vraag=vraag.strip(),
                                notulen_tekst=st.session_state.get("notulen_tekst", ""), rbt_tekst=st.session_state.get("rbt_tekst", ""),
                                kennis_tekst=st.session_state.get("kennis_tekst", ""), historie_tekst=st.session_state.get("historie_tekst", ""),
                                afbeeldingen=st.session_state.get("afbeeldingen", []),
                            )
                        )
                    antwoord = antwoord if isinstance(antwoord, str) else "".join(map(str, antwoord))
                    st.session_state.setdefault("vervolg", []).append({"vraag": vraag.strip(), "antwoord": antwoord})
                    if st.session_state.get("archief_id"):
                        try:
                            archief.update_vervolg(st.session_state["archief_id"], st.session_state["vervolg"])
                        except Exception:  # noqa: BLE001
                            pass
                    beantwoord = True
                except Exception as e:  # noqa: BLE001
                    st.error(fout_melding(e))
                if beantwoord:
                    st.rerun()
        else:
            st.markdown(
                '<div class="empty"><div class="t">Klaar voor je briefing</div><div class="s">Kies de vergadering, upload de stukken en klik op Maak briefing. Daarna kun je downloaden als Word en vervolgvragen stellen.</div></div>',
                unsafe_allow_html=True,
            )

    # ---------------------------------------------------------------- Archief
    with tab_archief:
        if archief.is_beschikbaar():
            zoek = st.text_input("Zoeken in archief", placeholder="Zoek op overleg, datum of tekst", label_visibility="collapsed", key="archief_zoek")
            try:
                items = laad_archief(zoek.strip())
            except Exception as e:  # noqa: BLE001
                items = []
                st.warning(f"Archief kon niet worden geladen: {e}")
            if not items:
                st.caption("Nog geen opgeslagen briefingen." if not zoek else "Niets gevonden.")
            for item in items:
                c1, c2, c3 = st.columns([7, 2, 2])
                aangemaakt = (item.get("created_at") or "")[:16].replace("T", " ")
                datum = item.get("vergaderdatum") or ""
                if datum:
                    try:
                        datum = datetime.fromisoformat(datum).strftime("%d-%m-%Y")
                    except ValueError:
                        pass
                bestanden = item.get("bestanden") or []
                c1.markdown(
                    f'<div class="arch"><b>{html.escape(item.get("vergader_type", ""))}</b> · {html.escape(datum)}'
                    f'<span class="meta">gemaakt {html.escape(aangemaakt)}' + (f' · {len(bestanden)} bestand(en): {html.escape(", ".join(bestanden)[:120])}' if bestanden else "") + "</span></div>",
                    unsafe_allow_html=True,
                )
                if c2.button("Openen", key=f"open_{item['id']}", use_container_width=True):
                    rij = archief.ophalen(item["id"])
                    if rij:
                        reset_resultaat()
                        d_iso = rij.get("vergaderdatum") or ""
                        try:
                            d_str = datum_tekst(datetime.fromisoformat(d_iso).date()) if d_iso else ""
                        except ValueError:
                            d_str = d_iso
                        st.session_state.update({"resultaat": rij["briefing"], "vergader_type": rij["vergader_type"], "briefing_datum": d_str, "briefing_datum_iso": d_iso, "vervolg": rij.get("vervolg") or [], "archief_id": rij["id"]})
                        st.rerun()
                if c3.button("Verwijder", key=f"del_{item['id']}", use_container_width=True):
                    try:
                        archief.verwijderen(item["id"])
                        laad_archief.clear()
                        if st.session_state.get("archief_id") == item["id"]:
                            reset_resultaat()
                        st.rerun()
                    except Exception as e:  # noqa: BLE001
                        st.error(f"Verwijderen mislukt: {e}")
        else:
            st.caption("Archief niet ingesteld: " + archief.config_fout() + " Zie Instellingen.")

    # ---------------------------------------------------------------- Kennisbank
    with tab_kennis:
        st.markdown('<div class="hint">Wat de app over jou, je organisaties, de mensen en de lopende dossiers weet. Dit gaat als werkcontext mee bij elke briefing (regels voor "alle" plus die voor het gekozen overleg). Houd het actueel: werk een dossier bij als er iets verandert, of voeg een onderwerp toe.</div>', unsafe_allow_html=True)
        if not kennis.is_beschikbaar():
            st.caption("Kennisbank niet beschikbaar: " + archief.config_fout())
        else:
            try:
                regels = laad_kennis()
            except Exception as e:  # noqa: BLE001
                regels = []
                st.warning(f"Kennisbank kon niet worden geladen: {e}")
            overleg_opties = [kennis.OVERLEG_ALLE] + list(VERGADER_TYPES.keys())
            for r in regels:
                label = r.get("titel") or r["sleutel"]
                scope = r.get("overleg") or kennis.OVERLEG_ALLE
                with st.expander(f"{label}  ·  {'alle overleggen' if scope == kennis.OVERLEG_ALLE else scope}"):
                    with st.form(f"kennis_{r['sleutel']}"):
                        titel = st.text_input("Titel", value=label, key=f"kt_{r['sleutel']}")
                        overleg = st.selectbox("Geldt voor", overleg_opties, index=overleg_opties.index(scope) if scope in overleg_opties else 0, format_func=lambda x: "Alle overleggen" if x == kennis.OVERLEG_ALLE else x, key=f"ko_{r['sleutel']}")
                        inhoud = st.text_area("Inhoud", value=r.get("inhoud") or "", height=260, key=f"ki_{r['sleutel']}")
                        b1, b2, _ = st.columns([2, 2, 5])
                        if b1.form_submit_button("Opslaan", type="primary", use_container_width=True):
                            try:
                                kennis.opslaan(r["sleutel"], titel, overleg, inhoud, int(r.get("volgorde") or 50))
                                laad_kennis.clear()
                                st.rerun()
                            except Exception as e:  # noqa: BLE001
                                st.error(f"Opslaan mislukt: {e}")
                        if b2.form_submit_button("Verwijderen", use_container_width=True):
                            try:
                                kennis.verwijderen(r["sleutel"])
                                laad_kennis.clear()
                                st.rerun()
                            except Exception as e:  # noqa: BLE001
                                st.error(f"Verwijderen mislukt: {e}")
                    bijgewerkt = (r.get("updated_at") or "")[:10]
                    if bijgewerkt:
                        st.caption(f"Laatst bijgewerkt {bijgewerkt}")

            with st.expander("Nieuw onderwerp toevoegen"):
                with st.form("kennis_nieuw", clear_on_submit=True):
                    n_titel = st.text_input("Titel", placeholder="Bijv. Klant X, Project Y, Nieuwe collega Z")
                    n_overleg = st.selectbox("Geldt voor", overleg_opties, format_func=lambda x: "Alle overleggen" if x == kennis.OVERLEG_ALLE else x)
                    n_inhoud = st.text_area("Inhoud", height=160, placeholder="Feiten, afspraken, standpunten, wie wat doet. Korte zinnen, geen gevoelige persoonsgegevens.")
                    if st.form_submit_button("Toevoegen", type="primary"):
                        if n_titel.strip() and n_inhoud.strip():
                            try:
                                kennis.opslaan(kennis.sleutel_van(n_titel), n_titel, n_overleg, n_inhoud, 60)
                                laad_kennis.clear()
                                st.rerun()
                            except Exception as e:  # noqa: BLE001
                                st.error(f"Toevoegen mislukt: {e}")
                        else:
                            st.warning("Vul een titel en inhoud in.")

    # ---------------------------------------------------------------- Instellingen
    with tab_instellingen:
        st.markdown('<div class="sec">Claude</div>', unsafe_allow_html=True)
        if key_uit_secrets():
            st.caption("API key komt uit de secrets van de app.")
        else:
            st.text_input("Anthropic API key", type="password", key="api_key_invoer", help="Alleen voor deze sessie. Zet de key bij voorkeur in de Streamlit-secrets.")
        st.markdown('<div class="sec">Archief en kennisbank</div>', unsafe_allow_html=True)
        if archief.is_beschikbaar():
            st.caption("Verbonden met Supabase. Briefings en kennisbank worden daar opgeslagen.")
        else:
            st.caption("Niet verbonden: " + archief.config_fout() + " Zet SUPABASE_URL en SUPABASE_KEY in de secrets.")
        st.markdown('<div class="sec">Ondersteunde bestanden</div>', unsafe_allow_html=True)
        st.caption(", ".join(SUPPORTED_EXTENSIONS) + ". E-mails (.eml, .msg) en zip-bestanden worden uitgepakt, bijlagen worden gelezen. Scans en afbeeldingen gaan als beeld mee.")
        st.caption(f"Vergadervoorbereiding v{APP_VERSIE}")


st.markdown(f'<div class="footer">Vergadervoorbereiding v{APP_VERSIE} · Martin Dekker · {datetime.now().year}</div>', unsafe_allow_html=True)
