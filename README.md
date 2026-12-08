# HVAC Ops: spoken work orders for heating installers

Technicians in small HVAC companies lose evenings on paperwork, planners get interrupted all day, and customers never know when the technician will show up. This project shows a simple fix: **the technician sends a WhatsApp voice note, and a structured work order (werkbon) comes out**, ready for the planner to approve with one click.

It sits **on top of** existing field-service software. It does not replace it.

![flow](https://img.shields.io/badge/WhatsApp-voice%20note-25D366) ![n8n](https://img.shields.io/badge/n8n-workflow-EA4B71) ![Claude](https://img.shields.io/badge/Claude-extraction-D97757)

## What's in here

| Folder | What it is |
| --- | --- |
| [`demo/`](demo/index.html) | Clickable demo with three scenarios (maintenance, repair with follow-up, incomplete message). Static HTML, works offline and on GitHub Pages |
| [`prototype/`](prototype/werkbon.py) | Python prototype: transcript in, work order JSON + customer message + CSV out. Uses Claude when `ANTHROPIC_API_KEY` is set, otherwise a rule-based fallback |
| [`n8n/`](n8n/hvac-spraakwerkbon.json) | Importable n8n workflow: WhatsApp webhook, audio download, transcription, Claude extraction, Google Sheet, planner notification |

## How it works

```
Technician            n8n workflow                         Planner / systems
voice note  ──►  transcribe ──► Claude: text → JSON  ──►  planner approves  ──►  FSM software or Sheet
                                   │                                       └──►  customer WhatsApp update
                                   └── missing info? ask the technician back
```

Design rules:

- **Never invent data.** Anything the technician did not say becomes `null` and is listed in `ontbrekende_info`.
- **A human approves.** Nothing reaches the customer or the system without the planner, or a rule the company chose.
- **Fixed schema.** Every work order has the same fields, so it can be imported into any FSM tool.

## Run the prototype

```bash
cd prototype
python werkbon.py samples/*.txt --csv werkbonnen.csv --company "Installatie De Smet"

# with Claude
pip install anthropic
export ANTHROPIC_API_KEY=...
python werkbon.py samples/02_herstelling.txt
```

The model defaults to `claude-sonnet-5-5`. Override it with `HVAC_OPS_MODEL`.

## Import the n8n workflow

1. In n8n: *Workflows → Import from file* → `n8n/hvac-spraakwerkbon.json`.
2. Create header-auth credentials for WhatsApp Cloud API (`Authorization: Bearer …`), your transcription provider and Anthropic (`x-api-key: …`), and attach them to the HTTP nodes.
3. Set environment variables: see [`.env.example`](.env.example).
4. Point the WhatsApp Cloud API webhook to `https://<your-n8n>/webhook/hvac-werkbon`. Meta also needs a GET verification endpoint; add a second webhook node for that, or verify through your n8n host.
5. Create a Google Sheet with a tab named `Werkbonnen`.

The workflow is a starting template. Test it with your own credentials before using it with real customers.

## Privacy

Customer names, addresses and phone numbers are personal data. Host in the EU, sign a data processing agreement with each installer, delete audio after transcription, and do not log raw messages.

## Status

Exploration project by [Nick Marichal](https://github.com/marichalnick). Sample data is fictional.

## License

MIT
