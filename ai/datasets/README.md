# Datasets (not committed)

Real supplier invoices and partner-pharmacy data never go into Git (see `.gitignore`).
Keep them here locally and back them up on the team's shared drive.

```text
ai/datasets/invoices/
  raw/            photos exactly as taken (JPG/PNG/PDF), one file per page
                  name them  <supplier>_<invoice-no>_p1.jpg  e.g.  mp_INV-2231_p1.jpg
  truth/          the correct values, one JSON per invoice (same name, .json), typed by a person
  runs/           benchmark outputs (generated)
```

Rules (Handbook 6.1):

- Written permission from the pharmacy before collecting; blur or crop any customer details.
- Split: first 20 invoices = development (prompts may be tuned on them),
  the rest = held-out test set (never used for tuning; only for the final accuracy report).
