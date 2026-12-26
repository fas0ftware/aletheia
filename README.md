# Aletheia

![Version](https://img.shields.io/badge/version-0.1.0-blue)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
![License](https://img.shields.io/badge/license-MIT-green)

Give it a website, get back what to fix, in words the site's owner understands. Named after the Greek
spirit of truth. English and Turkish reports.

![A report for a made-up shop](docs/report.png)

*The shop in the picture is made up (`--demo`).*

## Start

```sh
git clone https://github.com/fas0ftware/aletheia && cd aletheia
python3 -m aletheia --demo                                   # a made-up shop, no network
python3 -m aletheia https://example.com --html report.html   # your site, as one file to send
```

| Option | |
|---|---|
| `--pages 50` | read at most this many pages |
| `--external` | also try links to other sites |
| `--lang tr` | report in Turkish |
| `--json` | findings for another program |
| `--min-score 80` | exit with 1 below this score, for CI |
| `--delay 0.2` | seconds between requests |

## What it looks at

| Area | Checks |
|---|---|
| **Links** | broken pages and files on the site (and where the link is), chains of redirects, missing pages that answer 200 |
| **Search engines** | titles, descriptions and main headings: missing, repeated, too long; noindex, robots.txt, sitemap |
| **Accessibility and phones** | page language, viewport, pictures without alt text, form fields without a label |
| **Security** | HTTPS and its redirect, certificate end date, HSTS, CSP, framing, nosniff, cookie flags, version numbers, mixed content |
| **Speed** | slow answers, very large pages, no compression |

Each kind of finding costs points once, however many pages have it: ten pages with one mistake are one thing to fix.

## Good manners

- Check only sites you own or were asked to check. It reads pages the way a visitor does and sends no attack:
  this is not a penetration test.
- One request at a time with a pause on the site itself (links to other sites: four at a time), `robots.txt` is obeyed, and it says who it is.
- Pages are read up to 3 MB, compressed ones too, so a hostile server cannot fill the memory.
- Text from the site is escaped in the report and in the terminal. Cookie values are never written down.

## Tests

```sh
pip install -r requirements-dev.txt
python -m pytest -q
```

## Roadmap

- Compare with the last report: what got fixed, what is new.
- Contrast and heading order.

## License

MIT
