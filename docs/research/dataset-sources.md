# Dataset sources and licensing

## Current source

Phase 1 includes only locally generated synthetic interaction data. The generator writes `is_synthetic=true` on every event and a JSON provenance sidecar describing its seed and that an external license is not applicable. These rows are software fixtures for pipeline development, not observations about real learners and not research findings.

## Adding an external dataset

No external dataset is downloaded automatically. Before adding one, record its canonical source URL, release/version, retrieval date, license name and URL, citation, permitted research/commercial uses, redistribution rules, and any required attribution. Check whether derived/processed files and trained artifacts are covered by separate terms. Do not commit raw data unless its license explicitly permits repository redistribution and the project explicitly chooses to do so; the current `.gitignore` excludes local raw and processed artifacts.

When using learner records, document de-identification, consent or other lawful basis, access restrictions, retention, and re-identification risks. A public download or research use does not by itself authorize redistribution. Dataset acceptance requires a reviewed provenance manifest with a non-empty license field; the pipeline does not determine whether a license is legally sufficient.

## Candidate datasets for later review (not downloaded)

These are research leads only. Verify the current release, schema, citation, and terms at the source before use:

- [ASSISTments 2009-10 combined dataset](https://sites.google.com/site/assistmentsdata/home/2009-2010-assistment-data/combined-dataset-2009-10): the data page asks users to cite the specific dataset page and ASSISTments paper. The ASSISTments terms also restrict re-sharing and require user privacy protections; review and accept the current terms before access.
- [EdNet repository and license](https://github.com/riiid/ednet): the repository states Creative Commons Attribution-NonCommercial 4.0 International for research use. Non-commercial terms may rule it out for some project uses.
- [Junyi Academy dataset at PSLC DataShop](https://pslcdatashop.web.cmu.edu/DatasetInfo?datasetId=1198): review the current DataShop access terms and dataset citation before use. Secondary documentation reports a non-commercial restriction, which must be confirmed at the source.

No results in this repository are derived from those sources.
