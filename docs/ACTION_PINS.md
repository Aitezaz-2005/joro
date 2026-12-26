# GitHub Actions pins

Each third-party action in `.github/workflows/ci.yml` is pinned to a full commit SHA. The workflow comment beside each pin names the version. SHAs were read with `git ls-remote --tags` on the upstream repositories. Dependabot (`github-actions` ecosystem) proposes updates weekly. When updating, change the SHA and the version comment together and update this table.

| Action | Version | Commit SHA | Used by jobs |
|---|---|---|---|
| `actions/checkout` | v7.0.1 | `3d3c42e5aac5ba805825da76410c181273ba90b1` | all |
| `actions/setup-node` | v7.2.0 | `8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce` | frontend, e2e, audit |
| `actions/setup-python` | v7.1.0 | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` | supabase |
| `actions/upload-artifact` | v7.0.2 | `cf430e030ddbb5b0abf93d22962f4752f3646cd9` | e2e |
| `astral-sh/setup-uv` | v10.4.2 | `36300bab3f61b84e19f32b6bd26b7897f3c7e951` | backend, audit |
| `gitleaks/gitleaks-action` | v3.0.0 | `e0c47f4f8be36e29cdc102c57e68cb5cbf0e8d1e` | secrets |
| `rhysd/actionlint` (download script, not an action) | v1.7.12 | `914e7df21a07ef503a81201c76d2b11c789d3fca` | workflows |

## Notes

- `actionlint` is installed with the upstream `scripts/download-actionlint.bash` from `rhysd/actionlint`, fetched at the pinned commit above, and installs version 1.7.12. The script does not verify a checksum.
- `gitleaks/gitleaks-action` uses the built-in `github.token` only. Repositories owned by a GitHub organization need a Gitleaks license key. Add it as a repository secret only if the repository moves to an organization (a later change; the current workflow reads no repository secret).
- `astral-sh/setup-uv` takes the Python version from the root `.python-version`. `actions/setup-node` and `actions/setup-python` read `.nvmrc` and `.python-version`.
