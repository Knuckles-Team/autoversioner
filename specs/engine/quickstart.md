# AUTOVERSIONER-ENGINE — Quickstart

Run the hot-path proof, a bump through the command line:

```bash
python -m pytest tests/test_cli.py -q
```

Try it on a repository:

```bash
autoversioner check
autoversioner plan minor
autoversioner bump minor
```
