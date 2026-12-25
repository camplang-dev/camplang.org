# camplang.org

Future Camp website source.

## Layout

- `content/` contains handwritten website content such as the home page,
  install page, and non-reference pages.
- `docs/` is reserved for website-facing documentation notes that are not
  generated reference content.
- `planning/` contains website planning and brand reference documents.
- `public/` is generated static output. It is ignored; CI should build and
  publish it.
- `tool/` contains the static-site build tooling, templates, styles, static
  assets, and ignored staging input.

## Building

`tool/build.sh` builds the site into `public/`. It reads the language guide from
the `docs` folder of the compiler's repository, which `CAMP_DEV_DOCS` names.

The API pages come from the JSON in `api-src/`. To write it again for a new Camp
release, run `tool/generate-api-docs.sh`; its first lines say what it needs.

The initial website is implemented with the Zola-based static-site build
described in `planning/CAMPLANG_ORG_WEBSITE_PLAN.md`.
