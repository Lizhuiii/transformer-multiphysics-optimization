# Member A remaining-114 thermal handoff

This directory contains the GitHub-published index and per-file SHA-256 inventory for the Member B thermal handoff.

The 15 ZIP payloads are intentionally **not stored in GitHub**. Together they are about 1.06 GiB; project guidance keeps large FEM result archives on the group shared drive. The locally prepared archives are in:

`results/member_a_remaining114_handoff/`

Transfer those archives to the group shared drive for Member B, preserving each ZIP as-is. The per-package `package_sha256` values in `handoff_index.json` verify each archive. `handoff_manifest.csv` lists the original relative path, uncompressed size, and SHA-256 for every file included in the packages.

Each package preserves repository-relative paths and includes the frozen course contract, selected inputs, loss accounting, batch/collection/progress records, and up to eight samples. For every sample, the EM interface JSON, core-field NPZ, and copper JSON are kept in the same package. The large raw `fine/` solver directories are excluded.

The frozen contract is `../course_model_oneway_v1/contract.json`; the index also records the thermal conditions checked against the six accepted pilot manifests. No thermal conditions were redefined for this handoff. The 114-case batch remains an EM-source delivery: this handoff does not mark physical validation or thermal completion as passed.
