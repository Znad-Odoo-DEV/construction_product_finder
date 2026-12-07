# AI Product Finder

Describe a material in Arabic, English, or the mix the site actually types, and
get the ranked list of products that already exist in `product.template`. The
assistant never invents a product: the database is searched first by a
deterministic engine, and a language model, when one is configured, only
re-ranks what the database returned.

    بدي كبل نحاس 4 كور 10 ملم
    → Copper Cable 4C x 10mm²          94%   cable · copper · 4core · 10mm
    → Cu Cable 4 Core 10 SQMM XLPE     91%   cable · copper · 4core · 10sqmm
    → Copper Cable 4C x 16mm²          58%   cable · copper · 4core · different size than 10mm

## Installation

- Module: `construction_product_finder` (Odoo 20, LGPL-3). Depends on `web`, `product`, `stock`.
  This is branch `20.0`, tested on Odoo 20 Community; the Odoo 19 version is on `main`.
- Python: the language model layer uses the official `anthropic` SDK (`pip install anthropic`). It is
  left out of the manifest on purpose: the import is lazy, so without the package the module installs and runs in
  database-only mode and the settings page reports the provider as unavailable.
- PostgreSQL: `pg_trgm` is used when present (Odoo's own `registry.has_trigram`)
  for a typo-tolerant pass on product names; nothing breaks without it.

## Who can use it

Two groups under the **AI Product Finder** privilege (Inventory block of the user form):

| Group | Can |
|---|---|
| User | ask the assistant; read the terminology; see their own search log lines |
| Manager | everything above, plus edit the terminology and read everybody's log |

`base.group_system` implies Manager. The technical settings (provider, key,
thresholds) are on the Settings page and need `base.group_system`. **Using the
assistant never needs the Settings app.**

## User workflow

1. An administrator adds the user to *AI Product Finder / User*.
2. The user opens their own menu (top-right avatar) and clicks
   **AI Product Finder: Off** → it turns **On** and the search icon appears in the top bar.
3. Click the icon: a panel opens. Type a description, press Enter.
4. Results come in groups (*Best matches*, *Similar products*, *Same category*) with
   the internal reference, category, unit, quantity on hand, an estimated match
   score and the evidence behind it. **Open Product** opens the product form.
5. Follow up with just the detail to change: `4 كور`, then `10 ملم`.
6. The same conversation is available full-page under Inventory ▸ Products ▸ AI Product Finder.
7. **A quotation as a file**: the paperclip button takes an image (PNG, JPEG,
   GIF, WEBP) or a PDF of a supplier quotation, invoice, purchase order or
   BOQ. The lines are read (one model call for the whole document; a PDF
   with a text layer is read without any model), and every line gets its
   top three catalogue matches with a search button to continue in the chat.
   Limits: 12 MB, 20 pages, 60 lines; photos are shrunk to 1800 px before
   they leave the server; the file itself is never stored.

## Configuration (administrators)

Settings ▸ AI Product Finder:

| Setting | Meaning | Default |
|---|---|---|
| AI Provider | `No AI`, `Anthropic Claude` (prepaid credits) or `Google Gemini` (free tier available; Google may train on free-tier data) | No AI |
| API Key | stored in `ir.config_parameter`, used server-side only | – |
| Model | provider model id; empty = provider default (`claude-opus-5` / `gemini-3.6-flash`) | – |
| AI Timeout | seconds before the assistant answers from the database alone | 20 |
| AI Effort | reasoning depth per question: low / medium / high / xhigh / max | medium |
| When to ask the AI | `auto` (only when the database is unsure), `always`, `off` | auto |
| Confidence Threshold | best-match score below which `auto` calls the model | 75 |
| Database Candidates | cap on products collected for scoring per question | 300 |
| Candidates Sent to AI | how many top candidates (name, reference, category only) leave the server | 25 |
| Show Quantity on Hand | on-hand quantity of the current company on the top results | on |
| Log Retention | days to keep search log lines (nightly cron) | 90 |

The same keys can be set directly as `construction_product_finder.<key>` system parameters.

## Architecture

```
message ──▶ construction.product.finder.ask()          access check, size cap
              │
              ├─▶ services/normalizer.py      digits, Arabic folding, units, number words
              ├─▶ services/extractor.py       specs: 10mm, 4core, m16, 60x60
              ├─▶ construction.finder.term index       concepts ← synonyms (cached per registry)
              ├─▶ services/engine.py          understand() → find()
              │      strict → relaxed → core → any → trigram → category    (ORM, bounded)
              │      score: reference, concepts, specs, words, name similarity, category
              ├─▶ services/ai_provider.py     optional, one call, ≤ N candidates, JSON schema
              │      validate_analysis(): only known ids, capped text, enums
              ├─▶ groups + cards + reply      language of the question
              └─▶ construction.finder.log             one line, no product data
```

**The database is the only source of products.** Every product query goes
through `product.template._search` as the asking user, so `ir.rule` (including
the multi-company rule), `active` and field-level access apply unchanged. There
is no `sudo()` on the product side. The only `sudo()` calls read system
parameters, build the terminology index (company filtering is applied in
Python from the index entries), and prune the log from the cron.

### Search algorithm

1. **Normalise** both sides the same way (`normalizer.normalize`): Arabic-Indic
   digits, diacritics, letter folds (أإآ→ا, ة→ه, ى→ي), clitics (والكبل→كبل),
   Colloquial Arabic number words before units (تنين إنش→2in), unit spellings
   (ملم/mm/ميلي→mm, انش/"/inch→in, كور/c/core→core, mm²/sqmm→sqmm), dimensions
   (60 x 60→60x60), threads (M 16→m16).
2. **Understand**: longest-match the tokens against the terminology index →
   concepts by kind (product type, material, attribute, domain); the rest become
   specs (`extractor`), reference-like tokens, or unknown words. A message with
   no product type of its own refines the previous understanding (follow-up).
3. **Collect candidates** with the ORM, bounded by *Database Candidates*:
   strict (all concepts AND specs AND unknown words) → relaxed (drop unknown) →
   core (type + material) → any (OR) → trigram on the name → category keywords.
   Custom `x_*` Char/Text fields on the product are discovered at runtime and
   searched too, along with variant codes, vendor codes, tags and attribute values.
4. **Score** each candidate (0–100, labelled *estimated*): internal reference
   70/30, product type 28, material 16, attribute 8 each, spec 12 each (cap 36),
   spec conflict −8, unknown-word overlap up to 12, name similarity up to 10,
   category 8, strict-tier bonus 5; the wrong product type halves the score
   (×0.7 when the material or a size still matches).
5. **Group**: best ≥ 65, similar 20–64, same category; a flat *closest* list
   when the top score is under 65 or there are fewer than six results.
6. **Clarify** only when the type is known, no material or size was given, and
   the results themselves span several materials (the options come from the
   products, not from code).

### AI layer

- `BaseProvider.analyze(payload) → dict`; `AnthropicProvider` calls the Messages
  API with a cached static system prompt, `output_config.format = json_schema`
  (`ANALYSIS_SCHEMA`), the configured `effort`, a hard timeout and one retry.
- At most **one** model call per message. If the model's English reading of the
  question differs and the first pass was weak, the engine runs once more on
  that reading (no second call).
- The payload holds the question, what the engine understood, the previous
  turn flag, and `id / name / code / category` of the top candidates. No
  prices, stock, vendors or descriptions leave the server.
- `validate_analysis` keeps only ids that were sent, clamps scores, caps text
  lengths and enum values. Final score = 0.6 × model + 0.4 × engine.
- Any provider failure (config, auth, rate limit, timeout, network, invalid
  output, refusal) is logged with its kind and the user gets the database answer.
- `GeminiProvider` speaks to the Gemini REST API with Odoo's own `requests`
  (no package to install); `gemini_schema` rewrites the JSON schemas into the
  OpenAPI dialect Gemini enforces. Images and PDFs go as `inlineData`.
- To add a vendor: subclass `BaseProvider`, set `key`/`label`/`default_model`,
  implement `analyze`, `extract_items` and `check`, register in `PROVIDERS`.
  The settings selection follows automatically.

### Why no embeddings

Not every PostgreSQL host has `pgvector`, the catalogue's names are short spec strings where
exact numbers matter more than paraphrase, and the model already sees the
shortlisted candidates for semantic re-ranking at ~15 tokens each. A vector
index would add a sync job, an embedding cost per product change and a
second store to keep company-safe, for little gain on this data. The
extension point is `ProductFinderEngine._collect`: a vector pass would add ids
to `found` with its own tier and everything downstream stays the same.

## Terminology

Inventory ▸ Configuration ▸ AI Product Finder ▸ Finder Terminology. A record
is one concept with its spellings (`synonyms`, one per line). Kinds:

- **Product Type** (cable, elbow, plywood, door…) — the strongest signal.
- **Material** (copper, PVC, GI…).
- **Attribute** (fire rated, moisture resistant, armoured…).
- **Domain** (electrical, hvac, plumbing…) — carries *Category Keywords* that
  are matched against `product.category.complete_name`.

Terms can be company-specific. Edits take effect on the next question (the
index is cached per registry and cleared on write). The seed data is
`noupdate`, so module updates never undo edits.

## Audit

`construction.finder.log` keeps user, company, query, normalised query, language, intent,
result count, provider/model, status, error code, duration and token usage.
No product data and no answer text. Users see their own lines, managers all.
The cron *Product Finder: prune search log* deletes lines older than the
retention period.

## Tests

    odoo-bin -d <db> -u construction_product_finder --test-enable --test-tags /construction_product_finder --stop-after-init

- `test_normalizer` – digits, units, number words, clitics, dimensions, specs.
- `test_engine` – exact/partial/similar/category/spec/Arabic/English/mixed
  queries, references, no results, clarification, follow-ups, archived
  products, terminology edits, custom `x_` fields, log lines.
- `test_security` – group check, multi-company, private log, toggle, injection.
- `test_ai` – scripted provider: valid, invalid, timeout, API failures,
  malformed JSON, foreign ids, prompt injection, minimal payload, auto/off modes.
- `test_performance` – 3 800-product catalogue: candidate cap, query count, timing.
- `test_ui` – a headless-Chrome tour: systray icon, panel, an Arabic question,
  the right first card, a size-only follow-up, Open Product (needs Chrome and
  the `websocket-client` package; skipped otherwise).

## Troubleshooting

| Symptom | Check |
|---|---|
| No icon in the top bar | user in *AI Product Finder / User*? switched on in the user menu? reload the page after the switch. |
| "AI ranking unavailable" under an answer | Search Log ▸ error code: `config` (no key / package), `auth`, `rate_limit`, `timeout`, `network`, `server`, `invalid`. Server log has the detail. |
| A word is not understood | add it as a synonym on the concept (Finder Terminology); check the normalised form in the log's *normalized_query*. |
| Product exists but never appears | archived? company? the user's product access? try its internal reference. |
| Slow answers | lower *Database Candidates*; check `pg_trgm`; look at *duration_ms* in the log. |

## Odoo 20

Ported from the Odoo 19 version: access rights as `ir.access` (model access and
record rules in one file), the typed `ir.config_parameter` getters, OWL 3
templates of the chat, the systray and the service, Material Symbols icons,
and `ormcache` invalidation through the transaction. It installs on Odoo 20
Community and its tests pass there.

## License

LGPL-3
