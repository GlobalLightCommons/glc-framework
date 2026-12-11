"""Replace legacy documentation HTML with redirects; preserve raw assets and JSON."""
import argparse
from pathlib import Path
from framework_site import DOC_ROUTES, redirect_page

CANONICAL = "https://docs.globallightcommons.org"


def redirect_legacy_docs(output):
    for path in output.rglob("*.html"):
        route = path.relative_to(output).as_posix()
        if route == "index.html":
            route = ""
        elif route.endswith("/index.html"):
            route = route[:-len("index.html")]
        if route.split("/")[0] in (*DOC_ROUTES, "tutorial"):
            route = "docs/" + route
        path.write_text(redirect_page(CANONICAL + "/" + route))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    redirect_legacy_docs(parser.parse_args().output)
