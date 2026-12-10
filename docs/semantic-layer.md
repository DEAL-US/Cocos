---
title: Semantic Layer
nav_order: 5
---

# Semantic Layer

Cocos describes what it can do, and what each sample has, in RDF, and uses those descriptions to decide which models can run on a sample. The code is in `app/semantics/`:

```
app/semantics/
├── vocab/          amrf.ttl (the AMRF vocabulary), shapes.ttl (SHACL shapes), terms.ttl (reused ontology terms)
├── registry/       what Cocos offers: the steps (generated from the code), the plug-in descriptors
│                   and the registry graph that joins them with the vocabulary and terms.ttl
├── validation.py   SHACL validation of descriptors and samples against shapes.ttl
├── sample.py       the RDF description of a sample
├── flow.py         the registry as a data flow, drawn on the registry page
└── discovery/      which models can run on a sample
```

## The AMRF Application Profile

The descriptions follow AMRF, the application profile of Cocos: the terms it reuses from schema.org and Bioschemas, EDAM, ARO, NCBITaxon, NCIt, STATO, PROV-O and DQV, two terms of its own (`amrf:predictsResistanceTo` and `amrf:BaktaJSON`, in `vocab/amrf.ttl`) and the SHACL shapes (`vocab/shapes.ttl`) that say what each resource must have.

The diagram shows what the shapes require of a sample and its data, of every processing step and model (what it does, as an EDAM operation, and its inputs and outputs) and, only for models, of the rest of their description: the antibiotics and organisms they are for, their files, and how their training data was obtained. Quality measurements are optional, for any step or model. Samples, steps and models describe their data with the same EDAM data and format terms (and the sequencing technique of reads), which is what lets Cocos match the data of a sample with the inputs of a step or model, and the outputs of one step with the inputs of the next (the dashed arrows, see [Discovery](#discovery)). The legend of the diagram explains its notation.

![UML class diagram of the AMRF application profile: samples, processing steps and models](figures/amrf-descriptions.svg)

## Discovery

`semantics.discovery.discover(registry, sample, antibiotics=None)` decides, for every model, whether a sample is **ready** (it has every input of the model), **reachable** (some preparation steps, such as assembly, annotation or gene extraction, produce the missing inputs; it returns them, with the file of the sample that feeds each step) or **incompatible** (with the reasons: no steps can produce the inputs, the model is not for the organism of the sample, or it predicts none of the requested antibiotics). It only reads the RDF graphs, with SPARQL: what steps and models consume and produce (EDAM data and format, and the sequencing technique of reads), and the hierarchy of the terms, so a Bakta JSON file is accepted where any JSON is. Among the shortest preparations it chooses the one that recomputes the least data the sample already has, then the one that runs the fewest jobs in the bio service.

It does not plan again what would fail again. Each failed task keeps its error and whether it failed **for good** (`Task.failure`): a step of Cocos that cannot read its input (`StepError`, e.g. a corrupt Bakta JSON) or a job of the bio service whose tool exited with an error on its data (`error_kind: input`). A job that ran out of time or memory (`resources`), an internal error of the service, a lost job or an unreachable service may work later, so they are retried. A step that failed for good is not planned on the same file while its software is the same (a new version of a tool, of its database or of Cocos may succeed), nor any other step that would run one of its tools in the same version on that file (`core.orchestration.permanent_failures`); the discovery then takes another way, if there is one, or says why the model is not available.

The prediction page is built on it. It offers every sample of the user (those still being processed are disabled until they finish) and shows, for the selected sample, which models are ready, which need preparation (and which steps) and which are not available (and why). When the user predicts, the server runs the discovery again and adds to the plan of the sample the preparation steps the selected models need, once even if several models need them, followed by the predictions. If a preparation step fails, the predictions that depended on it are cancelled and appear without result; if every model was cancelled, the prediction fails. The organism of a sample can be set or changed later from its page.

## Public Registry and SPARQL Endpoint

The registry (steps, models, the AMRF vocabulary and shapes) is public; the data of the users never is. Every IRI of the registry has a page on the server, which `https://w3id.org/cocos/...` and `https://w3id.org/amrf/...` will redirect to. Browsers get HTML; RDF clients get Turtle, JSON-LD, RDF/XML or N-Triples, the one they prefer in their `Accept` header (with its `q` values), or the one named by `?format=ttl`, `jsonld`, `rdf` or `nt`. RDF/XML is what OWL tools such as Protégé ask for, so the IRI of the vocabulary can be opened in them. Responses say `Vary: Accept`, so caches keep each format apart:

| Path                           | What                                                                      |
| ------------------------------ | ------------------------------------------------------------------------- |
| `/registry/`                   | every step and model, and their data flow (and the whole registry as RDF) |
| `/model/<name>`, `/step/<key>` | one model or step, with its inputs and outputs                            |
| `/amrf/`, `/amrf/<term>`       | the AMRF vocabulary and its terms; `/amrf/<version>` for the current version |
| `/amrf/shapes`                 | the AMRF SHACL shapes; `/amrf/shapes/<version>` for the current version   |
| `/sparql`                      | read-only SPARQL endpoint over the registry                               |
| `/.well-known/void`            | the [VoID](https://www.w3.org/TR/void/) description of the registry (Turtle by default) |
| `/registry.ttl`                | the whole registry as a Turtle file (its `void:dataDump`)                 |

Without a browser, ask for the format you want:

```bash
curl -H "Accept: text/turtle" http://localhost:8080/model/base_bakta_50       # one model, Turtle
curl "http://localhost:8080/registry/?format=jsonld" -o registry.jsonld        # the whole registry, JSON-LD
```

RDF libraries send that `Accept` header themselves, so in Python `rdflib.Graph().parse("http://localhost:8080/registry/")` is enough.

The registry page draws the **data flow** of the registry (`semantics/flow.py`, drawn with Cytoscape.js and dagre): the kinds of data (EDAM data and format, and the sequencing technique of reads), the steps and the models, with an arrow from each kind of data to every step or model it can feed and from each step to what it produces. It is built with the same reading and matching as the discovery, so it shows the paths the discovery can take. Selecting a box highlights everything that leads to it and everything it leads to, and lists what it needs and produces; the page of each step and model links to its box (`/registry/?focus=model-base_bakta_50`). The graph can be downloaded as a PNG.

The registry describes itself as a `void:Dataset` (`https://w3id.org/cocos/registry/`, `semantics/registry/description.py`): its license (CC BY-SA 4.0, since it copies labels of EDAM), its SPARQL endpoint, where to download it, the RDF formats its IRIs give, its models as example resources, the vocabularies whose terms it uses (not those of RDF, RDFS and OWL) and how many triples, entities, classes and properties it has, counted without that description. The description is part of the registry, so it can be queried too, and it is not a step or model, so the data flows do not show it.

The SPARQL endpoint follows the SPARQL 1.1 protocol (`GET ?query=...`, or `POST` as a form or as `application/sparql-query`) and allows cross-origin requests. A `GET` with no query returns its [SPARQL 1.1 Service Description](https://www.w3.org/TR/sparql11-service-description/): the query language, the result formats and its default graph, the registry, with its VoID description. The service is named `https://w3id.org/cocos/sparql`, but the Service Description (`sd:endpoint`) and the VoID description (`void:sparqlEndpoint`) give the URL of the deployment, set in `COCOS_SPARQL_URL`, so that clients do not send every query through the w3id redirect. `SELECT` results are JSON (default), XML or CSV, and `ASK` results JSON or XML; `CONSTRUCT` and `DESCRIBE` results are in any of the RDF formats above (Turtle by default). The registry is a single graph, so `GRAPH` patterns cannot be answered; these queries get a 400 with the reason. The prefixes `schema:`, `edam:`, `obo:`, `bsc:`, `amrf:` and `rdfs:` are predefined. Updates, `SERVICE` and queries longer than 10,000 characters are refused, and so are queries that run for more than 10 seconds or give more than 10,000 rows. For example, the models and the antibiotics they predict:

```bash
curl -G http://localhost:8080/sparql --data-urlencode 'query=
SELECT ?model ?antibiotic WHERE {
  ?model schema:featureList edam:operation_3482 ; amrf:predictsResistanceTo ?drug .
  ?drug rdfs:label ?antibiotic .
}'
```

In a browser, `/registry/query` (linked from the registry page) opens a query editor ([YASGUI](https://github.com/rdfjs/Yasgui)) on the endpoint.

## Sample Descriptions (RDF)

Each process can be retrieved as an RDF description of the sample, for integration with other tools (it is not linked from the web interface). Only its owner can get it, logged in:

```
GET /processes/<id>/rdf/                   Turtle
GET /processes/<id>/rdf/?format=jsonld     JSON-LD (or send Accept: application/ld+json); also rdf, nt
```

The sample is a `schema:Dataset` named by the URL of its process page, with the organism chosen by the user (`schema:taxonomicRange`, absent if unknown) and the data it has as `schema:DataDownload` parts: the files the user uploaded and the outputs of completed tasks. Each part is a file in the role it plays (e.g. `reads`, `assembly`, `annotation`, `genes`), described with the same EDAM data and format terms as the inputs of steps and models, and with a `schema:contentUrl` to download that file (`/processes/<id>/files/<file id>/`). A Bakta JSON appears twice: as the annotation and, once its genes are extracted, as the genes. The genes are not a file: Cocos keeps them in its database, linked to the annotation, so they are an EDAM _Gene report_ with no `schema:encodingFormat` and no download link (the AMRF shapes require a format for every other piece of data and parameter), and only inputs with no format accept them.

Each file also has its SHA-256 (`schema:sha256`), so that anyone can check that a file is the one described.

### Provenance

The description also says how the data of the sample was obtained, with [PROV-O](https://www.w3.org/TR/prov-o/) and [P-Plan](https://www.opmw.org/model/p-plan/) (`semantics/provenance.py`, validated with the AMRF shapes):

- **Activities**: each task is a `prov:Activity`, and a `schema:Action` (the type `schema:actionStatus` and `schema:error` are for), with its status (`schema:actionStatus`: potential, active, completed or failed, since failed tasks are part of the history of the sample, with their error in `schema:error`), when it started and ended (`prov:startedAtTime`, `prov:endedAtTime`), the data it used (`prov:used`) and generated (`prov:wasGeneratedBy`), and the step or model of the registry it ran (`prov:wasAssociatedWith <https://w3id.org/cocos/step/...>`).
- **Software**: the tools and models it used, with their versions (`Task.software`), are `prov:SoftwareAgent`s associated with the activity and specializations (`prov:specializationOf`) of their [bio.tools](https://bio.tools) entry or of the model of the registry; the databases (identified by their DOI, when they have one) and the weights of the models (by their SHA-256) are `prov:Entity`s the activity used.
- **User**: an anonymous `prov:Person` per sample, which uploaded the files (`prov:wasAttributedTo`) and asked for the activities. Who the user is never appears.
- **Plan**: what the orchestrator and the discovery decided to run is a `p-plan:Plan` whose `p-plan:Step`s say which step of the registry they run (`dcterms:type`) and which steps come before them (`p-plan:isPrecededBy`); each activity says which step it carried out (`p-plan:correspondsToStep`). A step with no activity was cancelled because a step before it failed.
- **Results**: each result of a completed prediction is a `prov:Entity` it generated, about (`obo:IAO_0000136`) its antibiotic in ARO. Its verdict is its type, an [NCIT](https://obofoundry.org/ontology/ncit.html) result: _Antimicrobial Resistance Result_ (`NCIT:C85562`), _Antimicrobial Intermediate Susceptibility Result_ (`NCIT:C85560`, for EUCAST's _susceptible, increased exposure_, which NCIT has no term for), _Antimicrobial Susceptibility Result_ (`NCIT:C85563`), _Presumptive Positive_ (`NCIT:C206382`, a possible resistance) or _Not Detected_ (`NCIT:C191300`); its probability, if it has one, is its `schema:value`. What a tool found is the evidence the result is derived from (`prov:wasDerivedFrom`): a determinant with its gene (`schema:name`), its NCBI protein (`rdfs:seeAlso`) and the rules that interpreted it (`dcterms:identifier`). A verdict a tool gave about a class of antibiotics, which Cocos applies to an antibiotic under it, is a result about that class, derived only from the evidence the tool gave for that class, and the result about the antibiotic is derived from it. No term of the AMRF vocabulary is needed for them.

The diagram shows these resources, with what the AMRF shapes require of them, and the trust of the predictions (see [Trust of the Predictions](#trust-of-the-predictions)):

![UML class diagram of the provenance and trust that Cocos records for a sample](figures/amrf-provenance.svg)

For example, with SPARQL over the description of a sample: which software produced its genes, through which steps, starting from which uploaded files.

```sparql
SELECT ?step ?software ?version WHERE {
  ?genes schema:name "genes" ; prov:wasGeneratedBy/(prov:used/prov:wasGeneratedBy)* ?activity .
  ?activity schema:name ?step ; prov:wasAssociatedWith ?agent .
  ?agent a prov:SoftwareAgent ; schema:name ?software .
  OPTIONAL { ?agent schema:softwareVersion ?version }  # not every service reports it
}
```

Or the antibiotics (or classes) a sample is resistant to, by which model of the registry, and the genes behind each verdict:

```sparql
SELECT ?antibiotic ?model ?gene WHERE {
  ?result a obo:NCIT_C85562 ; obo:IAO_0000136 ?antibiotic ; prov:wasGeneratedBy/prov:wasAssociatedWith ?model .
  FILTER STRSTARTS(STR(?model), "https://w3id.org/cocos/model/")
  OPTIONAL { ?result prov:wasDerivedFrom+ ?evidence . ?evidence schema:name ?gene }
}
```

The [Competency Queries](competency-queries/README.md) have more queries over the endpoint and over the description of a sample, with their results for an example sample.

The discovery reads the same description without the provenance (`sample_graph(..., with_provenance=False)`, the default), which it does not need.

The data flow of the sample has a _Provenance data_ section to download this description, with the trust of the predictions, in Turtle or another RDF format (`/processes/<id>/rdf/`, only for its owner). The page of each sample links to the **data flow of the sample** (`/processes/<id>/flow/`, only for its owner, built by `semantics.flow.sample_flow` from this description and the discovery): the data flow of the registry with the data the sample has (and its files), the state of the latest task of each step and model, the preparation steps the discovery would run for each model, and whether each model is ready, needs preparation or is not available (and why).

### Predictions as RO-Crates

Each completed prediction can be downloaded as an [RO-Crate](https://w3id.org/ro/crate) (the _RO-Crate_ button next to its CSV, only for the owner of the sample; `semantics/rocrate.py`): a zip with every file of the steps that led to it, from the reads to the matrix, Cocos's description of the sample (`provenance.ttl`, with the trust of its predictions) and `ro-crate-metadata.json`, which describes them with schema.org following the [Process Run Crate](https://w3id.org/ro/wfrun/process/0.5) profile, so that tools such as WorkflowHub, Galaxy or Zenodo can read it. It is built from the provenance of the sample, with SPARQL: each activity that led to the prediction is a `CreateAction` with the software that ran it (`instrument`, with its version and its bio.tools entry), what it used (`object`: files, databases by DOI, weights by SHA-256) and what it generated (`result`), and building the matrix is one more action. Files keep their name and SHA-256; the genes, which Cocos keeps in its database, are an entity based on the annotation they come from. The crate sets no license (the data belongs to the user) and follows RO-Crate 1.1 and Process Run Crate 0.5, the versions `roc-validator` checks in the tests.

### Trust of the Predictions

Cocos does not store how much a prediction can be trusted: it computes it each time from the provenance of the sample and from what the descriptor of the model says (`semantics/trust.py`). It reads the evidence with SPARQL: from the registry, the organisms of the model, its measurements (`quality.ttl`), how its training data was annotated and the SHA-256 of its weights; from the description of the sample with its provenance, its organism, the weights the prediction used and the annotation its input comes from, following the activities that generated it back to what the user uploaded. Each rule judges one piece of evidence as _for_, _caution_ or _serious_, and the prediction gets the level of its worst evidence (_High_, _With reservations_ or _Low_):

| Rule                  | Evidence                                                                                               |
| --------------------- | ------------------------------------------------------------------------------------------------------ |
| `species`             | The organism of the sample is (a kind of) one the model was built for; unknown organisms are a caution |
| `antibiotic_isolates` | Isolates with a known susceptibility to the antibiotic in the data of the model                        |
| `class_balance`       | Percentage of resistant isolates for the antibiotic, neither too low nor too high                      |
| `species_isolates`    | Isolates of the organism of the sample for the antibiotic (only if the organism is known)              |
| `model_quality`       | F1 score of the model                                                                                  |
| `same_annotation`     | The input was annotated with the same software and database as the training data                       |
| `weights`             | The weights used for the antibiotic are the ones the model declares                                    |
| `annotation_origin`   | Cocos knows which software annotated the input (not if the annotation was uploaded)                    |
| `inferred_from_class` | The verdict is about the antibiotic itself, not inferred from what the tool found for a class of it    |
| `not_detected`        | The tool found a known determinant; finding none is a caution, since it is not the same as susceptible |

**The rules, their thresholds, judgements and texts are in `app/trust_rules.toml`**, to change them without touching the code (a deployment edits a copy in `config/`, see [Trust rules](production.md#trust-rules)); a change applies at once, and `python manage.py check` reports any mistake in the file (`semantics.E001`). A rule that cannot be checked (e.g. a model with no `quality.ttl`, or a rule about verdicts for a model that gives a probability) gives no evidence. To add a rule, see [Add Trust Rules](extending.md#add-trust-rules). In the prediction matrix of a process, each result has a badge with its level; clicking it lists the evidence for and against. The RDF of the sample includes it too: the trust of each result is a `dqv:QualityAnnotation` of it (`oa:hasTarget` the result, `obo:IAO_0000136` the antibiotic) whose bodies are the level (an `oa:TextualBody` with `oa:hasPurpose oa:assessing`) and each piece of evidence (an `oa:TextualBody` with its rule as `dcterms:identifier` and its judgement as `dcterms:type`). The level is a body and not `oa:bodyValue` because the Web Annotation model forbids `oa:bodyValue` together with `oa:hasBody`.
