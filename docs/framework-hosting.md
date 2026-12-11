# Framework hosting

The canonical address is **https://docs.globallightcommons.org/**. Documentation,
the tutorial, builder, viewer, and registry are built together by `Publish framework
site` in `GlobalLightCommons/glc-framework`. The initiative website at
`globallightcommons.org` and dataset repositories remain separate.

| Route | Content |
| --- | --- |
| `/` and `/docs/` | Documentation overview (both preserve existing bookmarks and fragments) |
| `/docs/tutorial/` | Beginner tutorial |
| `/docs/` subpages | Standard, schemas, validation guidance, and examples |
| `/viewer/` | Interactive populated package viewer |
| `/builder/` | Metadata builder and its schemas |
| `/registry/` | Registry interface and verified `registry.json` |

## Build and deployment

`Publish framework site` runs on relevant main-branch changes, every 15 minutes,
and manual dispatch. Pull requests build and check the artifact without deploying.
The workflow reads its address from the repository's Pages configuration, so the
same build supports the custom domain and the default GitHub project URL.
Registry generation checks signed evidence with the `validation-archive` branch
as a read-only fallback. Evidence collection remains a separate workflow.

Jekyll preloads the Sass number-equality compatibility module because GitHub
Pages safe mode does not automatically load local plugins.

## Existing links

GitHub Pages redirects the framework's default project address,
`https://globallightcommons.github.io/glc-framework/`, to its custom domain.
Existing `/docs/`, `/builder/`, `/viewer/`, and `/registry/` paths remain available.
Old documentation paths such as `/profile/`, `/schemas/`, `/example-package/`,
`/tools/`, `/validate/`, `/organizing-datasets/`, and `/schema-4-temporal/` redirect
to the corresponding `/docs/` pages. `/tutorial/` also redirects to the tutorial.
Browser redirects preserve query strings and fragments. `/assets/` and `/example/`
remain directly available, including downloads and JSON resources.

`GlobalLightCommons/glc-dp-viewer` retains its history and serves compatibility
redirects at its default GitHub address. Its reusable workflow replaces HTML with
redirects and preserves raw assets and JSON. It must not publish redirects while
it still owns `docs.globallightcommons.org`, which would create redirect loops.
The separate builder and registry domains remain operational; this change does
not alter their Pages or DNS settings.

## Custom-domain transfer

The existing DNS CNAME for `docs` already points to `globallightcommons.github.io`.
No apex, email, nameserver, builder, or registry DNS changes are required.

1. Merge and verify the site changes, including the root-domain build and aliases.
2. Save both repositories' Pages settings for rollback. Remove the `docs` custom
   domain from `glc-dp-viewer` and assign it to `glc-framework` immediately afterward.
3. Run `Publish framework site` so its artifact uses the domain's root base path.
4. Check GitHub's domain and TLS status, and enforce HTTPS when available.
5. Verify the homepage, tutorial, tools, builder, registry, old documentation paths,
   example JSON, downloads, and redirects from the default framework address.
6. Run the legacy viewer workflow to replace its old HTML with redirects.

The transfer may briefly interrupt service while GitHub applies the domain and
new artifact. If domain assignment fails, restore the custom domain to the old
repository immediately. If the new deployment fails, restore the old domain
assignment and rerun its previous documentation workflow revision. Rebuild the
framework for its default URL before relying on its project-prefixed address.
Preserve the old repository and deployment history for rollback.

## Verification

`scripts/check_framework_site.py` checks routes, navigation, assets, registry
JSON, and example/schema resources. Unit tests cover root and project-prefix
layouts, overview aliases, canonical URL rewriting, and legacy redirects.

Reference: [GitHub Pages custom domains](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/about-custom-domains-and-github-pages).
