# External deposit validation — pending

The software supplies a numerical comparison workflow. No real-deposit dataset or independent geologist sign-off has been supplied, so independent validation is not completed.

1. Obtain written authorization to use an anonymized real-deposit collar/survey/assay/lithology/CRS dataset. Record origin, owner permission, anonymization and laboratory QA/QC.
2. Agree with an independent geologist on domains/fault assumptions, units, composite support, grid/sub-block geometry, covariance, search, top cuts, density and tolerances **before** testing.
3. Obtain reference outputs from an independently run, identified software/version or reviewed calculation. Do not export Rainymine results and call them an independent reference.
4. Import and save the Rainymine `.rmine` project, retaining input provenance and model run SHA256.
5. Export reference block centres/grades as UTF-8 `x,y,z,grade` CSV (all blocks, unique coordinates, same CRS/units/support). Optional `dx,dy,dz,density,domain` columns enable dimension/attribute checks and derived volume/tonnage/contained-metal summaries. Missing geometry/density is not invented. Empty grade is NULL, distinct from zero. This does not check mesh overlap, rotated orientation, full topology, reserves or engineering.
6. Run the External Benchmark ribbon action, or `python scripts/compare_reference.py project.rmine reference.csv --output review.html`. Explicit `--density` supplies a fallback t/m³ only when agreed by the reviewer. Review complete coverage, dimension/domain mismatches, totals, grade errors, tolerances and missing/unestimated blocks. Numeric agreement alone does not establish geological validity. See [workflow scope](PRODUCTION_FOUNDATIONS.mn.md).
7. Have the independent reviewer document remaining differences, review provenance, geometry/tonnage, sensitivities and sign/date their report outside the software. Archive the exact source/reference files and hashes with it.

Required evidence remains: authorized real-deposit data, independent reference, agreed tolerances, reviewed results and signed reviewer report. Synthetic tests in this repository are development controls, not independent deposit certification.

## Reviewing discrepancies

The desktop comparison groups each inventory separately when the reference supplies a domain column. Each domain row reports both sides and model-minus-reference differences. A missing density or geometry leaves dependent tonnage and mass-weighted grades unavailable. Review the unmatched IDs and reference centres before drawing conclusions from totals. Two reference centres claiming the same model block are both flagged. The optional 3D view shows model-side blocks only, with attribute failures taking priority over grade discrepancies. Inspect the per-row checks for simultaneous failures. The report does not validate the origin or independence of an imported file.

## Declared CRS and grade units in block references

Both External Benchmark and external block geometry comparison accept two optional CSV columns, `crs` and `grade_unit`. Include both on every row with the same nonblank values, for example:

```csv
x,y,z,dx,dy,dz,grade,crs,grade_unit
500005,5300005,95,10,10,10,1.2,EPSG:32648,%
```

The desktop actions and CLI compare these declarations with the saved project's CRS and grade unit. pyproj checks CRS equivalence (EPSG or equivalent WKT) and requires a two-dimensional projected metre CRS with east/north axes. Units must match exactly (`%`, `ppm` or `g/t`). Invalid, inconsistent or mismatching declarations stop the comparison before centre matching. No coordinates or grades are silently converted. Resolve the difference with the reviewer before retrying. Verify vertical datum, Z units, orientation and support separately.

Reports distinguish `reference_metadata.status = matched_declared` from `unverified`. Older CSV files without either column retain their numerical comparison and CLI exit-code behaviour, but the report explicitly identifies the missing declarations and the External Benchmark desktop action shows REVIEW. A numerical pass on an unverified file is insufficient for acceptance. Even matching declarations do not demonstrate accurate source metadata, independent provenance or deposit validity. The CP validation pack retains its separate metadata checks.

The existing pinned [pyproj 3.7.1](https://pyproj4.github.io/pyproj/3.7.1/api/crs/crs.html) dependency is reused. No new package or conversion engine is required. For redistribution, retain the [pyproj license](https://github.com/pyproj4/pyproj/blob/3.7.1/LICENSE) and [bundled PROJ license](https://github.com/pyproj4/pyproj/blob/3.7.1/LICENSE_proj); verify the final package's third-party notices before commercial release.
