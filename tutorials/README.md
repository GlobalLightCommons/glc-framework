# Beginner tutorial

`beginner-data-package.qmd` is the maintained source for **Your first GLC data
package**, published at `/docs/tutorial/` on the combined ecosystem site. It is
linked from the ecosystem navigation, documentation overview, and framework home.

The tutorial introduces metadata and GitHub from first principles, states its
starting assumptions, and supplies learning milestones and checkpoints. It covers
file preparation, builder backups, dataset/file-group decisions, reusable templates,
recording paths, metadata-only submissions, GitHub validation, report interpretation,
registry review, and maintenance. There are no executable code chunks, and rendering
needs no R or Jupyter environment. The site assembly helper uses Python. Readers
need no Quarto installation.

## Render for review

Install Quarto 1.5.57 (the version used in framework CI), then run from the root:

```sh
python -c 'from pathlib import Path; from scripts.framework_site import render_tutorial; render_tutorial(Path("framework_out"))'
```

Open `framework_out/docs/tutorial/index.html`. The CSS, navigation, and Quarto
assets are embedded; practice downloads are copied alongside the HTML. Same-site
navigation expects the full framework output, or a server with that directory
layout. `render_tutorial` accepts an optional second argument for a Quarto
executable outside PATH, including the one bundled with RStudio.

The normal `framework_site.py assemble` step renders the tutorial automatically.
The framework workflow installs Quarto, watches `tutorials/**`, and checks the
rendered tutorial's links along with the rest of the site. Sources are rendered
in a temporary directory; generated artifacts do not modify the maintained source.

Use the render helper above for content previews too: it copies the canonical
`viewer/assets/css/glc.css` and `navbar.css` and generates the header from
`viewer/_includes/navbar.html`, embedding the real GLC logo. `tutorial.css` adds
only tutorial layout adjustments; `theme.scss` aligns Bootstrap defaults with
the site. This avoids maintaining a separate tutorial brand or navigation.

The practice CSVs are fictional. Their field notes justify the specific duplicate
and missing-value decisions; do not generalize those decisions without evidence.
They are a cleanup exercise, not a complete GLC study package. The existing
populated 4.0.0 example supplies a separate complete-package validation exercise.
Neither practice route should create a new registry listing.
