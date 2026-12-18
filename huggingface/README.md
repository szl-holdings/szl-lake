---
license: cc-by-4.0
language:
  - en
pretty_name: SZL Holdings Data Lake
tags:
  - agentic-ai
  - governance
  - provable-provenance
  - cosign
  - dsse
  - khipu
  - formal-verification
  - lean4
  - slsa
  - doi:10.5281/zenodo.19944926
size_categories:
  - n<1K
task_categories:
  - other
configs:
  - config_name: receipts
    default: true
    # Empty fixed-schema chains remain included; never infer a zero batch size.
    batch_size: 1000
    data_files:
      - split: train
        path: khipu/*_receipts.parquet
---
# SZL evidence lake

Governance evidence archive: attestations, SBOMs, doctrine snapshots, publication records and build provenance, in one versioned dataset.

| | |
|---|---|
| **Artifact** | Governance evidence archive |
| **Status** | Verify individual records |
| **Organization** | [SZL Holdings](https://huggingface.co/SZLHOLDINGS) · [GitHub](https://github.com/szl-holdings) |

[Source](https://github.com/szl-holdings/szl-lake) · [Pinned evidence](https://github.com/szl-holdings/szl-lake/blob/8826fdb5fa4de4cdab64c33ec22aacf793d0f564/huggingface/README.md) · [Files](https://huggingface.co/datasets/SZLHOLDINGS/szl-lake/tree/main)

## Layout

Read the receipt files at `khipu/*_receipts.parquet`. The source index also covers `keys/`, `papers/`, `quant/`, `trajectories/`, `LICENSE` and this card.

The publisher generates `lake_index.json` and `DATASET_PROVENANCE.json` for each publication. Pin the dataset revision before comparing records.

## Use in AI for science

Researchers comparing scientific AI workflows can use the lake's software-generated receipts to check how their pipelines handle missing observations. This supports the [Hugging Science community's](https://huggingface.co/hugging-science) focus on shared data formats and evaluation methods. Two teams can pin the same release and check whether their pipelines count the same observations before comparing rates.

In this [pinned snapshot](https://huggingface.co/datasets/SZLHOLDINGS/szl-lake/blob/52ba2528f41843b8077a6bd7c1af386b49299002/khipu/EMPTY_CHAIN_MANIFEST.json), three receipt files have identical bytes and zero rows. They contribute zero observations. A rate calculated from these three files alone has a zero denominator and should be reported as unavailable. Activity outside the archive remains unknown.

To reproduce the count using `huggingface_hub` and `pyarrow`:

```python
from hashlib import sha256
import json
from pathlib import Path

from huggingface_hub import hf_hub_download
import pyarrow.parquet as pq

def fetch(path):
    return Path(hf_hub_download(
        "SZLHOLDINGS/szl-lake", path, repo_type="dataset",
        revision="52ba2528f41843b8077a6bd7c1af386b49299002",
    ))

manifest = json.loads(fetch("khipu/EMPTY_CHAIN_MANIFEST.json").read_bytes())
for item in manifest["artifacts"]:
    file = fetch(item["path"])
    assert sha256(file.read_bytes()).hexdigest() == item["sha256"]
    rows = pq.ParquetFile(file).metadata.num_rows
    assert rows == item["rows"]
    print(item["path"], rows)
```

## Limits

A verified signature links a record to a signing key. A matching hash confirms the bytes against a trusted reference. Neither establishes the accuracy of the recorded claims.

## Personal data statement
- This card does not certify the absence of personal data in the files; treat contents as unvetted for PII.
- Personal contact details are redacted from this card. If you find personal data in this dataset, report it to the owner (GitHub @stephenlutar2-hash) and it will be removed.
