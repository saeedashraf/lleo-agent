---
name: timelapse
description: Create a satellite timelapse / animation of a place over time. Use when the user asks to "animate", "timelapse", "show change over time as a video/GIF", or watch construction, glacier retreat, deforestation, or coastline change. Wraps the animation tool with sensible defaults.
---

# Timelapse

## Steps

1. Resolve location and a month range (start_year/start_month → end_year/end_month).
   Keep ranges tight — every month is one frame and each frame is an Earth Engine job.
2. Warn the user it takes a few minutes and that the area is capped at 50×50 km.
3. Call `lleo_animation(location, start_year, end_year, start_month, end_month, fps)`
   (default fps 3).
4. If many months have 0 scenes (check `scenes_per_month`), suggest a cloudier-season
   adjustment or a wider monthly window.
5. Answer with the GIF + preview paths and how many scenes were composited.
