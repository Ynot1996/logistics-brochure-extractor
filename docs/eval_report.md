| Field | rules |
|---|---|
| asset_name | 4/5 |
| city | 3/5 |
| postcode | 4/5 |
| country | 2/5 |
| area_sqm | 3/5 |
| passing_rent_annual | 4/5 |
| rent_currency | 4/5 |
| vacancy_rate_pct | 3/5 |
| main_tenants | 2/5 |
| esg_rating | 4/5 |
| asking_price | 5/5 |
| stated_niy_pct | 5/5 |
| **Overall** | **72%** |

Misses:
- `rules` · 02_Parc_Logistique_Lyon_Saint_Exupery.pdf: city, country, main_tenants
- `rules` · 03_RheinRuhr_LastMile_Hub_Duisburg.pdf: country, area_sqm, vacancy_rate_pct, main_tenants
- `rules` · 05_Lodz_East_Logistics_Park_SCANNED.pdf: asset_name, city, postcode, country, area_sqm, passing_rent_annual, rent_currency, vacancy_rate_pct, main_tenants, esg_rating

## Error injection (`python robustness.py`)

**Validator catches 34/34 injected errors** (17 error types x 2 clean brochures). Without the source-grounding layer it would catch 26/34.

| Injected error | Realistic cause | Caught | Without grounding | Flagged fields |
|---|---|---|---|---|
| Area off by 10 % | typo / wrong figure picked | ✅ 2/2 | 2/2 | `area`, `area_sqm` |
| Area unit swapped | sq ft read as sqm | ✅ 2/2 | 2/2 | `area`, `asking_price`, `passing_rent` |
| Rent digits transposed | OCR / transcription | ✅ 2/2 | 1/2 | `passing_rent_annual`, `stated_niy` |
| Monthly rent read as annual | rent period confusion | ✅ 2/2 | 2/2 | `passing_rent`, `stated_niy` |
| Rent in wrong currency | £ read as € | ✅ 2/2 | 2/2 | `asking_price`, `passing_rent_annual` |
| Price missing 'million' | '£41.5m' read as 41.5 | ✅ 2/2 | 2/2 | `asking_price`, `stated_niy` |
| Yield mis-read | 5.15 % -> 6.15 % | ✅ 2/2 | 2/2 | `stated_niy`, `stated_niy_pct` |
| Occupancy taken as vacancy | 100 % let -> 100 % vacant | ✅ 2/2 | 2/2 | `vacancy` |
| Impossible vacancy | 120 % | ✅ 2/2 | 2/2 | `vacancy`, `vacancy_rate_pct` |
| Hallucinated tenant | plausible name not in the PDF | ✅ 2/2 | 0/2 | `main_tenants` |
| Hallucinated asset name | name not in the PDF | ✅ 2/2 | 0/2 | `asset_name` |
| Wrong city | neighbouring town | ✅ 2/2 | 0/2 | `city` |
| Wrong postcode | valid format, wrong code | ✅ 2/2 | 1/2 | `postcode` |
| Fabricated evidence quote | LLM invents its source | ✅ 2/2 | 2/2 | `passing_rent`, `stated_niy` |
| Value dropped | field silently missed | ✅ 2/2 | 2/2 | `passing_rent_annual` |
| Wrong figure from the PDF | office area taken as total | ✅ 2/2 | 2/2 | `area`, `area_sqm`, `asking_price`, `passing_rent` |
| Tenant dropped | only tenant missed | ✅ 2/2 | 2/2 | `main_tenants` |
