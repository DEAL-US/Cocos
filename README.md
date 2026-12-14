# Cocos

[![Tests](https://github.com/DEAL-US/Cocos/actions/workflows/testing.yml/badge.svg)](https://github.com/DEAL-US/Cocos/actions/workflows/testing.yml)
[![Docker image](https://github.com/DEAL-US/Cocos/actions/workflows/docker.yml/badge.svg)](https://github.com/DEAL-US/Cocos/actions/workflows/docker.yml)
[![Documentation](https://img.shields.io/badge/docs-deal--us.github.io%2FCocos-blue)](https://deal-us.github.io/Cocos/)
[![License: AGPL v3](https://img.shields.io/badge/license-AGPLv3-blue)](LICENSE)
[![bio.tools](https://img.shields.io/badge/bio.tools-cocos-blue)](https://bio.tools/cocos)
[![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25193013-blue)](https://doi.org/10.5281/zenodo.25193013)
[![AMRF DOI](https://img.shields.io/badge/AMRF%20DOI-10.5281%2Fzenodo.24083395-blue)](https://doi.org/10.5281/zenodo.24083395)

Bridging the gap between clinicians and developers in antimicrobial resistance (AMR) prediction with semantics.

Rule-based and machine learning models can predict AMR from the genome of a bacterial isolate earlier than laboratory tests, but they rarely reach the clinicians who could use them. Most are research prototypes that need bioinformatics skills to choose them, install them and prepare their input.

Cocos is an open-source web framework that closes this gap with Semantic Web technologies. Developers describe their models with [AMRF](https://w3id.org/amrf/), an application profile that reuses EDAM, NCBITaxon, ARO and PROV-O, and Cocos adds them as plug-ins without changing its core. Users upload the data of a sample, and Cocos offers the models that suit it, explains why the others do not, runs the steps that prepare their input, and records the provenance of each prediction and how far it can be trusted.

## Features

- **From reads to predictions.** Users upload sequencing reads (Illumina or ONT), an assembly or a Bakta annotation, and Cocos runs the steps each model needs before predicting. A prediction is a probability, a verdict (such as resistant or susceptible) or both, with the evidence behind it.
- **Models as plug-ins.** Each model is a folder with its code and a descriptor of what it needs and what it gives. Models can also run outside Cocos, such as AMRFinderPlus.
- **Discovery of models.** Cocos finds which models can run on a sample, and which steps they need, with SPARQL over the descriptors.
- **Public registry.** Every step, model and term of the AMRF vocabulary has an IRI with an HTML and RDF page, and the registry has a SPARQL endpoint.
- **Provenance.** Each sample can be downloaded as RDF that says how its data was obtained (PROV-O and P-Plan), and each prediction as an RO-Crate.
- **Trust of the predictions.** Each prediction says how much it can be trusted and why, based on the provenance of the sample and on what the model declares about its training data and quality.

## Getting Started

Cocos runs together with two services, one that assembles and annotates genomes and one that runs the models that live outside Cocos. The [Cocos-deployment](https://github.com/DEAL-US/Cocos-deployment) repository brings everything together. To try Cocos with Docker, clone it and start it with a mock of the first service, which answers at once with example results.

```bash
git clone --recurse-submodules https://github.com/DEAL-US/Cocos-deployment.git
cd Cocos-deployment
python deploy.py --mock
```

Cocos is then at `http://localhost:8080`.

## Documentation

The guides are in `docs/` and are also published, with search, at [deal-us.github.io/Cocos](https://deal-us.github.io/Cocos/). They cover Cocos itself. The bio service, the model service and the script that starts them are documented in [Cocos-deployment](https://github.com/DEAL-US/Cocos-deployment).

| Guide                                                   | What                                                                                            |
| ------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| [Development](docs/development.md)                      | Development environment, configuration and tests                                                |
| [Production](docs/production.md)                        | Production stack and its configuration                                                          |
| [Extending Cocos](docs/extending.md)                    | Adding prediction models (in Cocos or in the model service), annotation parsers and trust rules |
| [Semantic Layer](docs/semantic-layer.md)                | Registry and SPARQL endpoint, discovery, RDF of the samples, provenance, RO-Crates and trust    |
| [Competency Queries](docs/competency-queries/README.md) | SPARQL queries that check the requirements of the semantic layer, with their results            |

## Repository Layout

Cocos is a Django project that follows this structure:

```
app/                   Django project
├── core/              tasks, steps and the orchestration that chains them
├── conversion/        uploads, assembly and annotation of the samples
├── bioservice/        client of the bio service
├── prediction/        prediction runs and their results
├── semantics/         AMRF vocabulary, registry, discovery, provenance and trust
├── ai_models/         prediction models (plug-ins)
├── parsers/           annotation parsers (plug-ins)
├── home/              home page and user profile
├── notifications/     notifications and emails
├── templates/         HTML templates
├── static_src/        sources of the CSS (Tailwind)
└── trust_rules.toml   rules of the trust of the predictions
config/                files of a deployment that replace the defaults, such as the trust rules
docker/                Docker Compose files for development and production, and Nginx
docs/                  documentation
example_files/         example inputs to try Cocos
scripts/               setup of the development and production environments
CITATION.cff           how to cite Cocos
```

## Authors

Cocos is developed by María Quirós in collaboration with the [DEAL research group](https://deal.us.es) at the Universidad de Sevilla.

## Citing

To cite Cocos, use the metadata in [`CITATION.cff`](CITATION.cff), which GitHub also offers under _Cite this repository_. Each release is archived in Zenodo with its own DOI.

## License

- The source code is under the [GNU Affero General Public License v3](LICENSE).
- The AMRF vocabulary and its SHACL shapes (`app/semantics/vocab/`) are under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- The registry an instance serves (`/registry/`, `/sparql`) is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), the license of EDAM, because it includes EDAM labels.
