# Hormozi template

This folder is the whole look. Code lives once; the style is data.

- `style.json` — every tunable (font, size, colours, emphasis, safe zone, zoom
  cadence, shake, layout transition, SFX density).
- `build.py` — reads `edit.json` + `style.json` and writes a Hyperframes project
  (and optionally renders it).

```bash
.venv_edit/bin/python templates/hormozi/build.py \
  --edit path/to/edit.json \
  --source path/to/framed.mp4 \
  --out data/renders/my_clip \
  --render
```

The output uses the same paused timeline, local font and local SFX as the
product path (`composer.edit_document.build_edit_project`). Change only
`style.json` to restyle without touching code.

Slots for other looks:

- `templates/theo-von/style.json` — placeholder; fill it and rebuild.
- `templates/user/` — copy `style.example.json` to `templates/<name>/style.json`
  and select it with `--style <name>`.
