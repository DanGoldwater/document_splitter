# Document Splitter

Local-only Django utility for splitting a PDF into major document sections while preserving the original pages. It never uploads source files; the optional visual detector sends rendered page images to OpenRouter only when you explicitly select it.

## Run locally

1. Optionally configure AI visual detection: set `OPENROUTER_API_KEY` in your shell or `.env`.
2. Start the loopback-only server (and synchronize dependencies): `just run`.
3. Open `http://127.0.0.1:8000`, choose or paste the path to a local PDF, review the proposed boundaries, then select **Create split folder**.

The output is a unique sibling directory named `<source> — split` (then `(2)`, `(3)`, and so on). It contains page-preserving PDFs and `manifest.json`; no ZIP file is created. Work manifests, thumbnails, logs, and locks live under `.document-splitter/` next to the source PDF.

## Test

Run `uv run pytest -q tests`.

## Secret scanning

Gitleaks scans every push and pull request, including Git history. A pre-commit
hook checks staged changes before each commit; install it with `just install-hooks`
(the normal `just run` command installs it too). To scan staged changes and the
current branch history locally, install Gitleaks with `brew install gitleaks` and
run `just secrets`. Real credentials belong in the ignored `.env`; copy
`.env.example` to create it. If a credential is ever committed, revoke and replace
it first, then remove it from the affected Git history before sharing or merging
that history.

## Notes

- The server is intended for one trusted local user and must remain bound to `127.0.0.1`.
- AI model choices come from OpenRouter's current Models API and are limited to models advertising image input. Cached results are used when the API is unavailable.
- AI suggestions always require review. Failed AI batches are recorded in the job work directory and standard detection remains available.
