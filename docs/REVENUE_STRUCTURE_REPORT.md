# Revenue estimate: how the numbers are made

**Code:** `business_intelligence/revenue_model/` (`estimator.py`, `assumptions.py`, `population.py`, `admin_area.py`)
**Model version:** `public-data-2026.12` (part of every cache key that holds revenue)
**Currency:** Indian rupees (₹), gross sales before any costs

> Estimated from public data. Not based on actual shop sales.

Every screen shows the same estimate: popular-place cards, the side panel, AI-suggested zones,
the 3D revenue graph, Top 5 recommendations, synergy scenarios, the favorites page, the chatbot and
both PDF reports. They all call `revenue_model.estimate_place` (existing OSM place) or
`revenue_model.estimate_site` (planned shop), through `utils.enrich_places_with_revenue` and
`utils.calculate_smart_revenue`.

The older Extended Huff engine (`prediction_engine/`) still runs, but only for the **location
score** (0–100), business health, risk level and the factor lists. It no longer produces any
revenue figure that is shown.

---

## 1. The calculation

For a shop of category *c* at a point:

```text
people           = population density × π × catchment_radius²
local_demand     = people × MPCE(state, urban/rural) × price_change × category_share × local_share   (₹/month)
share            = Huff share among mapped same-category shops ÷ unmapped_factor
demand_estimate  = local_demand × share
capacity_limit   = floor_area_sqft × sales_per_sqft_year ÷ 12
estimate         = min(demand_estimate, capacity_limit)
customers/day    = (estimate ÷ 30) ÷ average_bill
```

* **Low / mid / high:** the calculation runs three times. *Low* puts every input at its
  pessimistic end (for example the high unmapped-shop factor), *high* at the optimistic end. Inputs
  without a source have wider low–high ranges, so weaker data gives a wider revenue range.
  The order low ≤ mid ≤ high always holds.
* **Limiting factor:** `demand` or `capacity`, whichever is lower in the mid run.
* **Deterministic:** no random numbers anywhere. The same inputs always give the same output.

### 1.1 Population (`population.lookup_population`)

This is the only entry point, so a gridded source such as WorldPop can replace it later without
touching the estimator.

| Level | Used when | Density | Range | Confidence |
|---|---|---|---|---|
| **city average** | The reverse-geocoded city matches a Census 2011 town | Census 2011 persons ÷ area (Table A-4), × the state's projected urban growth 2011 → current year | ×0.60 to ×1.50 | medium |
| **district average** | No town match, but the district has listed towns | All the district's listed towns (50,000+) combined, × state urban growth | ×0.35 to ×1.40 | low |
| generic urban / rural | Nothing matched | ASSUMPTION 1,500 / 6,000 / 15,000 (urban) or 150 / 450 / 1,200 (rural) people/km² | as listed | low |

* The **year** is the current calendar year, kept within the projections' 2011–2036 coverage.
  2026 is used now.
* **ASSUMPTION:** the projections stop at state level, so a city grows at its state's projected
  urban rate.
* "Why this number?" always names the level ("city average", "district average"), so the figure
  never reads as street-level.
* The state, district and city come from one OpenStreetMap Nominatim reverse lookup per ~1 km
  cell, cached for 30 days (`admin_area.resolve_admin_area`). It is switched off in tests
  (`REVENUE_ADMIN_LOOKUP`). If the lookup fails, all-India spending and generic density are used,
  with low confidence.

### 1.2 Spending (HCES 2023-24)

* **MPCE:** each state's urban or rural average MPCE **without imputation** (Fact Sheet,
  Statement 7). That is the money households actually pay. The *with imputation* figures
  (Statement 15, e.g. Karnataka urban ₹8,169) add free items from welfare schemes, which shops
  never receive.
  Example: Karnataka urban **₹8,076** (checked against the source), Bihar urban ₹5,080, all-India
  urban ₹6,996.
* **Category share:** the HCES item-group share (Statements 5 and 6, rural or urban) × the
  category's fraction of that group.
  * The grocery groups for kiranas and supermarkets add up to 33.74% (urban). That figure is
    DERIVED from sourced shares.
  * Every other fraction is an ASSUMPTION. For example, cafés get 6% of "beverages, processed food
    incl. purchased cooked meals" (11.09% urban).
* **Price change since 2023-24:** ASSUMPTION ×1.00 / 1.06 / 1.12. No CPI series is bundled.

### 1.3 Competition (Huff)

* Customers are spread evenly over the catchment on a 200 m grid. Each grid point splits its
  spending among the shop and every mapped same-category shop within 2 × the catchment radius, in
  proportion to floor area ÷ distance² (Huff, λ = 2).
* OSM's area query returns place **centres only** (`out center`), so no shop outlines are
  available. Every shop gets its category's default floor area, and no extra Overpass calls are
  made.
* **Unmapped shops:** OSM maps only some shops. Each mapped shop, this one included, stands for
  `unmapped_factor` shops of similar pull. So `share = base_share ÷ unmapped_factor`, and a shop
  with no mapped rivals gets 1 ÷ factor.
* Adding a rival or raising the factor never raises the share (tested).
* An existing place is never counted as its own competitor.

### 1.4 Hours and days

* Each category has opening hours and a relative weight per open hour. Shares are zero when the
  shop is closed and add up to 100%.
* **Peak hour** = the highest share, so restaurants peak at lunch or dinner. **Busiest hours**
  (the old "best time") = the peak hour plus neighbouring hours with at least 85% of its share.
* Each category's weekday multipliers average exactly 1.0.
* The 3D graph uses each category's revenue-weighted pattern, so its daily total equals the cards'
  daily total.

### 1.5 Confidence

The estimate is only ever **medium** or **low**; it is never "high".

* **Medium:** the population is a city average, the state is known, every key input on the
  limiting side has a source, and customers per day are inside the category's typical range.
  * The key inputs on the demand side are density, MPCE, category share, local share and the
    unmapped factor.
  * On the capacity side they are floor area and sales per sq ft.
* **Low:** anything else. `confidence_reasons` lists why.
* **Customers per day** outside the typical range is logged as a warning
  (`business_intelligence.revenue_model.estimator`) and lowers confidence. The revenue figure is
  not changed.

### 1.6 Display

* Range: `₹0.47–12 lakh/month (estimated)`, rounded to 2 significant figures, with "Low
  confidence" or "Medium confidence".
* **Why this number?** gives:
  * the population and its level,
  * local demand,
  * the Huff share and mapped rivals,
  * the size limit,
  * customers per day against the typical range,
  * which side set the estimate.
* The disclaimer is on the cards, the side panel, Top 5, favorites, the 3D graph, the chatbot and
  the PDFs.
* Removed from the cards:
  * the generated **star rating** (it was `3 + potential/50`, with no real source);
  * **Crowd Density**. The heatmap and its sectors are unchanged.
* **Overload Risk** is replaced by **Customers per day (estimated)**, shown beside the typical
  range. The range is marked ASSUMPTION when it has no source.
* Places that are not shops (schools, temples, banks…) show "Not estimated" instead of a made-up
  ₹ figure.

### 1.7 API fields

Every revenue payload (`revenue_data`, `calculate_smart_revenue`) keeps its old keys. They are now
filled from the mid value:

* `estimated_monthly_revenue`, `estimated_daily_revenue` (= monthly ÷ 30), `peak_hour_revenue`
  (the real peak);
* `weekly_revenue`, `annual_revenue`;
* `revenue_range` (`min` = low, `max` = high).

New fields: `estimate` (the full result: inputs with sources, scenarios, hourly shares, why…),
`range_text`, `confidence` (`medium`/`low`), `confidence_label`, `customers_per_day`, `best_time`,
`limiting_factor`, `disclaimer`.

**Deprecated** (still returned, listed in `deprecated`, no longer shown anywhere):

* `confidence_score`: the old engine's data-density score;
* `overload_risk`: 100 − that score;
* `hourly_revenue`: the revenue at the current hour. Use `peak_hour_revenue` or
  `estimate.hourly_revenue`.

---

## 2. Sources

| Key | Source | Year | Link |
|---|---|---|---|
| hces_2023_24 | HCES 2023-24 Fact Sheet (MoSPI): Statement 7 (MPCE by state, without imputation), Statements 5–6 (item-group shares) | 2023-24 | https://mospi.gov.in/sites/default/files/publication_reports/HCES%20FactSheet%202023-24.pdf |
| census_2011_a4 | Census of India 2011, Table A-4 (Class I and II towns: area km², persons) | 2011 | https://censusindia.gov.in/nada/index.php/catalog/42876 (Class I), …/42877 (Class II) |
| tgpp_2019 | Population Projections for India and States 2011–2036, Technical Group (NCP, MoHFW), Tables 8–9 | Nov 2019 | https://nhm.gov.in/New_Updates_2018/Report_Population_Projection_2019.pdf |
| dmart_fy26 | Avenue Supermarts FY26: ₹33,422 per sq ft (annualised), 500 stores, 20.6 m sq ft | FY26 | https://scanx.trade/stock-market-news/companies/avenue-supermarts-dmart-files-fy26-sustainability-report-with-key-esg-metrics/46362902 |
| medplus_fy25 | MedPlus FY25: ₹6,136 crore revenue, 4,712 stores; 529 sq ft average store | FY25 | https://telanganatoday.com/hyderabad-based-medplus-sees-12-per-cent-rise-in-net-profit-in-q4-of-fy25 |
| starbucks_fy25 | Tata Starbucks FY25: ₹1,277 crore, 479 stores | FY25 | https://www.outlookbusiness.com/corporate/tata-starbucks-fy25-losses-widen-to-rs-1357-crore-revenue-rises-5-to-rs-1277-crore |
| jubilant_ads | Domino's India mature-store average daily sales ₹85,959 | FY25 | https://bseindia.com/xml-data/corpfiling/AttachHis/d3d3e65d-4f62-47c5-a7b4-5dbce02618fd.pdf |
| vmart_fy25 | V-Mart ₹9,296 per sq ft per year (Nirmal Bang broker estimate) | FY25 | https://www.nirmalbang.com/Upload/V-Mart-Retail---4QFY25-Result-Update---06-May-2025.pdf |
| kirana_aov | Kirana average order ₹100–200 (JM Financial, cited by Dezerv) | 2024 | https://www.dezerv.in/blog/the-91-market-share-shocker-why-indias-600-billion-grocery-economy-still-belongs-to-kiranas/ |
| kirana_share | Kiranas hold ~91% of grocery (Dezerv) | 2025 | same page |
| osm | OpenStreetMap contributors (Overpass API) | live | https://www.openstreetmap.org/copyright |

The bundled data files are `revenue_model/data/census2011_towns.csv` (1,156 towns) and
`revenue_model/data/population_projections_2011_2036.json` (38 states/UTs, every year). They were
extracted from the official files above.

### Reference points checked

| Reference | Result |
|---|---|
| Urban Karnataka ₹8,076 per person per month (HCES 2023-24) | ✅ Statement 7 (without imputation). News reports quoting ₹8,169 use Statement 15 (with imputation). |
| DMart ₹33,422 per sq ft per year (FY26) | ✅ Company-reported, annualised. Used only as the **high** end for supermarkets. |
| Kirana ~3,950 orders/month at ₹65 | ❌ No source found. Published kirana bills are ₹100–200. Not used. |

---

## 3. Every value: low / mid / high

Values are ASSUMPTION unless marked **SOURCED** or **DERIVED**. The MPCE values (all SOURCED) and
the HCES shares are in `assumptions.py`.

| Category | HCES group | Category share of its HCES group | Share spent locally | Catchment (m) | Unmapped-shop factor | Floor area (sq ft) | Sales ₹/sq ft/year | Average bill (₹) | Typical customers/day | Opening hours |
|---|---|---|---|---|---|---|---|---|---|---|
| Kirana / convenience store (`convenience`) | grocery groups + toilet/household | 1 / 1 / 1 **DERIVED** | 0.7 / 0.8 / 0.91 | 500 / 500 / 500 | 2 / 3 / 5 | 150 / 300 / 600 | 8,000 / 15,000 / 25,000 | 100 / 150 / 200 **SOURCED** | 50 / 130 / 400 | 7:00–22:00 |
| Supermarket (`supermarket`) | grocery groups + toilet/household | 1 / 1 / 1 **DERIVED** | 0.03 / 0.06 / 0.1 | 2,500 / 2,500 / 2,500 | 1.1 / 1.3 / 1.8 | 2,000 / 5,000 / 15,000 | 8,000 / 15,000 / 33,422 | 400 / 800 / 1,500 | 150 / 600 / 3,000 | 9:00–22:00 |
| Restaurant (`restaurant`) | beverages, processed food | 0.2 / 0.3 / 0.4 | 0.6 / 0.8 / 0.9 | 1,500 / 1,500 / 1,500 | 1.2 / 1.5 / 2.5 | 800 / 1,500 / 3,000 | 6,000 / 10,000 / 18,000 | 300 / 600 / 1,200 | 30 / 120 / 600 | 11:00–23:00 |
| Café (`cafe`) | beverages, processed food | 0.03 / 0.06 / 0.1 | 0.6 / 0.8 / 0.9 | 1,000 / 1,000 / 1,000 | 1.2 / 1.5 / 2.5 | 400 / 800 / 1,500 | 4,000 / 8,000 / 17,800 | 150 / 300 / 500 | 30 / 150 / 500 | 8:00–23:00 |
| Fast food (`fast_food`) | beverages, processed food | 0.08 / 0.15 / 0.22 | 0.6 / 0.8 / 0.9 | 1,000 / 1,000 / 1,000 | 1.2 / 1.5 / 2.5 | 300 / 600 / 1,200 | 6,000 / 12,000 / 26,000 | 150 / 300 / 500 | 50 / 200 / 800 | 11:00–0:00 |
| Bakery / sweets (`bakery`) | beverages, processed food | 0.05 / 0.1 / 0.15 | 0.6 / 0.8 / 0.9 | 1,000 / 1,000 / 1,000 | 1.5 / 2 / 3 | 200 / 400 / 800 | 6,000 / 10,000 / 18,000 | 80 / 150 / 300 | 30 / 150 / 500 | 7:00–22:00 |
| Pharmacy (`pharmacy`) | medical (non-hospitalisation) | 0.45 / 0.6 / 0.75 | 0.6 / 0.75 / 0.85 | 1,000 / 1,000 / 1,000 | 1.5 / 2 / 3 | 250 / 529 / 800 **SOURCED** | 8,000 / 15,000 / 24,600 | 200 / 400 / 700 | 30 / 120 / 400 | 8:00–23:00 |
| Clothing store (`clothes`) | clothing & bedding | 0.6 / 0.8 / 0.9 | 0.25 / 0.4 / 0.55 | 3,000 / 3,000 / 3,000 | 1.5 / 2 / 3 | 500 / 1,200 / 3,000 | 5,000 / 9,296 / 15,000 | 800 / 1,500 / 3,000 | 5 / 40 / 150 | 10:00–22:00 |
| Footwear store (`shoes`) | footwear | 0.8 / 0.95 / 1 | 0.25 / 0.4 / 0.55 | 3,000 / 3,000 / 3,000 | 1.5 / 2 / 3 | 300 / 600 / 1,200 | 5,000 / 9,000 / 15,000 | 600 / 1,200 / 2,500 | 5 / 30 / 100 | 10:00–22:00 |
| Jewellery shop (`jewelry`) | durable goods | 0.08 / 0.15 / 0.25 | 0.3 / 0.5 / 0.7 | 3,000 / 3,000 / 3,000 | 1.3 / 1.6 / 2.5 | 300 / 800 / 2,500 | 40,000 / 80,000 / 150,000 | 5,000 / 20,000 / 60,000 | 1 / 10 / 60 | 10:00–21:00 |
| Electronics / mobile store (`electronics`) | durable goods | 0.2 / 0.3 / 0.4 | 0.2 / 0.35 / 0.5 | 3,000 / 3,000 / 3,000 | 1.5 / 2 / 3 | 300 / 800 / 2,000 | 15,000 / 25,000 / 40,000 | 1,500 / 5,000 / 15,000 | 3 / 25 / 120 | 10:00–22:00 |
| Furniture store (`furniture`) | durable goods | 0.05 / 0.1 / 0.15 | 0.25 / 0.4 / 0.55 | 3,000 / 3,000 / 3,000 | 1.3 / 1.8 / 2.5 | 1,000 / 2,500 / 6,000 | 3,000 / 6,000 / 10,000 | 5,000 / 15,000 / 40,000 | 1 / 6 / 30 | 10:00–21:00 |
| Hardware / paint store (`hardware`) | durable goods | 0.04 / 0.08 / 0.12 | 0.4 / 0.6 / 0.75 | 2,000 / 2,000 / 2,000 | 1.5 / 2 / 3 | 300 / 800 / 2,000 | 5,000 / 10,000 / 18,000 | 300 / 800 / 2,000 | 10 / 50 / 200 | 9:00–20:00 |
| Optician (`optician`) | medical (non-hospitalisation) | 0.01 / 0.03 / 0.05 | 0.4 / 0.6 / 0.75 | 2,000 / 2,000 / 2,000 | 1.5 / 2 / 3 | 200 / 400 / 700 | 5,000 / 10,000 / 18,000 | 800 / 2,000 / 4,000 | 2 / 10 / 40 | 10:00–21:00 |
| Salon / beauty parlour (`salon`) | consumer services excl. conveyance | 0.08 / 0.15 / 0.25 | 0.6 / 0.8 / 0.9 | 1,000 / 1,000 / 1,000 | 1.5 / 2.5 / 4 | 300 / 600 / 1,200 | 3,000 / 6,000 / 10,000 | 200 / 500 / 1,200 | 5 / 25 / 80 | 9:00–21:00 |
| Gym / fitness centre (`gym`) | entertainment | 0.05 / 0.15 / 0.25 | 0.6 / 0.75 / 0.9 | 1,500 / 1,500 / 1,500 | 1.3 / 1.8 / 2.5 | 1,500 / 3,000 / 6,000 | 1,000 / 2,000 / 4,000 | 80 / 120 / 200 | 20 / 120 / 400 | 5:00–23:00 |
| Stationery / books (`stationery`) | education | 0.04 / 0.08 / 0.12 | 0.4 / 0.6 / 0.75 | 1,000 / 1,000 / 1,000 | 1.5 / 2 / 3 | 150 / 300 / 600 | 4,000 / 8,000 / 14,000 | 50 / 150 / 400 | 10 / 50 / 200 | 9:00–21:00 |
| Laundry / dry cleaning (`laundry`) | consumer services excl. conveyance | 0.02 / 0.05 / 0.08 | 0.6 / 0.8 / 0.9 | 1,000 / 1,000 / 1,000 | 1.5 / 2.5 / 4 | 150 / 300 / 600 | 2,000 / 4,000 / 8,000 | 100 / 250 / 500 | 5 / 25 / 80 | 9:00–21:00 |
| Tailor (`tailor`) | consumer services excl. conveyance | 0.02 / 0.05 / 0.08 | 0.6 / 0.8 / 0.9 | 1,000 / 1,000 / 1,000 | 1.5 / 2.5 / 4 | 100 / 200 / 400 | 2,000 / 4,000 / 8,000 | 200 / 500 / 1,000 | 3 / 10 / 40 | 10:00–21:00 |
| Other shop (`other_retail`) | durable goods | 0.02 / 0.05 / 0.1 | 0.25 / 0.4 / 0.6 | 1,500 / 1,500 / 1,500 | 1.5 / 2 / 3 | 200 / 500 / 1,200 | 4,000 / 8,000 / 15,000 | 200 / 500 / 1,500 | 5 / 30 / 200 | 10:00–21:00 |


Global values:

* price change since 2023-24: ×1.00 / 1.06 / 1.12 (ASSUMPTION);
* city growth step: ×0.85 / 1.00 / 1.15 (ASSUMPTION);
* city density spread: ×0.70 / 1.00 / 1.30 (ASSUMPTION);
* district spread: ×0.35 / 1.00 / 1.40 (ASSUMPTION);
* generic densities as in 1.1;
* Huff λ = 2 (ASSUMPTION).

### The 5 assumptions that move revenue most

I swung each input from its low to its high value on its own, for the 12 places in section 4,
and measured the change in the mid estimate. Each figure is the average swing as a % of mid.

| Rank | Assumption | Average swing | Places affected |
|---|---|---|---|
| 1 | Population density spread (city average applied to one street) | 75% | 11 of 12 |
| 2 | Category share of its HCES group | 68% | 10 of 12 |
| 3 | Unmapped-shop factor | 56% | 11 of 12 |
| 4 | Share spent locally | 50% | 11 of 12 |
| 5 | Floor area (default by category) | 22% | 4 of 12 (the capacity-limited ones) |

Sales per sq ft (18%) and price change (10%) come next. MPCE is sourced and has no range.

---

## 4. Before / after: 12 places in Indiranagar, Bengaluru

* **Data:** the same OpenStreetMap data on both sides (about 11,000 mapped places).
* **State and city:** Karnataka / Bengaluru from Nominatim, giving the BBMP city average, 2026.
* **Before:** what the cards ran until this change: the prediction engine, the old 5-bucket
  category mapping, a 1.5 km context, and peak hour at the current hour (16:00).

| # | Place (OSM tag) | Before: bucket | Before: monthly | Before: peak hr % of day | After: category | After: monthly range | Mid | Conf. | Limited by | Customers/day (typical) | Peak hr % | Busiest hours |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Kavya Sagar (`restaurant`) | restaurant | ₹7.0 L | 5.1% | restaurant | ₹0.43–7.6 lakh/month | ₹2.6 L | low | demand | 14 (30–600) ⚠ | 15.4% | 8 pm – 10 pm |
| 2 | Indira Canteen (`fast_food`) | fast_food | ₹8.2 L | 5.1% | fast_food | ₹0.4–9.7 lakh/month | ₹3.0 L | low | demand | 33 (50–800) ⚠ | 12.6% | 8 pm – 10 pm |
| 3 | Epson Service Centre (`computer`) | shop | ₹6.8 L | 5.1% | electronics | ₹0.36–10 lakh/month | ₹2.5 L | low | demand | 2 (3–120) ⚠ | 12.9% | 6 pm – 9 pm |
| 4 | Sundeep Pharma (`pharmacy`) | pharmacy | ₹22.0 L | 5.1% | pharmacy | ₹1.4–16 lakh/month | ₹6.0 L | low | demand | 50 (30–400) | 9.2% | 7 pm – 9 pm |
| 5 | Aina Lounge (`beauty`) | shop | ₹7.9 L | 5.1% | salon | ₹0.2–7.1 lakh/month | ₹1.4 L | low | demand | 10 (5–80) | 11.7% | 5 pm – 8 pm |
| 6 | Lusitania Meat Shop (`butcher`) | shop | ₹16.2 L | 5.1% | convenience | ₹1–12 lakh/month | ₹3.8 L | low | capacity | 83 (50–400) | 10.4% | 6 pm – 9 pm |
| 7 | Kamath Stores (`supermarket`) | supermarket | ₹30.7 L | 5.1% | supermarket | ₹1.4–21 lakh/month | ₹6.8 L | low | demand | 28 (150–3000) ⚠ | 11.9% | 6 pm – 9 pm |
| 8 | Iyengers Bakery (`bakery`) | shop | ₹12.6 L | 5.1% | bakery | ₹0.47–12 lakh/month | ₹3.3 L | low | capacity | 74 (30–500) | 10.3% | 5 pm – 8 pm |
| 9 | Vimor (`fabric`) | shop | ₹17.0 L | 5.1% | clothes | ₹0.33–6.2 lakh/month | ₹1.9 L | low | demand | 4 (5–150) ⚠ | 14.1% | 6 pm – 9 pm |
| 10 | Shabari Tea Stall (`cafe`) | cafe | ₹14.0 L | 5.1% | cafe | ₹0.13–3.9 lakh/month | ₹1.0 L | low | demand | 12 (30–500) ⚠ | 10.1% | 5 pm – 7 pm |
| 11 | Fitness One (`fitness_centre`) | default | ₹17.0 L | 5.1% | gym | ₹0.04–1.8 lakh/month | ₹40,343 | low | demand | 11 (20–400) ⚠ | 10.5% | 6 am – 8 am |
| 12 | Lakshmi Golds Palace (`jewelry`) | shop | ₹32.4 L | 5.1% | jewelry | ₹0.45–18 lakh/month | ₹3.9 L | low | demand | 1 (1–60) ⚠ | 12.3% | 5 pm – 8 pm |


⚠ = customers per day outside the category's typical range: confidence lowered and the case
logged; the number is not changed.

What changed:

* **Peak hour:** it was always 5.1% of the day. It now follows each category's pattern (9–15%).
* **Categories:** jewellery, bakery, fabric, beauty, computer and butcher shops no longer share
  one "shop" bucket.
* **Gyms:** they were `default` with no rivals. They now have a category and are matched with
  `leisure=fitness_centre`.
* **Supermarket:** it is now capped by size and split with 139 mapped rivals.

### Benchmark checks (reported, not used to adjust anything)

| Category | Published benchmark (per store per month) | This area's estimate | Result |
|---|---|---|---|
| Pharmacy | MedPlus FY25 ≈ ₹10.9 lakh (₹6,136 cr ÷ 4,712 stores ÷ 12; includes non-store revenue) | Sundeep Pharma ₹1.4–16 lakh, mid ₹6.0 lakh | Benchmark inside the range; mid ~45% lower |
| Fast food | Domino's mature store ≈ ₹25.8 lakh (₹85,959 × 30) | Indira Canteen ₹0.4–9.7 lakh | **Mismatch:** benchmark above the range (national chain vs local canteen) |
| Café | Tata Starbucks ≈ ₹22 lakh (₹1,277 cr ÷ 479 ÷ 12) | Shabari Tea Stall ₹0.13–3.9 lakh | **Mismatch:** benchmark above the range (premium chain vs tea stall) |
| Supermarket | DMart ≈ ₹11.5 crore (₹33,422 × 41,200 sq ft ÷ 12) | Kamath Stores ₹1.4–21 lakh | Not comparable: DMart is a 41,000 sq ft hypermarket, used only as a high benchmark |
| Clothing | V-Mart ₹9,296/sq ft/yr × 1,200 sq ft ≈ ₹9.3 lakh | Vimor ₹0.33–6.2 lakh | **Mismatch:** benchmark above the range |
| Kirana | ₹100–200 per bill (JM Financial) | Used as the input | — |

The pattern is consistent: **in a dense, destination area the estimates sit low.** The formula
counts only the people who *live* within the catchment. The 614 restaurants mapped within 3 km of Kavya Sagar
also serve office workers and visitors from across the city, and that demand is not in the
public data used here. Seven of the 12 places are flagged for implausibly few customers.

Possible next step (not done): add a daytime-population input, for example from commuter data or
a gridded daytime population, behind `lookup_population`.

---

## 5. Tests

* `business_intelligence/test_revenue_estimate.py` covers:
  * the estimate never exceeds demand or capacity, and low ≤ mid ≤ high;
  * more competitors never raise the share, and unmapped shops lower it;
  * hourly values add up to the daily total, closed hours are zero, and restaurants peak at
    lunch or dinner;
  * missing data lowers confidence and widens the range, and the district fallback is wider than
    the city average;
  * each assumption moves the result in the expected direction;
  * implausible customers are logged without changing the number;
  * every value has a source or is marked ASSUMPTION;
  * cards, site forecasts and the 3D graph carry the same estimate.
* Top 5, synergy and PDF equality with the site forecast are covered by `test_recommendations.py`,
  `test_synergy.py` and `report_generator/tests/test_data_collector.py`.
* `tests/js/revenue-cards.test.js` covers the cards: range, confidence, disclaimer, "Why this
  number?", customers per day, busiest hours, no stars, no Crowd Density, and the side panel.
