# Style templates

A look is `templates/<name>/style.json`; the builder (`composer.edit_document`)
reads it and never hard-codes a font, colour or cadence.

- `hormozi/` — required preset (see `template.md`).
- `theo-von/` — slot, fill `style.json` and add a note.
- `user/` — example for user presets: copy `style.example.json` to
  `templates/<name>/style.json`.

Style files are merged over `composer.style.DEFAULT_STYLE`, so a preset may set
only what differs. Fonts resolve from `backend/assets/fonts/`; missing files fall
back to the system sans-serif with a warning in `render.config.json`.
