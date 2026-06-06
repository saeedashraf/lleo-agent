---
name: land-use-change
description: Analyze land-use / vegetation change for a place between two time points. Use when the user asks about land-use change, deforestation, greening/browning, urban growth, or "what changed" for an area over years. Chains the NDVI tool across two periods and interprets the difference.
---

# Land-use change

A playbook that turns "how did X change from A to B" into a clear answer.

## Steps

1. Resolve the location and the two years (resolve "today" to the current year).
2. Call `lleo_ndvi(location, start_year, end_year)`. (For a single year, the tool
   automatically compares year-1 vs year.)
3. Read the returned mean NDVI for each year and the change:
   - change > +0.02 → greening (vegetation gain)
   - change < -0.02 → browning (vegetation loss — possible deforestation/urbanisation)
   - otherwise → stable
4. If scene counts are low or the area looks cloud-dominated, iterate: widen the
   range or note low confidence.
5. Answer with the trend, the numbers, and the map + chart paths.

## Beyond NDVI

If the user wants burn severity (dNBR), built-up change (NDBI), or water extent
change, there is no dedicated tool — write the Earth Engine code on the fly using
`core/earth_engine.ensure_ee`, `core/geocoding.geocode`, and `core/outputs`, then
consider saving it as a new skill.
