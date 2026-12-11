# One-floor pooling experiment

Goal: measure what pooling really saves, to replace the assumed constants.

1. Pick one hostel floor and one evening (10 pm – 12 am).
2. Log every order placed that evening, solo vs pooled, in `log.csv`.
3. For each pooled order record the delivery fee split, wait time and rider
   trips. For each solo order record the fee paid.
4. Compute: average fee saved per head, extra wait (min), trips avoided.
5. Update the constants in `backend/app/services/economics.py`
   (`DELIVERY_FEE`, `STUDENT_DISCOUNT_PCT`, `RIDER_*`, `COMMISSION_PCT`), then
   regenerate mocks (`python -m app.tools.seed_mocks`).
