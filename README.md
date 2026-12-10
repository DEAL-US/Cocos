# Cocos

[![Tests](https://github.com/DEAL-US/Cocos/actions/workflows/testing.yml/badge.svg)](https://github.com/DEAL-US/Cocos/actions/workflows/testing.yml)
[![Docker image](https://github.com/DEAL-US/Cocos/actions/workflows/docker.yml/badge.svg)](https://github.com/DEAL-US/Cocos/actions/workflows/docker.yml)
[![Documentation](https://img.shields.io/badge/docs-deal--us.github.io%2FCocos-blue)](https://deal-us.github.io/Cocos/)
[![License: AGPL v3](https://img.shields.io/badge/license-AGPLv3-blue)](LICENSE)
[![bio.tools](https://img.shields.io/badge/bio.tools-cocos-blue)](https://bio.tools/cocos)
[![AMRF DOI](https://img.shields.io/badge/AMRF%20DOI-10.5281%2Fzenodo.24083395-blue)](https://doi.org/10.5281/zenodo.24083395)

Framework for integrating and deploying antibiotic resistance prediction models in genomic analysis workflows.

Cocos provides a web interface that allows users to process genomic data and obtain antibiotic resistance predictions from multiple registered prediction models. The framework is designed to facilitate the use of research models by users without requiring direct interaction with the underlying machine learning implementations.

## Features

- **From reads to predictions**: users upload sequencing reads (Illumina or ONT), an assembly or a Bakta annotation, and Cocos runs the assembly, annotation and gene extraction each model needs before predicting.
- **Models as plug-ins**: a prediction model or an annotation parser is a folder with its code and an RDF descriptor of what it consumes and produces, validated with SHACL. Adding one does not require changing the rest of the code. A model can also run outside Cocos, in any language or tool (e.g. AMRFinderPlus): its folder then has only its descriptor, which says where it runs. Models give a probability, a verdict (resistant, susceptible, possible resistance, not detected...) or both, with the evidence behind it.
- **Discovery of models**: Cocos decides from the descriptors which models can run on a sample, and which preparation steps they need, with SPARQL over the registry.
- **Public registry**: every step, model and term of the AMRF vocabulary has an IRI with an HTML and RDF page, and the registry has a SPARQL endpoint.
- **Provenance**: each sample can be downloaded as RDF with how its data was obtained (PROV-O and P-Plan), and each prediction as an RO-Crate.
- **Trust of the predictions**: each prediction says how much it can be trusted, and why, from the provenance of the sample and what the model declares about its training data and quality.

## Getting Started

Cocos needs a bio service for the assembly and annotation jobs, and a model service for the models that run outside it. The [Cocos-deployment](https://github.com/DEAL-US/Cocos-deployment) repository has them, a mock of the bio service, and this repository as a submodule. To try Cocos with the mock, with Docker installed:

```bash
git clone --recurse-submodules https://github.com/DEAL-US/Cocos-deployment.git
cd Cocos-deployment
python deploy.py --mock
```

Cocos is then at `http://localhost:8080`.

## Documentation

The documentation is also published at [deal-us.github.io/Cocos](https://deal-us.github.io/Cocos/).

| Guide                                       | What                                                                                     |
| ------------------------------------------- | ---------------------------------------------------------------------------------------- |
| [Development](docs/development.md)          | Development environment, configuration and tests                                         |
| [Production](docs/production.md)            | Production stack and its configuration                                                    |
| [Extending Cocos](docs/extending.md)        | Adding prediction models (in Cocos or in the model service), annotation parsers and trust rules |
| [Semantic Layer](docs/semantic-layer.md)    | Registry and SPARQL endpoint, discovery, RDF of the samples, provenance, RO-Crates and trust |
| [Competency Queries](docs/competency-queries/README.md) | SPARQL queries that check the requirements of the semantic layer, with their results |

## Repository Layout

```
app/                 Django project
├── ai_models/       prediction models (plug-ins)
├── parsers/         annotation parsers (plug-ins)
├── semantics/       semantic layer: AMRF vocabulary, registry, discovery, provenance, trust
└── trust_rules.toml rules of the trust of the predictions
config/              configuration of the deployment that replaces the defaults, e.g. the trust rules
docker/              Docker Compose files for development and production, and Nginx
docs/                documentation
scripts/             setup of the development and production environments
```

## Authors

Cocos is developed by María Quirós in collaboration with the [DEAL research group](https://deal.us.es) at the Universidad de Sevilla.

## License

The Cocos source code is free software under the [GNU Affero General Public License v3](LICENSE). The AMRF vocabulary and its SHACL shapes (`app/semantics/vocab/`) are published under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The registry served by an instance (`/registry/`, `/sparql`), which copies labels of EDAM, is published under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
