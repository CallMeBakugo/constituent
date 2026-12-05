# Offline lookup coverage

The lookup key is the selected two-letter state and the five-digit ZIP, including leading zeroes. A ZIP Code Tabulation Area (ZCTA) is a Census approximation of a postal delivery area. Some ZIPs have no ZCTA. The app keeps every district or local jurisdiction with a positive land-area overlap in the selected state. A single intersection is an estimate. Multiple candidates require the user to choose. An absent ZIP also permits manual House district selection.

The federal index uses the 119th congressional districts. State legislative intersections use the published 2022 state legislative boundaries. County and place intersections use the 2020 geography. New boundaries, special elections and vacancies can change the answer. Home labels candidates and supports a separately confirmed exact-address request. The state roster snapshot was retrieved December 5, 2026. Coverage includes 50 states, DC and Puerto Rico. Local contact coverage varies by jurisdiction. [Census relationship files](https://www.census.gov/geographies/reference-files/time-series/geo/relationship-files.2020.html) · [Open States public officials and CC0 license](https://github.com/openstates/people)

To rebuild the two indexes, use a scratch directory. Download the national files from the Census relationship page and give them the following local names.

| File on census.gov | Local name |
| --- | --- |
| tab20_cd11920_zcta520_natl.txt | zcta-cd119.txt |
| tab20_zcta520_county20_natl.txt | zcta-county.txt |
| tab20_zcta520_place20_natl.txt | zcta-place.txt |
| tab20_sldl202220_zcta520_natl.txt | zcta-sldl.txt |
| tab20_sldu202220_zcta520_natl.txt | zcta-sldu.txt |

Place each Open States current roster CSV under `state-rosters/<lowercase state>.csv` in the scratch directory. The source pattern is `https://data.openstates.org/people/current/<state>.csv`. The bundled zip-offices resource includes SHA-256 hashes of the input CSVs under `source_hashes`. Upstream current roster URLs can change. The released snapshot retains the public office fields used by the app.

```sh
python tools/build_zip_index.py "$scratch/zcta-cd119.txt" src/constituent/zip-districts.json.gz
python tools/build_local_zip.py "$scratch" src/constituent/zip-offices.json.gz
```

Both builders check the Census input hashes. To update a vintage, review the new boundaries and update the pins and displayed vintage together.
