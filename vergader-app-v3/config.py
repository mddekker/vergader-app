"""
Instellingen van de vergader-app.

- MODEL / MAX_OUTPUT_TOKENS: welk Claude-model de analyse doet en hoe lang de briefing mag zijn.
- WAARSCHUW_TEKENS / MAX_TEKENS: grenzen voor de totale omvang van de aangeleverde stukken.
- VERGADER_TYPES: per overleg de rol van Martin, de context voor de analyse en waar hij op let.
"""

APP_VERSIE = "3.0"

MODEL = "claude-opus-4-7"
MAX_OUTPUT_TOKENS = 16000

# Omvang van de stukken (in tekens). Boven WAARSCHUW_TEKENS krijgt Martin een waarschuwing dat
# de analyse langer duurt; boven MAX_TEKENS wordt de analyse geblokkeerd.
WAARSCHUW_TEKENS = 500_000
MAX_TEKENS = 900_000

# Maximum aantal scans/afbeeldingen dat als beeld naar Claude gaat.
MAX_AFBEELDINGEN = 40


VERGADER_TYPES = {
    "RBT": {
        "label": "RBT",
        "rol": "deelnemer namens HumanCapitalCare (algemeen directeur HCC)",
        "is_voorzitter": False,
        "logo": "assets/logo_rbt.png",
        "context": """Je bereidt Martin voor als deelnemer namens HumanCapitalCare in het Regionaal Bestuurlijk Team (RBT).
Martin vertegenwoordigt de belangen van HumanCapitalCare. Zijn rol is bij te dragen vanuit het perspectief van HCC,
kansen en risico's voor HCC te signaleren, en namens HCC standpunten in te nemen.""",
        "vraag_focus": [
            "Wat zijn de gevolgen van dit agendapunt voor HumanCapitalCare?",
            "Welke informatie heeft Martin nodig om namens HCC een standpunt in te nemen?",
            "Zijn er belangen van HCC die beschermd of ingebracht moeten worden?",
        ],
    },
    "LMT": {
        "label": "LMT",
        "rol": "voorzitter",
        "is_voorzitter": True,
        "logo": "assets/logo_lmt.jpg",
        "context": """Je bereidt Martin voor als voorzitter van het LMT (Leidinggevenden Management Team).
Als voorzitter leidt Martin de vergadering: hij bewaakt de agenda, stuurt discussies, zorgt dat besluiten helder zijn
en dat acties worden belegd bij de juiste personen.""",
        "vraag_focus": [
            "Hoe kan Martin dit agendapunt efficiënt leiden?",
            "Welke beslissing moet er worden genomen en wie moet daarvoor iets aanleveren?",
            "Zijn er potentiële spanningen of discussiepunten waar Martin op moet anticiperen?",
        ],
    },
    "RvC iPractice": {
        "label": "RvC iPractice",
        "rol": "voorzitter van de Raad van Commissarissen van iPractice",
        "is_voorzitter": True,
        "logo": "assets/logo_ipractice.webp",
        "context": """Je bereidt Martin voor als voorzitter van de Raad van Commissarissen (RvC) van iPractice.
Vanuit zijn toezichthoudende rol let Martin op: strategie en koers, financiële gezondheid, governance en risicobeheer.
Als voorzitter RvC stelt hij kritische vragen aan het bestuur en zorgt hij dat de RvC zijn toezichthoudende taak goed uitvoert.""",
        "vraag_focus": [
            "Voldoet het bestuur aan zijn verantwoordingsplicht op dit punt?",
            "Zijn er risico's of rode vlaggen vanuit governance- of financieel perspectief?",
            "Welke kritische vragen moet Martin als voorzitter RvC stellen aan het bestuur?",
        ],
    },
    "RvC Sportbedrijf Deventer": {
        "label": "RvC Sportbedrijf Deventer",
        "rol": "voorzitter van de Raad van Commissarissen van Sportbedrijf Deventer",
        "is_voorzitter": True,
        "logo": "assets/logo_sportbedrijf.svg",
        "context": """Je bereidt Martin voor als voorzitter van de Raad van Commissarissen (RvC) van Sportbedrijf Deventer.
Vanuit zijn toezichthoudende rol let Martin op: strategie en koers, financiële gezondheid, governance en risicobeheer,
en de maatschappelijke functie van het sportbedrijf. Als voorzitter RvC stelt hij kritische vragen aan het bestuur.""",
        "vraag_focus": [
            "Voldoet het bestuur aan zijn verantwoordingsplicht op dit punt?",
            "Zijn er risico's of rode vlaggen vanuit governance- of financieel perspectief?",
            "Welke kritische vragen moet Martin als voorzitter RvC stellen aan het bestuur?",
        ],
    },
    "Stuurgroep DigiV": {
        "label": "Stuurgroep DigiV",
        "rol": "voorzitter van de stuurgroep DigiV (HumanTotalCare)",
        "is_voorzitter": True,
        "logo": "assets/logo_humantotalcare.png",
        "context": """Je bereidt Martin voor als voorzitter van de stuurgroep DigiV binnen HumanTotalCare.
DigiV is een zeer groot, complex en gevoelig project. Als voorzitter leidt Martin de stuurgroep: hij bewaakt
de voortgang op hoofdlijnen, stuurt scherp op budget en planning, zorgt dat besluitvorming helder en goed
voorbereid is, en ziet toe op risicobeheersing en tijdige escalatie. Gezien de gevoeligheid van het project
let hij extra op zorgvuldige communicatie en draagvlak bij de betrokken partijen.""",
        "vraag_focus": [
            "Ligt het project op schema en binnen budget, en waar wijkt het af van de vorige rapportage?",
            "Welke besluiten moet de stuurgroep nemen en zijn de opties en consequenties helder aangeleverd?",
            "Welke risico's bedreigen planning of budget en zijn de beheersmaatregelen concreet genoeg?",
            "Wat moet er geëscaleerd worden en wat kan terug naar de projectorganisatie?",
        ],
    },
    "Portfolioboard HCC": {
        "label": "Portfolioboard HCC",
        "rol": "voorzitter van de Portfolioboard van HumanCapitalCare",
        "is_voorzitter": True,
        "logo": "assets/logo_humantotalcare.png",
        "context": """Je bereidt Martin voor als voorzitter van de Portfolioboard van HumanCapitalCare (HCC).
De Portfolioboard stuurt op het geheel van projecten, initiatieven en veranderingen binnen HCC: welke initiatieven
starten, doorgaan, worden bijgestuurd of stoppen. Als voorzitter bewaakt Martin de samenhang met de strategie,
de prioritering, de beschikbare capaciteit en het budget, en zorgt hij dat besluiten over het portfolio helder
en onderbouwd worden genomen. Hij kijkt over projecten heen: wat levert het geheel op, waar zit overlap of
verdringing, en waar loopt de organisatie tegen haar veranderkracht aan.""",
        "vraag_focus": [
            "Past dit initiatief bij de strategie van HCC en wat is de bijdrage aan de doelen?",
            "Wat vraagt het aan capaciteit en budget, en wat gaat er dan niet of later?",
            "Welke portfoliobesluiten liggen voor (starten, doorgaan, bijsturen, stoppen) en is de onderbouwing voldoende?",
            "Waar zit overlap, afhankelijkheid of verdringing met andere lopende projecten?",
            "Ligt het portfolio als geheel op koers en waar wijkt het af van de vorige rapportage?",
        ],
    },
}
