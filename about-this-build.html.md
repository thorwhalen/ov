# About this build

This documentation was built on **2026-12-24 05:33 UTC** from commit 433a883 on branch main, for **ov 0.1.17** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.17) is ahead of the latest release on PyPI (0.1.16): these docs describe unreleased code.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 433a88367695ddc392fcf55ee7848a0b5b1e41a8 |
| Branch              | main                                     |
| Tags at this commit | 0.1.17                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/ov         |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/ov                                                                 |
| Run          | 51518342700                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | eca13fc01a676de07bbb176ec11a9ae73c8fd1f6 (in the history of the built commit) |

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

Latest release: 0.1.16, older than the documented version (0.1.17).

## Reproduce

```bash
git clone https://github.com/thorwhalen/ov && cd ov
git checkout 433a88367695ddc392fcf55ee7848a0b5b1e41a8
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
