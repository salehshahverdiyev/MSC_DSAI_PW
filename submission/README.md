# T10 submission package

- [Research report](REPORT.md)
- [Defense guide and live commands](DEFENSE.md)
- [Presentation outline](PRESENTATION_OUTLINE.md)
- [Compact evidence inventory](results/inventory.csv)
- [Figure inventory and sources](results/figures/figure_inventory.csv)
- [Exact proposed staging paths](STAGING.txt)

The runnable source and tests remain in [t10/](../t10/). This directory holds
the report, defense materials, analysis scripts, and curated evidence. It
contains neither the full raw observations nor raw datasets. The result
manifest and original metadata are preserved byte for byte. The exact
measurement source, including the Python files that were untracked at run
time, is in `results/source-snapshot/`.

## Environment and datasets

Use Python 3.10 or later for the standard-library code. The final run used
**CPython 3.15.2, Windows 11**; the supplied figures used **Matplotlib 3.11.2**
on that interpreter. Install plotting dependencies in a virtual environment.
Platform and interpreter differences affect measured time and memory. A
compatible interpreter is required if a platform lacks a wheel for the
pinned plotting version.

**SNAP email-Eu-core.** Download the [official gzip](https://snap.stanford.edu/data/email-Eu-core.txt.gz)
from the [dataset page](https://snap.stanford.edu/data/email-Eu-core.html).
The loader reads gzip directly and preserves direction and self-loops. From
the repository root in PowerShell:

```powershell
New-Item -ItemType Directory -Force data/raw | Out-Null
if (!(Test-Path data/raw/email-Eu-core.txt.gz)) {
    Invoke-WebRequest https://snap.stanford.edu/data/email-Eu-core.txt.gz -OutFile data/raw/email-Eu-core.txt.gz
}
Get-FileHash -Algorithm SHA256 data/raw/email-Eu-core.txt.gz
```

Expected SHA-256 is
`4b47acdb80197b085fe63c819c357ae488131ee904ed93d1b219a68b0f9e245f`.
The archive is ignored by Git.

**Brainlinks.** The root `brainlinks.dat` is **already tracked** in this
repository. It is a supplementary simulated neural network. Its bytes match
the `brainlinks.dat` member of the official
[Quantware QNR15 archive](https://www.quantware.ups-tlse.fr/QWLIB/brainlinks.tgz).
The expected SHA-256 is
`553dcd4fa4d40fde2bfb1ac81a5a7abfaf34303bf4dc6346d031c24c893ebe9a`.
If a source-only evaluation copy omits it, obtain the archive from Quantware
and extract just that member to the repository root. Verify it with
`Get-FileHash -Algorithm SHA256 brainlinks.dat`. Redistribution permission
remains unverified. No additional copy is included here. Before sharing a
repository or Git history that contains it, seek permission from the rights
holder or supply a source-only export without the data or historical blob
and direct the reviewer to the official download. These are proposed
resolutions. The existing tracked file and history have been preserved.

**C. elegans.** Optional `data/raw/ssumlinks.txt` setup and checksum are
documented in [RUN.txt](../RUN.txt). It is absent in the verified checkout,
so its test skips. The final 14-workload experiment uses SNAP and Brainlinks.

## Reproduce the checks and plots

From the repository root:

```powershell
python -B -m unittest discover -s t10/tests -v
python -B -m t10.demo
python -B -m t10.real_demo --edges 40 --no-svg
python -B -m t10.benchmark --quick --modes all --output-dir benchmarks/results/reproduction-smoke
python -B submission/scripts/summarize_findings.py --run-dir submission/results
```

The numerical extract script runs from the compact tables. Complete raw
validation requires the original raw run and both dataset files. The
original files remain locally at `benchmarks/results/final/` (about 570 MB),
which is ignored. With the raw run available, use a fresh summary output
location and regenerate figures:

```powershell
python -B submission/scripts/validate_and_summarize.py --run-dir benchmarks/results/final --output-dir benchmarks/results/revalidated
python -m venv .venv
./.venv/Scripts/python.exe -m pip install matplotlib==3.11.2
./.venv/Scripts/python.exe -B -m t10.plot_results --input-dir benchmarks/results/final --output-dir benchmarks/results/reproduced-figures
```

The compact copies are sufficient for reading the report, inspecting the
figures, and rerunning the numerical extract. Figures 07, 08 and 10 require
selected observations from the raw joined latency file. The full plotting
command expects the validated run layout.

## Regenerate a raw run when necessary

A new benchmark run generates new measurements. Keep it separate from the
validated original. From the repository root with both datasets verified,
use the actual CLI:

```powershell
python -B -u -m t10.benchmark --workloads all --queues all --algorithms single,multi --modes all --warmups 2 --repetitions 5 --output-dir benchmarks/results/new-run/matrix
if ($LASTEXITCODE -ne 0) { throw 'Benchmark failed; inspect its output' }
'0' | Set-Content benchmarks/results/new-run/matrix.exit.txt
python -B submission/scripts/write_run_manifest.py --run-dir benchmarks/results/new-run
python -B submission/scripts/validate_and_summarize.py --run-dir benchmarks/results/new-run --output-dir benchmarks/results/new-run/summary
./.venv/Scripts/python.exe -B -m t10.plot_results --input-dir benchmarks/results/new-run --output-dir benchmarks/results/new-run/figures
```

For exact source reproducibility, run the matrix with the Python modules
from `results/source-snapshot/`. A clean current source copy that passes
the original module hash checks uses those same measurement modules.
The manifest helper checks the modules and dataset files against the new
run's own metadata, then copies the corresponding source into that run.
The release does not include the original raw files or claim byte-identical
latencies on a rerun.
