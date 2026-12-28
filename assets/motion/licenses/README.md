# Motion Asset Library — license provenance

This folder contains verbatim third-party license texts for non-original assets in
`assets/motion/`. Original RelatiV assets (`"license": "original"` in
`manifest.json`) need no third-party notice; see the `families` block in the
manifest for their description.

## Lucide icons (ISC + Feather MIT)

- Library: `lucide-static` **v1.96.0**
- Package: https://unpkg.com/lucide-static@1.96.0/package.json
- License source URL: https://unpkg.com/lucide-static@1.96.0/LICENSE
- Local copy: [`lucide-LICENSE.txt`](./lucide-LICENSE.txt) (copied verbatim; the
  file contains both the Lucide ISC license and the Feather MIT license for the
  listed derived icons)
- Icon source URL pattern: `https://unpkg.com/lucide-static@1.96.0/icons/<name>.svg`
  (the exact source URL for each icon is recorded in `manifest.json`)
- Copyright: Lucide Icons and Contributors (ISC); Feather portions © 2013-present
  Cole Bemis (MIT)

The SVG files under `assets/motion/icons/` were copied from `lucide-static` and
normalized only at the root element (explicit `width="24" height="24"`,
`viewBox="0 0 24 24"`, `fill="none"`, `stroke="currentColor"`, stroke attributes,
and a provenance comment). Path geometry was not altered.
