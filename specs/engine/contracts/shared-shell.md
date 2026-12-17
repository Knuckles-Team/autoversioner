# Shared documentation shell seam

Provider: pipelines PIPE-PAGES-R091
Consumer: autoversioner AUTOVERSIONER-ENGINE-R001.16

## Wire shape

- The pipelines Pages workflow builds this repository's `docs/` with the shared MkDocs shell, selected by the `shared_theme_enabled` input of the caller workflow.
- `mkdocs.yml` inherits the shell configuration and holds only the navigation, the site name and the repository address.

## Refusal codes

- The shell build refuses a configuration that redeclares the theme, the stylesheet list or the palette; the build exits 1.

## Authoritative types

The shell configuration `base.mkdocs.yml` in the pipelines repository. This repository holds no copy.

## Test vectors

`tests/test_contract.py` in this repository asserts that the workflow calls the shared Pages pipeline with the shared theme on.
