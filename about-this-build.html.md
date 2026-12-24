# About this build

This documentation was built on **2026-12-24 05:19 UTC** from commit 66426ce on branch main, for **ov 0.1.15** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.15) is behind the latest release on PyPI (0.1.16): `pip install ov` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 66426ce4d0034c31fc5f57888abcd228a897b46e |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/ov         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/ov                                                                 |
| Run          | 51516356123                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 66426ce4d0034c31fc5f57888abcd228a897b46e (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme pydata_sphinx_theme) |
| accent        | #7e387b                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.1.16, newer than the documented version (0.1.15).

## Reproduce

```bash
git clone https://github.com/thorwhalen/ov && cd ov
git checkout 66426ce4d0034c31fc5f57888abcd228a897b46e
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
