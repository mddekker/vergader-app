"""
Kennisbank: wat de app over Martin, zijn organisaties, mensen en lopende dossiers weet.

De kennis staat in de Supabase-tabel 'kennis' (niet in de code, zodat niets persoonlijks in de
repository terechtkomt). Elke regel heeft een sleutel, een titel, een overleg ('alle' of de naam
van een overlegtype) en de inhoud (vrije tekst). Bij een analyse gaan de regels voor 'alle' plus
die voor het gekozen overleg mee als werkcontext.

De kennisbank is in de app te bewerken (tab Kennisbank).
"""

from datetime import datetime, timezone
from typing import Optional

import archief

TABEL = "kennis"
OVERLEG_ALLE = "alle"


def is_beschikbaar() -> bool:
    return archief.is_beschikbaar()


def _client():
    return archief._get_client()


def lijst() -> list:
    client = _client()
    if client is None:
        return []
    res = client.table(TABEL).select("*").order("volgorde").order("titel").execute()
    return res.data or []


def voor_overleg(vergader_type: str) -> list:
    """Kennisregels die bij een analyse meegaan: 'alle' plus het gekozen overleg."""
    return [r for r in lijst() if r.get("overleg") in (OVERLEG_ALLE, vergader_type) and (r.get("inhoud") or "").strip()]


def opslaan(sleutel: str, titel: str, overleg: str, inhoud: str, volgorde: int = 50) -> None:
    client = _client()
    if client is None:
        return
    rij = {
        "sleutel": sleutel,
        "titel": titel.strip() or sleutel,
        "overleg": overleg or OVERLEG_ALLE,
        "inhoud": inhoud,
        "volgorde": volgorde,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    client.table(TABEL).upsert(rij, on_conflict="sleutel").execute()


def verwijderen(sleutel: str) -> None:
    client = _client()
    if client is None:
        return
    client.table(TABEL).delete().eq("sleutel", sleutel).execute()


def als_tekst(regels: list) -> str:
    """Zet kennisregels om in één tekstblok voor de prompt."""
    delen = []
    for r in regels:
        kop = r.get("titel") or r.get("sleutel")
        bijgewerkt = (r.get("updated_at") or "")[:10]
        delen.append(f"## {kop}" + (f" (bijgewerkt {bijgewerkt})" if bijgewerkt else "") + "\n" + (r.get("inhoud") or "").strip())
    return "\n\n".join(delen)


def sleutel_van(titel: str) -> str:
    import re

    s = re.sub(r"[^a-z0-9]+", "-", titel.lower()).strip("-")
    return s or "onderwerp"
