"""
HVAC Ops prototype: turn a technician's spoken report (transcript) into a
structured work order ("werkbon") plus a customer update message.

Usage:
    python werkbon.py samples/01_onderhoud.txt
    python werkbon.py samples/*.txt --csv werkbonnen.csv

With ANTHROPIC_API_KEY set, extraction uses Claude.
Without it, a simple rule-based fallback runs so the demo always works offline.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

MODEL = os.environ.get("HVAC_OPS_MODEL", "claude-sonnet-5-5")

SCHEMA = {
    "klant_naam": "string of null",
    "adres": "string of null",
    "type_interventie": "onderhoud | herstelling | installatie | diagnose",
    "toestel": "merk en type, of null",
    "uitgevoerd_werk": "korte samenvatting in 1 tot 3 zinnen",
    "onderdelen": [{"naam": "string", "aantal": "getal"}],
    "werkuren": "getal of null",
    "vervolg_nodig": "true of false",
    "vervolg_omschrijving": "string of null",
    "urgentie": "laag | normaal | hoog",
    "ontbrekende_info": ["velden die de technieker niet vermeldde"],
}

SYSTEM_PROMPT = f"""Je zet het ingesproken verslag van een HVAC-technieker om in een werkbon.
Antwoord uitsluitend met geldige JSON volgens dit schema:
{json.dumps(SCHEMA, ensure_ascii=False, indent=2)}

Regels:
- Verzin niets. Wat niet gezegd is, wordt null en komt in "ontbrekende_info".
- Vlaamse spreektaal en dialect normaliseren naar standaard Nederlands.
- Werkuren als decimaal getal (anderhalf uur = 1.5).
"""


# ---------------------------------------------------------------- extraction

def extract_with_claude(transcript: str) -> dict:
    import anthropic  # imported lazily so the fallback works without the SDK

    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": transcript}],
    )
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError("Model gaf geen JSON terug")
    return json.loads(match.group(0))


WORD_NUMBERS = {"een": 1, "één": 1, "twee": 2, "drie": 3, "vier": 4, "vijf": 5}


def extract_fallback(transcript: str) -> dict:
    """Very small rule-based extractor. Only for offline demos."""
    t = transcript.lower()

    def find(pattern: str, flags: int = re.I) -> str | None:
        m = re.search(pattern, transcript, flags)
        return m.group(1).strip(" .,") if m else None

    sentences = [x.strip() for x in re.split(r"[.!?]", transcript) if x.strip()]
    work_verbs = ("gereinigd", "vervangen", "gedaan", "gezet", "geplaatst", "bijgevuld",
                  "gecontroleerd", "hersteld", "gestoken", "gezocht", "afgesteld")
    work = [x for x in sentences if any(v in x.lower() for v in work_verbs)]
    summary = ". ".join(work[:2]) + "." if work else (sentences[0] + "." if sentences else "")

    if "onderhoud" in t:
        kind = "onderhoud"
    elif any(w in t for w in ("geplaatst", "installatie", "geïnstalleerd")):
        kind = "installatie"
    elif any(w in t for w in ("vervangen", "hersteld", "kapot", "lek")):
        kind = "herstelling"
    else:
        kind = "diagnose"

    hours = None
    if "anderhalf uur" in t:
        hours = 1.5
    else:
        m = re.search(r"(\d+(?:[.,]\d+)?|een|één|twee|drie|vier|vijf)\s*(?:uur|u\b)", t)
        if m:
            v = m.group(1)
            hours = float(v.replace(",", ".")) if v[0].isdigit() else float(WORD_NUMBERS[v])
        elif "half uur" in t:
            hours = 0.5

    parts = []
    for m in re.finditer(r"(\d+|een|één|twee|drie)\s+(?:nieuwe?\s+)?([a-z\-]*(?:pomp|klep|filter|sensor|thermokoppel|ontsteker|pakking|vat|elektrode)(?:en|s)?)\b", t):
        qty = m.group(1)
        parts.append({"naam": m.group(2), "aantal": int(qty) if qty.isdigit() else WORD_NUMBERS.get(qty, 1)})

    follow_up = any(w in t for w in ("terugkomen", "nog eens langs", "bestellen", "opvolgen", "volgende week"))
    urgent = any(w in t for w in ("dringend", "geen verwarming", "geen warm water"))

    wo = {
        "klant_naam": find(r"(?:[Bb]ij|[Kk]lant)\s+((?:mevrouw|meneer|familie|de heer)\s+[A-Z][a-zé]+(?:\s[A-Z][a-zé]+)?)", 0),
        "adres": find(r"(?:in de|op de|aan de)\s+([A-Z][\w\-]*(?:straat|laan|weg|lei|baan|plein)\s*\d+)", 0),
        "type_interventie": kind,
        "toestel": find(r"((?:Vaillant|Viessmann|Bulex|Daikin|Buderus|Remeha|Junkers|Mitsubishi|Panasonic)[\w\s\-/]{0,20}?)(?:\s(?:ketel|warmtepomp|toestel)|[.,])"),
        "uitgevoerd_werk": summary[:300],
        "onderdelen": parts,
        "werkuren": hours,
        "vervolg_nodig": follow_up,
        "vervolg_omschrijving": find(r"((?:moet|moeten)[^.]*(?:terugkomen|bestellen|langs)[^.]*)") if follow_up else None,
        "urgentie": "hoog" if urgent and follow_up else "normaal",
    }
    wo["ontbrekende_info"] = [k for k in ("klant_naam", "adres", "toestel", "werkuren") if not wo[k]]
    return wo


def extract(transcript: str) -> tuple[dict, str]:
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            return extract_with_claude(transcript), "claude"
        except Exception as e:  # keep the demo running
            print(f"[waarschuwing] Claude-extractie mislukt ({e}); fallback gebruikt", file=sys.stderr)
    return extract_fallback(transcript), "fallback"


# ---------------------------------------------------------------- messages

def customer_message(wo: dict, company: str = "uw installateur") -> str:
    name = wo.get("klant_naam")
    lines = [f"Beste {name}," if name else "Beste klant,", "", f"Vandaag voerde {company} een {wo['type_interventie']} uit."]
    if wo.get("uitgevoerd_werk"):
        lines.append(f"Samengevat: {wo['uitgevoerd_werk']}")
    if wo.get("vervolg_nodig"):
        lines.append("Er is nog een vervolg nodig. We nemen contact op om een moment af te spreken.")
    if wo["type_interventie"] == "onderhoud":
        lines.append("We sturen u over 12 maanden een herinnering voor het volgende onderhoud.")
    lines += ["", "Vragen? Antwoord gewoon op dit bericht."]
    return "\n".join(lines)


def needs_review(wo: dict) -> bool:
    return bool(wo.get("ontbrekende_info")) or wo.get("urgentie") == "hoog"


# ---------------------------------------------------------------- cli

CSV_FIELDS = ["datum", "bron", "klant_naam", "adres", "type_interventie", "toestel",
              "uitgevoerd_werk", "onderdelen", "werkuren", "vervolg_nodig",
              "vervolg_omschrijving", "urgentie", "ontbrekende_info", "status"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path, help="transcript .txt files")
    ap.add_argument("--csv", type=Path, help="append work orders to this CSV")
    ap.add_argument("--company", default="uw installateur")
    args = ap.parse_args()

    rows = []
    for f in args.files:
        transcript = f.read_text(encoding="utf-8")
        wo, source = extract(transcript)
        status = "te controleren" if needs_review(wo) else "klaar voor goedkeuring"
        print(f"\n=== {f.name}  ({source}, {status}) ===")
        print(json.dumps(wo, ensure_ascii=False, indent=2))
        print("\n--- bericht naar klant ---")
        print(customer_message(wo, args.company))
        rows.append({
            "datum": date.today().isoformat(), "bron": f.name, **{k: wo.get(k) for k in CSV_FIELDS if k in wo},
            "onderdelen": "; ".join(f"{p['aantal']}x {p['naam']}" for p in wo.get("onderdelen") or []),
            "ontbrekende_info": ", ".join(wo.get("ontbrekende_info") or []),
            "status": status,
        })

    if args.csv:
        new = not args.csv.exists()
        with args.csv.open("a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerows(rows)
        print(f"\n{len(rows)} werkbon(nen) toegevoegd aan {args.csv}")


if __name__ == "__main__":
    main()
