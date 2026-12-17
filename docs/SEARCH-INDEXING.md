# Search indexing

The apex domain redirects to https://www.relativclips.com. Keep the sitemap,
robots sitemap directive, canonical links and structured data on that final host.
Use page metadata for client routes so nested account pages do not inherit
a public canonical. Keep private routes excluded and omit redirect aliases.

From frontend-next, run `npm run build` then `node scripts/check-indexing.mjs`.
After deployment, check https://www.relativclips.com/sitemap.xml and confirm
each listed URL returns 200 without following redirects. In Search Console,
submit the www sitemap and inspect affected public URLs after Google recrawls.
Redirect sources and intentional private exclusions can remain in the report.
