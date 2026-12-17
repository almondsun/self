# Working on self

- All repo text is in English. It holds no personal data: no one's facts, documents, names (other than the author's, in the licence and the marketplace) or home paths.
- Module names are one word.
- Keep to [the README's principles](README.md#principles): self is only glue, used and not maintained, and builds on almighty without copying it.
- A tool or module enters, changes ring or leaves only through [almighty's method](https://github.com/almondsun/almighty/blob/main/docs/method.md). Update [docs/radar.md](docs/radar.md) to match.
- Record each decision as a MADR in [docs/decisions/](docs/decisions/). Keep result tables out of the docs: git holds them.
- Working files toward a decision stay off `main`: before merging, follow [step 7 of the method](https://github.com/almondsun/almighty/blob/main/docs/method.md#7-merge).
- Before committing, run `tests/test-manifests`, `tests/test-shellcheck` and `tests/test-install`. Each one prints `OK`; `test-shellcheck` needs `shellcheck`.
