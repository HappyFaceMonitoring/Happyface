# Happyface 4

Happyface is a meta monitoring tool: it aggregates data from multiple services
and databases into a single status overview of a computing site.

## Documentation

Setup, development and analysis guides are published at
<https://happyface.pages.etp.kit.edu/HappyFaceCore>.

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

- Docker
- docker-compose

See the documentation for instructions.
