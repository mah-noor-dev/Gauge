# Lahore data acquisition and evidence register

Updated 28 November 2026. This register distinguishes a usable public source from a confirmed municipal dataset. Agency enquiries must be sent by the team; no enquiry or message has been sent by this implementation work.

## Two supported data routes

**Estimated open-data route:** select a small study polygon and use SWMManywhere to derive a hypothetical drainage network from roads, elevation and building/imperviousness proxies. Retain its original model, configurations, source artifacts and hashes. Pipes, invert levels, diameters and outfalls are estimates and need engineering review. Two general cases should use separate areas and independently recorded source coverage, rather than two labels for the same generated network.

**Supplied-model route:** upload a permitted self-contained SWMM `.inp`, or normalize supplied node/link/catchment records into the documented CSV/GeoJSON schema. Record provider, date, licence/permission, CRS, horizontal units, vertical datum, hydraulic units, missing values and assumptions. Native input preserves hydraulic lengths and catchment areas; a map is not a substitute for those attributes.

## Where the data comes from

| Need | Starting source | Access / actual status | What it establishes |
| --- | --- | --- | --- |
| Streets and waterways | [OpenStreetMap](https://www.openstreetmap.org/) via SWMManywhere/OSMnx | Public source; coverage varies by location | Road/waterway geometry, not surveyed underground drains |
| Elevation | [NASADEM on Planetary Computer](https://planetarycomputer.microsoft.com/dataset/nasadem) | Default generator source; live Lahore download blocked by certificate validation here | Regional surface terrain proxy; does not establish manhole inverts |
| Buildings | [Microsoft Global Building Footprints](https://github.com/microsoft/GlobalMLBuildingFootprints) | Public footprints; coverage and attribution must be checked | Estimated built-area/imperviousness proxy |
| Punjab/Lahore drainage GIS | [The Urban Unit](https://urbanunit.gov.pk/) | Drainage-related mapping was identified during research; usable raw hydraulic records and redistribution permission remain unconfirmed | Potential agency GIS, dependent on actual file/attribute delivery |
| Actual drain/manhole dimensions, invert/surface levels and outfalls | [WASA Lahore](https://wasa.punjab.gov.pk/) | Academic request needed; no delivered dataset is available in this repository | Potential real infrastructure records if supplied and permission allows |
| Observed rainfall / station metadata / IDF information | [Pakistan Meteorological Department](https://www.pmd.gov.pk/) | Academic request route; no delivered hourly/sub-hourly Lahore series is available in this repository | Observations or design inputs only after receipt, units and interval checks |
| Engineering validation models | [EPA SWMM](https://www.epa.gov/water-research/storm-water-management-model-swmm) official examples | Use permitted reference inputs and retain their origin | Solver/software validation, not Lahore municipal truth |
| Generator configuration and limitations | [SWMManywhere documentation](https://imperialcollegelondon.github.io/SWMManywhere/) | Adapter pinned to package 0.2.4 | Reproducible synthesis method, not surveyed accuracy |

Do not describe a portal listing as a downloaded dataset. Licence/permission applies separately to raw files, derivative models and redistribution. Keep large or restricted files outside Git.

## What to request from agencies

Use a supervisor-endorsed academic request identifying Gauge, the small study extent, intended research use and requested formats. Request node IDs, coordinates and CRS; surface and invert levels with vertical datum; link endpoints, lengths, diameters/section shapes, roughness if recorded; actual outfall location and condition; survey dates; missing-data definitions; permitted research and redistribution scope. For rainfall request station coordinates, timestamps/timezone, interval, intensity or depth units, missing flags, event dates and available IDF tables.

Begin with a 0.25–0.5 km² candidate area so inspection is tractable. A named locality alone is insufficient: save its actual polygon. Review source coverage and receiving water/outfall assumptions before committing to the two case studies.

## Record each source

Store a private source manifest with provider/URL, access date, permitted use, raw filename and SHA-256, spatial coverage, CRS/units/datum, resolution or time interval, missing fields, assumptions and transformations. Public Git fixtures need their own concise source README. The generator already retains output artifacts and hashes; agency receipts and licence documentation must be added when actually received.

On 2 December review agency responses; on 5 December make the data availability decision. Continue the software workflow with clearly labelled estimated/reference cases when real records are unavailable, while reporting the limitation. Never fill missing actual elevations/diameters with unlabelled invented values.

## Recorded generation attempts

- Lahore candidate bbox `[74.273,31.469,74.279,31.474]`: attempted; NASADEM remote-raster certificate validation failed. No successful live Lahore model was produced.
- Upstream cached Andorra inputs: SWMManywhere completed generation. The adapter engine-checked and transformed the actual output, then blocked its boundary errors (812 nodes, 786 links, 649 catchments; 304 geometry/extent errors). This is useful integration evidence and remains an unaccepted non-Lahore model.

The synthetic `examples/` files exercise software behavior only. They are not observations, municipal assets or an ML training dataset.


### Supplied target-laptop Lahore output

The owner supplied actual generated model artifacts after the Windows downloads completed. Source-native EPSG:32643 coordinates transform to the Lahore study area. Its 219 nodes, 178 links and 141 active catchments remain Estimated; underground asset locations and dimensions are model assumptions, not a municipal survey. The full extent is about 0.388 km² versus the original 0.316 km² rectangle. Native extent review retains original hydraulic input and offers an explicit area decision; no additional source download is needed for that draft. The private uploaded model is not committed to the public repository.
