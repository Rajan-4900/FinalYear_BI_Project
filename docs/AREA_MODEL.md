# Business-type model (area model)

**Question it answers:** "Would an area with these surroundings normally have a pharmacy (café, salon, …) within 1 km?"
It answers for 11 categories: *supported*, *unlikely* or *unsure*.

## Measured accuracy

Four cities (Mysuru, Coimbatore, Lucknow, Chandigarh) were kept out of training and out of every design
choice, then scored once: 218 areas × 11 categories = 2,398 answers.

| | Model | Always giving the most common answer |
|---|---|---|
| All answers | **80.0%** | 56.3% |
| Confident answers only (64% of them) | **90.1%** | 62.2% |

- Balanced accuracy over all answers (yes and no weighted equally): 75.9%.
- Confident "supported" answers were right 94.2% of the time, confident "unlikely" answers 88.9%.
- Confident accuracy per city: Mysuru 89.3%, Coimbatore 89.1%, Lucknow 89.1%, Chandigarh 92.5%.
- On the 10 development cities, leaving one out at a time: 81.4% overall, 91.5% confident.

Quote the 90.1% together with its condition: *"90% accurate on the 64% of answers where the model is confident;
80% overall"*. On its own it would be misleading.

## Data and method

- OpenStreetMap places (© OpenStreetMap contributors, ODbL), downloaded 28 December 2026: 14 cities, a 16 × 16 km square
  around each centre, and a grid of points 1.5 km apart. Areas with fewer than 10 mapped places within 1 km are left out.
- Inputs: counts of 22 kinds of place within 1 km and from 1 to 2 km. The category being asked about is hidden from the
  1 km counts, so the model cannot look up the answer.
- One logistic regression per category. "Confident" means a probability of at least 75% either way. This was fixed on the
  development cities. Clinics were dropped as a category because 94% of areas have one, which would inflate the score.
- The saved model is exactly the one tested, trained on the 10 development cities.

## Limits

- It learns what **is mapped**, not what **succeeds**. No sales or closure data is used.
- A missing place may be missing from the map rather than from the street. Kerala and Bengaluru are mapped far more
  fully than Ahmedabad, for example.
- Only large Indian cities were tested. Expect lower accuracy in small towns and villages.
- Nearby grid areas overlap slightly, so the 218 test areas are not fully independent.
- The order of suggestions (supported, with the fewest existing outlets first) is a rule of thumb and was not measured.

## Reproduce

```bash
python manage.py train_area_model                    # development score from the saved dataset (seconds)
python manage.py train_area_model --final            # also score the test cities and save the model
python manage.py train_area_model --osm-dir osm_raw  # download the cities again and rebuild the dataset
```

Changing settings after looking at the test cities would make their score meaningless; use new cities for that.
