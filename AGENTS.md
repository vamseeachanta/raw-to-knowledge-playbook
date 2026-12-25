# raw-to-knowledge-playbook

## Objective

The public method for turning raw archives into knowledge; it shows how we work.

- Serves: Reach
- Measure: Archives turned into knowledge by the method.
- Ecosystem objective: watch real-world work, help with the Deckhand MCP, reach people, do the work, offer paid support, and improve every cycle.
- Seamless rule: each repository states what it hands to the next layer and one measure. Work that moves neither this repository's measure nor an ecosystem objective's measure waits.

## Purpose
Teach a reproducible method for turning source archives into verified, citable, searchable knowledge.

## Scope
Keep extraction methods, verification rules, templates and safe worked examples here.
Raw archives, restricted indexes and project-specific outputs stay with the source owner.
Record provenance and distinguish a verified result from an unreviewed extraction.

## Start
Follow `QUICKSTART.md` and `CONTRIBUTING.md`. Use `README.md` for navigation,
`skills/` for procedures, `examples/` for demonstrations and `scripts/` for validators.

## Verify
From the root with Python 3 and PyYAML, run

```sh
python3 skills/validate_skill.py
python3 scripts/security/public_surface_safety_scan.py --all-tracked-public-surfaces
python3 -m unittest discover -s tests
```

Check the corresponding example and artifact validations in `.github/workflows/validate.yml`
when changing a workflow or schema.

## Publication
Public. Apply `.public-surface-safety.json` to examples, artifacts, documentation
and Pages. Use synthetic or cleared public sources. Never include private paths,
client data, secrets, original licensed PDFs or whole sections of standards.
Use only permissible short quotations with citations. Review generated output before release.

Rules for every AI session: the 10 rules in fleet-ops `harness/AGENTS.md`.
