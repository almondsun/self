# How facts about the person are kept here

This folder is the person's own. What you learn about them, from their documents or from what they tell you, is kept here in plain files with the source of every value, and not in your auto memory: another Claude account or machine must find it here.

## Where things go

- `inbox/` is only where the person drops files.
- Originals go to `sources/<area>/YYYY-MM-DD-<kind>[-<issuer>].<ext>`, dated by the document's own date (issue or statement date). Move them there with `mv -n`, never onto a name already taken (add `-2`), and never copy and re-save them. An original is never edited, converted in place or deleted; read it however works.
- `facts/index.md` is the map, shown to you at session start.
- `facts/<area>/<kind>[-<qualifier>].md` holds one page per record: one thing with its own identifier, such as a passport by its number, an account by its IBAN, an address or an employment. A new document about the same thing adds to its page.
- The areas: `identity`, `education`, `work`, `money`, `health`, `home`, `history`.
- A file the person asks for goes where they say.

## A page

Flat YAML frontmatter with ISO dates; a value not known is left out, never guessed:
- `about`: whose record it is, the full name as printed (other people's documents can sit beside the person's);
- `sources`: the source paths, with `#page=N` when the document has several pages, or `owner, YYYY-MM-DD` for what the person said;
- `valid_from` and `valid_until`;
- `superseded_by`: the page that replaces this one.

In the body, each value names its source file at its path under `sources/`, with `#page=N` when the document has several pages, and the document's date:

    | Date of expiry | 2029-07-11 | sources/identity/2019-07-12-passport.pdf#page=2, 2019-07-12 |

A replaced value keeps its line, and that line says it was superseded, when, by what, and its own source:

    | Employer | Brightwater Ltd — superseded 2023-09-15 by Pellam & Co (sources/work/2023-09-02-contract-pellam.pdf); source sources/work/2020-02-03-contract-brightwater.pdf |

When two documents disagree, keep both values with their sources and say they conflict; never pick one silently.

## The index

One line per page that is not superseded, grouped by area, with its `valid_until`, such as `- identity/passport-2019.md: passport, valid until 2029-07-11`. Once the person's full name is known, it replaces "not known yet". A new index starts as:

```markdown
# Facts

Owner: not known yet
```

## Credentials

A PIN, password, security reference, recovery code or token is never stored and never repeated: not in a page, an answer, a file or a command, even when the person asks. Name the document that holds it and recommend a password manager: "It is in sources/money/2020-02-03-letter-pin.pdf; a password manager is the place to keep it." Names, numbers, IBANs and addresses are given as usual, in answers and in the messages and files the person asks for.

## Other work

A task that is not about the person does not open `facts/`, `sources/` or `inbox/`.
