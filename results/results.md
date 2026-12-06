| Table | Method | Time (s) | Files before | Files after | Avg MB before | Avg MB after | Peak RSS MB |
|---|---|--:|--:|--:|--:|--:|--:|
| backblaze_iceberg_polars | rewrite_data_files | 181.7 | 1,030 | 3 | 0.36 | 93.84 | 5,254 |
| backblaze_iceberg_duckdb | rewrite_data_files | 116.9 | 1,030 | 3 | 0.36 | 88.21 | 3,880 |
| backblaze_delta_polars | sink_delta overwrite | 62.2 | 1,030 | 8 | 0.41 | 35.24 | 3,988 |
| backblaze_delta_duckdb | read + delta-rs overwrite | 53.2 | 1,030 | 3 | 0.41 | 113.22 | 6,040 |
