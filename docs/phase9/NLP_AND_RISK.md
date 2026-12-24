# Arabic NLP and risk method

## Text analysis

`backend/nlp.py` uses Arabic normalization, conservative stopword removal, retained negation, a small transparent domain synonym list, word counts, character trigrams, and cosine similarity. It does not call an external service and is not a trained language model. Category inference and emergency terms are rule based. The result supports staff review; it cannot make a medical or humanitarian decision.

Clustering requires the same camp, category, normalized area, compatible named landmarks when both are supplied, no more than 72 hours apart, and report-text similarity. Landmark compatibility allows a small text variation while still rejecting unrelated landmarks. Repeated reports from one normalized phone or synthetic demo identifier do not increase the distinct-contact count. The identifier is keyed with a separate HMAC secret and is never returned by analytics. Unknown contacts do not become invented distinct people.

## Dynamic risk

The proposed 0–100 score uses severity 30%, urgency 20%, distinct contacts 20%, impact 15%, and continuity 15%. Ordinal factor values map to 0–100. Distinct contact influence saturates rather than increasing without bound. An immediate danger marker sets the operational class to Critical while preserving the arithmetic score. Suggested risk and coordinator-approved legacy priority remain separate; humans retain the final decision.

## Synthetic evaluation

`scripts/phase9_dataset_eval.py` creates `docs/phase9/synthetic_dataset.json` locally from fixed templates (no real people or live DB writes). It splits two whole categories out for holdout and tunes a similarity threshold over the other categories. Results are in `evaluation_results.json`. These are synthetic-only pairwise cluster metrics, not field accuracy or a service guarantee.
