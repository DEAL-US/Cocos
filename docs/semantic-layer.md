---
title: Semantic Layer
nav_order: 5
---

# Semantic Layer

Cocos describes in RDF the processing steps and prediction models it offers, as well as the data that each sample has, and uses those descriptions to decide which models can be applied to a sample and which steps must run first. This page explains the AMRF profile behind those descriptions, how the discovery uses them, the public registry, and what Cocos records about each sample. The code is in `app/semantics/`.

```
app/semantics/
├── vocab/          the AMRF vocabulary, its SHACL shapes and the reused ontology terms
├── registry/       the registry of steps and models, and its RDF graph
├── discovery/      which models can run on a sample
├── sample.py       the RDF description of a sample
├── provenance.py   how the data of a sample was obtained
├── trust.py        how much each prediction can be trusted
├── rocrate.py      predictions as RO-Crates
├── flow.py         the data flow drawn on the registry page
└── validation.py   SHACL validation of descriptors and samples
```

## The AMRF Application Profile

AMRF is the application profile that Cocos uses to describe samples, processing steps and models. Instead of defining a new ontology, it reuses terms of existing vocabularies and adds SHACL shapes that say what each description must contain.

Cocos writes the description of each sample when it is uploaded and generates those of the steps from their code, so only the descriptions of models are written by hand, by their developers (see [Extending Cocos](extending.md#2-write-the-descriptor)).

### Reused Vocabularies

| Vocabulary     | Prefix                | Used for                                                                                       |
| -------------- | --------------------- | ---------------------------------------------------------------------------------------------- |
| schema.org     | `schema:`             | Samples and their data, and models and steps as software, with their files and how to run them |
| Bioschemas     | `bioschemas:`, `bsc:` | Profiles for tools and for their inputs and outputs                                            |
| EDAM           | `edam:`               | Operations, kinds of data and formats                                                          |
| NCBITaxon      | `obo:NCBITaxon_`      | Organisms of models, samples and training data                                                 |
| ARO            | `obo:ARO_`            | Antibiotics and classes of antibiotics                                                         |
| NCIt           | `obo:NCIT_`           | Sequencing technologies, sample sizes and the verdicts of predictions                          |
| PROV-O, P-Plan | `prov:`, `p-plan:`    | How each sample, prediction and training dataset was obtained, and the plan of steps           |
| DQV            | `dqv:`                | Quality measurements of models, and the trust of each prediction                               |
| STATO          | `obo:STATO_`          | Performance metrics, such as the F1 score                                                      |
| Web Annotation | `oa:`                 | The trust level of each prediction and its evidence                                            |
| IAO            | `obo:IAO_`            | What measurements, files, results and trust are about                                          |

Most values are ontology terms rather than text, so Cocos can reason with their hierarchies. For example, a model for Enterobacterales applies to _E. coli_, and a step that accepts JSON accepts a Bakta JSON file.

### Own Terms

AMRF defines only two terms, for things that none of the reused vocabularies covered.

| Term                        | What                                                       | Why                                                                                                                       |
| --------------------------- | ---------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| `amrf:predictsResistanceTo` | Links a model to each antibiotic it predicts resistance to | IAO _is about_ only says that a model concerns an antibiotic, and ARO relates genes to antibiotics, not models |
| `amrf:BaktaJSON`            | The JSON output of Bakta                                   | EDAM only has generic JSON, so a parser of Bakta JSON would be offered any JSON file |

Both terms have been proposed to the communities of the vocabularies they extend. CARD has confirmed that ARO will add a relation equivalent to `amrf:predictsResistanceTo`, and `amrf:BaktaJSON` has been proposed to EDAM. Each term will be deprecated in favour of the official one once it is published, so that AMRF keeps depending on community vocabularies rather than on its own.

### Shapes

The SHACL shapes (`vocab/shapes.ttl`) check that each description is complete, for example that every model declares at least one antibiotic and one organism. OWL axioms could not do this, because in OWL a missing value is simply unknown rather than an error.

The shapes do not list the allowed terms. They check that each EDAM, ARO and NCBITaxon term is under the right root of its ontology, with the hierarchy that `fetch_terms` stores in `vocab/terms.ttl`. Any valid term is therefore accepted, including new ones.

The diagram shows what the shapes require of samples, steps and models. All of them describe their data with the same EDAM terms. That is what lets Cocos match the data of a sample with the inputs of a model, and the outputs of one step with the inputs of the next (the dashed arrows).

![UML class diagram of the AMRF application profile: samples, processing steps and models](figures/amrf-descriptions.svg)

## Discovery

The discovery decides which models can be applied to a sample (`semantics.discovery`). It works only with the RDF descriptions of the sample, the steps and the models, through SPARQL. No rule about which model needs which data is written in the code.

For each model, the sample is in one of three states.

| State        | Meaning                                                                                                                                                                       |
| ------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Ready        | The sample has every input of the model                                                                                                                                       |
| Reachable    | Some steps, such as assembly or annotation, can produce the missing inputs. The discovery says which ones                                                                     |
| Incompatible | The model cannot be applied, and the discovery says why. No steps produce its inputs, it is not for the organism of the sample, or it predicts none of the chosen antibiotics |

Data and organisms are compared through the hierarchies of EDAM and NCBITaxon. When several ways of preparing the inputs are possible, the discovery chooses the shortest one. Among those, it prefers the one that recomputes the least data and sends the fewest jobs to the bio service.

The prediction page shows these states for the selected sample. When the user predicts, Cocos adds the steps the models need to the plan of the sample, only once even if several models share them, and then runs the predictions. If a step fails, the predictions that depended on it are cancelled.

The discovery also avoids repeating what is bound to fail. When a step fails because of its input, such as a corrupt file or data a tool rejects, it is not planned again on the same file with the same software. Failures that may not happen again, such as a lack of memory or an unreachable service, are retried.

## Public Registry and SPARQL Endpoint

The public registry holds the steps, the models, the AMRF vocabulary and its shapes. The samples and data of the users are never part of it, to protect their privacy. Every IRI of the registry has a page on the server. The IRIs under `https://w3id.org/cocos/` and `https://w3id.org/amrf/` redirect to it, so they keep working if the deployment moves. Each version of AMRF has its own IRI, such as `https://w3id.org/amrf/0.2.0`, and earlier versions point to their archive in Zenodo.

| Path                           | What                                                                       |
| ------------------------------ | -------------------------------------------------------------------------- |
| `/registry/`                   | Every step and model, and their data flow                                  |
| `/model/<name>`, `/step/<key>` | One model or step, with its inputs and outputs                             |
| `/amrf/`, `/amrf/<term>`       | The AMRF vocabulary and its terms                                          |
| `/amrf/shapes`                 | The AMRF SHACL shapes                                                      |
| `/sparql`                      | Read-only SPARQL endpoint over the registry                                |
| `/registry/query`              | A query editor ([YASGUI](https://github.com/rdfjs/Yasgui)) on the endpoint |
| `/.well-known/void`            | The [VoID](https://www.w3.org/TR/void/) description of the registry        |
| `/registry.ttl`                | The whole registry as a Turtle file                                        |

Browsers get HTML. RDF clients get the format they ask for in their `Accept` header, or the one named with `?format=`.

| Format    | `Accept`                | `?format=` |
| --------- | ----------------------- | ---------- |
| Turtle    | `text/turtle`           | `ttl`      |
| JSON-LD   | `application/ld+json`   | `jsonld`   |
| RDF/XML   | `application/rdf+xml`   | `rdf`      |
| N-Triples | `application/n-triples` | `nt`       |

```bash
curl -H "Accept: text/turtle" http://localhost:8080/model/base_bakta_50       # one model, in Turtle
curl "http://localhost:8080/registry/?format=jsonld" -o registry.jsonld        # the whole registry, in JSON-LD
```

RDF libraries send the `Accept` header themselves, so in Python `rdflib.Graph().parse("http://localhost:8080/registry/")` is enough.

The registry page draws its **data flow**, a graph of the kinds of data, the steps and the models, with an arrow from each kind of data to every step or model that can use it, and from each step to what it produces. It is built with the same matching as the discovery, so it shows the paths the discovery can take. Selecting a box highlights everything that leads to it and everything it leads to.

### The SPARQL Endpoint

The endpoint follows the SPARQL 1.1 protocol, with `GET` or `POST`, and can be called from other websites. The prefixes `schema:`, `edam:`, `obo:`, `bsc:`, `amrf:` and `rdfs:` are predefined. For example, the models and the antibiotics they predict:

```bash
curl -G http://localhost:8080/sparql --data-urlencode 'query=
SELECT ?model ?antibiotic WHERE {
  ?model schema:featureList edam:operation_3482 ; amrf:predictsResistanceTo ?drug .
  ?drug rdfs:label ?antibiotic .
}'
```

| Query                   | Results                                         |
| ----------------------- | ----------------------------------------------- |
| `SELECT`                | JSON (default), XML or CSV                      |
| `ASK`                   | JSON (default) or XML                           |
| `CONSTRUCT`, `DESCRIBE` | Any of the RDF formats above, Turtle by default |

The endpoint only reads. It refuses updates, `SERVICE` and `GRAPH` patterns, queries longer than 10,000 characters, and queries that take more than 10 seconds or give more than 10,000 rows.

The endpoint and the registry also describe themselves. A `GET` to the endpoint with no query returns its [SPARQL Service Description](https://www.w3.org/TR/sparql11-service-description/), and the registry is described as a `void:Dataset` (`https://w3id.org/cocos/registry/`) with its license, its endpoint, where to download it, the vocabularies it uses and its size. This VoID description is part of the registry, so it can be queried like the rest.

## Sample Descriptions

Each sample has a **data flow** page (`/processes/<id>/flow/`), linked from its page. It shows the data flow of the registry with the data the sample has, the state of each step and model, and which models are ready, need preparation or are not available.

From that page, the owner of the sample can download its description in RDF, for use in other tools. Samples are not part of the registry, so they cannot be queried through the SPARQL endpoint, but the owner can also request the description directly from its address, while logged in.

```
GET /processes/<id>/rdf/                   Turtle
GET /processes/<id>/rdf/?format=jsonld     JSON-LD, or another format of the table above
```

The sample is a `schema:Dataset` with the organism chosen by the user (`schema:taxonomicRange`) and its data as `schema:DataDownload` parts. Its data are the files the user uploaded and the outputs of completed tasks. Each part has its role (such as `reads`, `assembly` or `genes`), the same EDAM terms as the inputs of steps and models, a link to download it and its SHA-256.

The genes are not a file, since Cocos keeps them in its database. They are an EDAM _Gene report_ with no format and no download link.

The tests check that the descriptions of samples, including their provenance, conform to the AMRF shapes.

### Provenance

The description also says how the data of the sample was obtained, with [PROV-O](https://www.w3.org/TR/prov-o/) and [P-Plan](https://www.opmw.org/model/p-plan/).

| What         | How it is described                                                                                                              |
| ------------ | -------------------------------------------------------------------------------------------------------------------------------- |
| Each task    | A `prov:Activity` with its status, when it started and ended, the data it used and generated, and the step or model it ran       |
| Failed tasks | Kept as part of the history of the sample, with their error                                                                      |
| Software     | The tools and models it used, with their versions, as `prov:SoftwareAgent`s linked to their [bio.tools](https://bio.tools) entry |
| Databases    | `prov:Entity`s used by the activity, identified by their DOI when they have one                                                  |
| Weights      | `prov:Entity`s used by the prediction, identified by their SHA-256                                                               |
| User         | An anonymous `prov:Person` per sample. Who the user is never appears                                                             |
| Plan         | A `p-plan:Plan` with the steps Cocos decided to run and their order. A step with no activity was cancelled                       |
| Results      | One `prov:Entity` per antibiotic, with its verdict as its type, its probability if it has one, and the evidence it comes from    |

The verdicts are terms of [NCIT](https://obofoundry.org/ontology/ncit.html).

| Verdict                         | NCIT term                                                       |
| ------------------------------- | --------------------------------------------------------------- |
| Resistant                       | `NCIT:C85562`, Antimicrobial Resistance Result                  |
| Susceptible, increased exposure | `NCIT:C85560`, Antimicrobial Intermediate Susceptibility Result |
| Susceptible                     | `NCIT:C85563`, Antimicrobial Susceptibility Result              |
| Possible resistance             | `NCIT:C206382`, Presumptive Positive                            |
| Not detected                    | `NCIT:C191300`, Not Detected                                    |

The diagram shows these resources, what the AMRF shapes require of them and the [trust](#trust-of-the-predictions) of the predictions.

![UML class diagram of the provenance and trust that Cocos records for a sample](figures/amrf-provenance.svg)

For example, this query over the description of a sample finds which software produced its genes, through which steps.

```sparql
SELECT ?step ?software ?version WHERE {
  ?genes schema:name "genes" ; prov:wasGeneratedBy/(prov:used/prov:wasGeneratedBy)* ?activity .
  ?activity schema:name ?step ; prov:wasAssociatedWith ?agent .
  ?agent a prov:SoftwareAgent ; schema:name ?software .
  OPTIONAL { ?agent schema:softwareVersion ?version }  # not every service reports it
}
```

And this one finds the antibiotics the sample is resistant to, the model that said so, and the genes behind each verdict.

```sparql
SELECT ?antibiotic ?model ?gene WHERE {
  ?result a obo:NCIT_C85562 ; obo:IAO_0000136 ?antibiotic ; prov:wasGeneratedBy/prov:wasAssociatedWith ?model .
  FILTER STRSTARTS(STR(?model), "https://w3id.org/cocos/model/")
  OPTIONAL { ?result prov:wasDerivedFrom+ ?evidence . ?evidence schema:name ?gene }
}
```

The [Competency Queries](competency-queries/README.md) have more queries, with their results for an example sample.

### Predictions as RO-Crates

Each completed prediction can be downloaded as an [RO-Crate](https://w3id.org/ro/crate), with the _RO-Crate_ button next to its CSV. The crate is a zip with every file of the steps that led to the prediction, the RDF description of the sample, and an `ro-crate-metadata.json` that follows the [Process Run Crate](https://w3id.org/ro/wfrun/process/0.5) profile. Tools such as WorkflowHub or Zenodo can read it.

In the crate, each step that led to the prediction is a `CreateAction`, with the software that ran it, what it used and what it generated. The crate has no license, since the data belongs to the user. The tests check the crates with `roc-validator`.

### Trust of the Predictions

Cocos judges how much each prediction can be trusted, from the provenance of the sample and from what the descriptor of the model says. It does not store the judgement but computes it each time, so it always reflects the current rules.

Each rule judges one piece of evidence as _for_ (it supports the prediction), _caution_ or _serious_. The prediction gets the level of its worst piece of evidence, _High_, _With reservations_ or _Low_. A rule that does not apply, such as one about quality for a model with no `quality.ttl`, gives no evidence.

| Rule                  | Evidence                                                                                               |
| --------------------- | ------------------------------------------------------------------------------------------------------ |
| `species`             | The organism of the sample is one the model was built for. An unknown organism is a caution            |
| `antibiotic_isolates` | Isolates with a known susceptibility to the antibiotic in the data of the model                        |
| `class_balance`       | Percentage of resistant isolates for the antibiotic, neither too low nor too high                      |
| `species_isolates`    | Isolates of the organism of the sample for the antibiotic                                              |
| `model_quality`       | F1 score of the model                                                                                  |
| `same_annotation`     | The input was annotated with the same software and database as the training data                       |
| `weights`             | The weights used for the antibiotic are the ones the model declares                                    |
| `annotation_origin`   | Cocos knows which software annotated the input, which it does not when the annotation was uploaded     |
| `inferred_from_class` | The verdict is about the antibiotic itself, not inferred from what the tool found for its class        |
| `not_detected`        | The tool found a known determinant. Finding none is a caution, since it is not the same as susceptible |

The thresholds and texts of the rules are in `app/trust_rules.toml`, so they can be changed without code (see [Trust rules](production.md#trust-rules)). To write a new rule, see [Add a Trust Rule](extending.md#add-a-trust-rule).

In the prediction matrix, each result has a badge with its level, and clicking it lists the evidence for and against. In the RDF of the sample, the trust of each result is a `dqv:QualityAnnotation` with the level and each piece of evidence, with its rule and its judgement.
