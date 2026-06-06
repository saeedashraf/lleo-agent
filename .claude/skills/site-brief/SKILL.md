---
name: site-brief
description: Produce a quick on-the-ground brief for a location — current weather plus nearby businesses / amenities. Use when the user asks "what's it like at / around X", planning a visit, or combining conditions with what's nearby.
---

# Site brief

A playbook that combines local context for a place.

## Steps

1. Resolve the location.
2. Call `lleo_weather(location)` for current conditions + forecast.
3. Call `lleo_business(location, keyword=...)` for relevant nearby places
   (pass the user's interest as the keyword, e.g. "coffee", "hotels").
4. Combine: lead with conditions, then the most relevant nearby options.
5. Include any output file paths (forecast chart, markers map).
