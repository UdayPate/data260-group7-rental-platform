# Labeling guide: the 50-request benchmark (spec 7.3.1)

You label **before** the system runs, using only `tests/evaluation/pool.json` (240 properties and their hosts)
and `tests/evaluation/requests.json` (50 requests). Do not look at the system's output, its code or the other
labeler's file.

## For every request

1. **Candidates:** only properties in the city the request names. Every property is available on any date.
2. **Hard requirements:** a property is suitable only if it meets **all** of these that the request states:
   - `capacity` ≥ the number of guests ("for 4")
   - `nightly_price` ≤ the budget ("under $250")
   - `rating` ≥ the minimum rating ("rating at least 4.2")
   - the property type, if one is named ("house", "studio" = apartment, "private room", ...)
   - **every** amenity named ("desk" = workspace, "laundry" = washer).
3. **Pick up to 10 suitable properties**, ranked best first for this guest. If fewer than 10 are suitable,
   list only the suitable ones (the list is shorter). Never list an unsuitable property.
4. **Rank by how well the stay fits the travel purpose** (the `purpose` field), using your own judgment:
   - **business:** a good place to work (workspace, wifi), a reliable host, good rating, sensible price.
   - **family:** room to spare (capacity and bedrooms above the minimum), kitchen, washer, parking, value for money.
   - **student:** low price first, then rating; basic comfort is enough.
   - **long_stay:** kitchen, washer and dryer, workspace, a reliable host, and the price (it is paid for many nights).
   - **Every purpose:** a verified host with a high response rate is safer. A property is **not** better just
     because it has more reviews; judge the rating and the facts.
5. **One-line reason** per pick: why it is at that position (e.g. "cheapest suitable, rated 4.7, verified host").

## Output

`labels_<a|b>.json`:

```json
{ "labeler": "a",
  "labels": { "q01": [ { "property_id": "pe_012", "reason": "workspace and wifi, $180, rated 4.8, verified host" }, ... ], ... } }
```

The order in each list is the rank (first = best). Every request id from `requests.json` appears once.
