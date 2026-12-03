# Releasing Freehand

## Required checks

Both the tag-triggered PyPI release and the manually triggered desktop release call
[the shared CI workflow](../.github/workflows/ci.yml) from the selected release commit. Publishing/packaging jobs
use `needs: checks`, so a failed or cancelled check prevents publication. They do not reuse a green result from a
different commit on `main`.

The shared checks include:

- macOS and Linux on Python 3.10 and 3.14: Python lint, JavaScript syntax, offline tests and a Linux wheel build;
- browser tests on Linux with Chrome required (missing Chrome fails rather than silently skipping the suite);
- standard-library runtime imports on Python 3.9;
- installation through `install.sh` on Linux;
- a clean desktop `npm ci`, `npm audit --audit-level=moderate` including build dependencies, and
  `npm run test:build-deps` to exercise the patched build libraries.

Desktop packaging also runs tests on each native build runner and repeats the dependency audit before building.
These checks use fake model providers; they do not need model API credentials. Real-provider compatibility checks
are a separate, optional nightly workflow and are not release gates.

## Desktop build dependencies

Use Node 22.12 or later, as required by the current Electron toolchain.

`desktop/package-lock.json` locks cross-spawn to a patched 7.x release for
[GHSA-ghv9-86vm-4v8m](https://github.com/advisories/GHSA-ghv9-86vm-4v8m).
The root `overrides` entry in `desktop/package.json` replaces only affected minimatch 7.x–11.0.0 dependencies with
patched 11.x for [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249).
Older, unaffected minimatch majors are not overridden: their export shape differs from modern versions.

The minimatch override crosses a major version because patched 9.x/10.x releases are not currently available.
`npm run test:build-deps` checks electron-builder's actual inclusion/exclusion filters and the glob API used by
`@electron/universal`, plus cross-spawn argument handling. It also checks the build configuration against the
builder schema and validates deb/RPM package metadata through FPM. Run it after any dependency update. Remove
the override when the upstream consumers use patched versions themselves. Do not run `npm audit fix --force` blindly:
it can select a different electron-builder major and change packaging/signing behaviour.

Dependabot checks npm dependencies in `/desktop` weekly. To reproduce the dependency checks locally:

```sh
cd desktop
npm ci
npm audit --audit-level=moderate
npm run test:build-deps
```

## Platform targets

- CLI and web: macOS and Linux, including Linux under WSL2. Native Windows: **coming soon**.
- Desktop: macOS Apple Silicon/Intel and Linux x64; the release matrix uses native macOS runners and Ubuntu 24.04.
  Linux outputs are AppImage, deb and x86_64 RPM (for Fedora). The Ubuntu runner installs `rpm` and `xz-utils`
  for RPM packaging. All three formats are kept as workflow artifacts and, when `publish` is enabled, uploaded
  to the draft GitHub release. This does not create a dnf repository. Other Linux distributions are not tested
  by this matrix; Linux ARM64 desktop packages and WSL2 desktop GUI builds are not covered.
  Native Windows desktop: **coming soon**.

A configured workflow is not evidence that a signed installer has shipped. See
[desktop/README.md](../desktop/README.md) for signing, notarization and update-feed requirements.

## Before publishing

1. Confirm the applicable Microsoft open-source, security, third-party and branding approvals with the maintainers.
2. Review the release diff, update the changelog and keep CLI/runtime/desktop release versions aligned.
3. In repository settings, configure the PyPI trusted publisher for `release.yml` and the `pypi` environment;
   restrict release-tag creation and configure any required environment reviewers. These settings are not created
   by the workflow files.
4. For PyPI, push the matching `vX.Y.Z` tag only when publication is intended. The workflow re-runs the shared
   checks, verifies the tag against the package version, builds and publishes.
5. For desktop, select the intended release ref in **Desktop release (explicit)**. Leave `publish` false for an
   artifact-only build; macOS builds always require signing and notarization credentials so unsigned macOS
   installers are not produced. Publishing also requires matching CLI/desktop versions and creates a draft GitHub
   release, not an automatic public announcement.
6. On clean target machines, verify installation, sign-in, a small task, interrupt/resume and uninstall. For desktop
   releases, also verify signatures/notarization and the update path before making installers public. For RPM,
   use a clean Fedora x86_64 machine to install with dnf, query the installed version with
   `rpm -q freehand-desktop`, launch from the application menu, upgrade and remove with dnf (see the
   [RPM instructions](../desktop/README.md#install-the-rpm-on-fedora)).

Do not treat local partial test results or dependency-audit success as a substitute for the complete release checks.
