# Happyface 4

Happyface is a meta monitoring tool: it aggregates data from multiple services
and databases into a single status overview of a computing site. Docker Compose
runs nginx, the Django web application, the getData fetch loop, PostgreSQL and
Redis as dedicated services.

## Documentation

The full documentation is published at
<https://happyface.pages.etp.kit.edu/HappyFaceCore>. The source guide includes:

- [Development and production deployment](https://happyface.pages.etp.kit.edu/HappyFaceCore/deployment.html)
- [Automation and pipelines](https://happyface.pages.etp.kit.edu/HappyFaceCore/automation.html)
- [PostgreSQL major-version upgrades](https://happyface.pages.etp.kit.edu/HappyFaceCore/database-upgrade.html)
- [Writing analyses](https://happyface.pages.etp.kit.edu/HappyFaceCore/analysis.html)

## Analyses

The analysis modules live in a separate repository. On the development side
they are pulled in as a submodule; the public release mirror does not include
them. The mirror is a source release of the core application only: building
the Docker image and running the app require the analysis modules from the
separate repository.

## Releases

Public releases are distributed through a read-only mirror, tagged
`hf-mirror-4.<x>.<y>-YYYY.MM.DD`. Only release tags are published, and the
published content is filtered: no internal configuration, secrets or personal
information is included.

## Requirements

- Git with submodule support
- Docker with the Docker Compose v2 plugin (`docker compose`)
- npm when refreshing vendored browser assets

See the deployment guide for instructions.
