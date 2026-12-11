---
title: Extending Cocos
nav_order: 4
---

# Extending Cocos

This guide explains how to add to Cocos a new prediction model, an annotation parser, a processing step or a trust rule. Models and parsers are plug-ins, folders that Cocos finds when it starts, so adding one does not change the rest of the code.

| To add                                                                          | You create                                                                             | Example                        |
| ------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- | ------------------------------ |
| [A prediction model](#add-a-prediction-model)                                   | A folder in `app/ai_models/`                                                           | `app/ai_models/base_bakta_50/` |
| [A model that runs in the model service](#add-a-model-that-runs-in-the-model-service) | A tool in the model service, and a folder in `app/ai_models/` with only its descriptor | `app/ai_models/amrfinderplus/` |
| [An annotation parser](#add-an-annotation-parser)                               | A folder in `app/parsers/`                                                             | `app/parsers/bakta_json/`      |
| [A processing step](#add-a-processing-step)                                     | A Python class                                                                         | `app/conversion/steps.py`      |
| [A trust rule](#add-a-trust-rule)                                                    | A check in Python and its texts                                                        | `app/semantics/trust.py`       |

The `python manage.py` commands of this guide run from `app/`, or in the development container with `docker exec cocos-dev-web python manage.py ...`.

## Add a Prediction Model

### 1. Create the Folder

Create a folder in `app/ai_models/`. Its name identifies the model everywhere, in its code, in its descriptor and in the step it becomes (`predict_<name>`).

```
app/ai_models/<name>/
├── descriptor.ttl           # what the model is and what it supports
├── model_classes.py         # the adapter that connects it to Cocos
├── quality.ttl              # optional, how well it works
└── weights/                 # optional, in any format the adapter loads
    └── <antibiotic>.pt      # e.g. amikacin.pt, found by get_model_weights_path
```

### 2. Write the Descriptor

`descriptor.ttl` describes the model in RDF (Turtle). Cocos reads it to decide on which samples the model can run. Start from the descriptor of `base_bakta_50` and change the values below. The terms come from existing ontologies, which you can search in the [EBI Ontology Lookup Service](https://www.ebi.ac.uk/ols4).

| What                         | Property                                             | Value                                                                                                              |
| ---------------------------- | ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| Identifier                   | `schema:identifier`                                  | The name of the folder. It also goes in the IRI, `<https://w3id.org/cocos/model/<name>>`                           |
| Name and description         | `schema:name`, `schema:description`                  | Free text                                                                                                          |
| Web page                     | `schema:url`                                         | Where to learn about the model                                                                                     |
| Version                      | `schema:softwareVersion`                             | e.g. `"1.0.0"`                                                                                                     |
| What it does                 | `schema:featureList`                                 | An [EDAM](https://edamontology.org) operation, usually `edam:operation_3482` (Antimicrobial resistance prediction) |
| Antibiotics                  | `amrf:predictsResistanceTo`                          | [ARO](https://obofoundry.org/ontology/aro.html) terms, e.g. `obo:ARO_0000013` (amikacin)                           |
| Organisms                    | `schema:taxonomicRange`                              | [NCBITaxon](https://obofoundry.org/ontology/ncbitaxon.html) terms                                                 |
| Inputs and outputs           | `bsc:input`, `bsc:output`                            | One parameter each (see below)                                                                                     |
| Author, license and citation | `schema:author`, `schema:license`, `schema:citation` | Recommended, `check` warns if they are missing                                                                     |

A model for a taxon also accepts the taxa under it, so a model for Enterobacterales accepts _E. coli_. For a model that works on any bacteria, use `obo:NCBITaxon_2` (Bacteria) as its taxon.

Each input and output is a parameter with a role, the kind of data and, for files, their format.

| What   | Property                | Value                                                                      |
| ------ | ----------------------- | -------------------------------------------------------------------------- |
| Role   | `schema:name`           | e.g. `genes`, `assembly` or `predictions`                                  |
| Data   | `schema:additionalType` | An EDAM data term, e.g. `edam:data_0925` (Sequence assembly)               |
| Format | `schema:encodingFormat` | An EDAM format term, e.g. `edam:format_1929` (FASTA). Not needed for genes |

The input decides what Cocos prepares for the model. A model whose input is `edam:data_0916` (Gene report) receives the genes of an annotation, and one whose input is an assembly receives the FASTA.

### 3. Write the Adapter

The adapter in `model_classes.py` is registered with the name of the folder using the `@register_model` decorator. `load` builds the model, and `predict` returns the probability of resistance or a [result](#what-a-model-returns).

```python
from prediction.adapters import ModelInterface, get_model_weights_path, presence_from_list, register_model


@register_model("my_model")
class MyAdapter(ModelInterface):
    def __init__(self, antibiotic: str):
        self.antibiotic = antibiotic

    def load(self) -> None:
        self.genes = [...]  # gene identifiers the model uses, in input order
        weights = get_model_weights_path(self.antibiotic, "my_model")
        ...  # build the model and load the weights

    def predict(self, file) -> float:
        presence = presence_from_list(self.genes, file)  # 1/0 for each gene of the model in the file
        ...  # return the probability of resistance
```

### 4. Register It

1. Run `python manage.py fetch_terms`, which needs internet. It downloads the labels and hierarchy of the new ontology terms into `app/semantics/vocab/terms.ttl`, so Cocos never needs internet afterwards.
2. Run `python manage.py check`. It says whether the model can be registered and, if not, what is wrong in its descriptor.
3. Restart Cocos, including its Celery worker, so that they find the model.
4. Commit the folder together with `terms.ttl`.

### What a Model Returns

A model can return a probability of resistance (`score`, from 0 to 1), a verdict (`call`) or both, as a dict. It can also add the `evidence` behind it, which Cocos shows under _Why this verdict_.

```python
{"call": "R", "evidence": [{"gene": "blaKPC-2", "identity": 100.0}]}
```

| `call`         | Shown as                        | Meaning                                                                     |
| -------------- | ------------------------------- | --------------------------------------------------------------------------- |
| `R`            | Resistant                       | Resistant                                                                   |
| `I`            | Susceptible, increased exposure | Susceptible if the dose is increased (category I of EUCAST)                 |
| `S`            | Susceptible                     | Susceptible                                                                 |
| `possible`     | Possible resistance             | A determinant of the class was found, which does not always mean resistance |
| `not_detected` | Not detected                    | No known determinant was found, which is not the same as susceptible        |

### Optional Information

Three more parts of the description help users judge the predictions of a model. The page of the model in the registry shows them, and the [trust rules](semantic-layer.md#trust-of-the-predictions) use them. The descriptor of `base_bakta_50` has all three.

| What                    | Where            | How                                                                                                                                     |
| ----------------------- | ---------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| How it was built        | `descriptor.ttl` | With [PROV-O](https://www.w3.org/TR/prov-o/), the training data and the tools and databases that prepared it                            |
| How well it works       | `quality.ttl`    | With [DQV](https://www.w3.org/TR/vocab-dqv/), measurements such as the F1 score for each antibiotic, and the data they were computed on |
| The files it depends on | `descriptor.ttl` | Each file of the folder with its SHA-256. Cocos does not register the model if one is missing or has changed                            |

## Add a Model That Runs in the Model Service

A model can also run outside Cocos, in the model service of [Cocos-deployment](https://github.com/DEAL-US/Cocos-deployment), in any language.

1. Add its tool to the model service, as the [README of Cocos-deployment](https://github.com/DEAL-US/Cocos-deployment#add-a-tool) explains.
2. In Cocos, create its folder in `app/ai_models/` with only a `descriptor.ttl`, written as for any [other model](#2-write-the-descriptor). An optional `quality.ttl` can also be added.
3. Add to the descriptor where its jobs go, relative to `MODEL_SERVICE_BASE`, or as an absolute URL for a model with a service of its own.

   ```turtle
   <https://w3id.org/cocos/model/my_tool>
       schema:potentialAction [
           a schema:Action ;
           schema:target [ a schema:EntryPoint ;
                           schema:urlTemplate "predict/my_tool" ;
                           schema:httpMethod "POST" ;
                           schema:contentType "multipart/form-data" ] ] .
   ```

4. [Register it](#4-register-it) as any other model.

See `app/ai_models/amrfinderplus/` for a complete example.

### How Cocos Talks to the Service

To start a job, Cocos sends the service the files of the inputs of the model, each one under the role it has in the descriptor (for example `assembly`). It also sends the organism of the sample, if the user gave it.

The tool answers with a list of results. Unlike those of a model that runs in Cocos, each one can be about an antibiotic or about a whole class of antibiotics, with an ARO term. Cocos applies a result about a class to every antibiotic under it in ARO, so a carbapenemase found by the tool becomes a result for meropenem.

The raw output of the tool, such as its table of hits, is only kept if the descriptor declares an output with the role `tool_output`. Cocos then saves it with the prediction and includes it in its RO-Crate.

## Add an Annotation Parser

A parser reads an annotation file and stores its genes, so that models can use them. Each parser becomes a gene extraction step (`extract_<name>`), so a parser is what lets Cocos accept a new annotation format.

1. Create a folder in `app/parsers/` with the name of the parser.

   ```
   app/parsers/<name>/
   ├── __init__.py
   ├── descriptor.ttl           # the step, with its input and output
   └── parser.py                # the parser
   ```

2. Write its descriptor from that of `bakta_json`. It has the same fields as that of a model, without the version, antibiotics and organisms. Its IRI is `<https://w3id.org/cocos/step/extract_<name>>`, its operation is usually `edam:operation_1812` (Data parsing), its input is the annotation and its output the genes (`edam:data_0916`).
3. Write the parser in `parser.py`. `read` opens the file and `parse` stores its genes, each with its identifiers (names, products and cross-references such as `UniRef:UniRef50_P62593`). The values of `default_options` reach `parse` as options.

   ```python
   from conversion.parsers import BaseParser, register_parser


   @register_parser('my_format')
   class MyFormatParser(BaseParser):
       default_options = {'min_identity': 90}

       def read(self, file):
           """Read the stored File into the data parse() expects. Raise ValueError if it cannot be read."""
           ...

       def parse(self, data, file, user=None, options=None):
           """Replace the genes of `file` with one AnnotatedGene per gene of the annotation, and return it."""
           ...
   ```

4. [Register it](#4-register-it) in the same way as a model.

## Add a Processing Step

Assembly, annotation and gene extraction are processing steps. When a model needs an input that the sample does not have yet, Cocos looks for the steps that produce it and runs them first. A new step is therefore available to every model that needs what it produces, without changing the models. Steps have no descriptor, because the registry describes them from their code.

1. Write the step as a class that declares what it consumes and produces. A step that runs inside Cocos subclasses `LocalStep`.

   ```python
   from conversion.models import ConversionTask
   from core.models import File
   from core.steps import DataKind, LocalStep, Port, StepError, register_step


   @register_step
   class CountKmers(LocalStep):
       key = 'count_kmers'
       label = 'K-mer counting'
       description = 'Counts the k-mers of the reads of a sample.'
       category = 'kmer_counting'
       task_model = ConversionTask
       consumes = (Port('reads', DataKind.READS, File.FileType.FASTQ),)
       produces = (Port('kmers', DataKind.KMER_COUNTS, File.FileType.TSV),)
       default_parameters = {'k': 31}

       def process(self, task):
           reads = task.input_file('reads')
           k = task.parameters['k']
           ...  # raise StepError('...') if the input cannot be used, and the user sees its message
           task.save_output('kmers', content, File.FileType.TSV, 'kmers.tsv')
   ```

   A step that runs as a job in another service subclasses `ExternalStep` instead, or `BioServiceStep` for the bio service. The assembly and annotation steps in `app/conversion/steps.py` are examples.

2. Make sure Cocos imports the class when it starts, or the step is not registered. The simplest way is to write it in the `steps.py` of an app that already imports it in its `apps.py`, such as `app/conversion/steps.py`.
3. If the step uses a kind of data, a format or a category that Cocos does not know yet, add it, with its EDAM term in `app/semantics/registry/mappings.py`.

   | New          | Add it to                                                 | Its EDAM term to |
   | ------------ | --------------------------------------------------------- | ---------------- |
   | Kind of data | `DataKind` in `app/core/steps.py`                         | `DATA`           |
   | File format  | `File.FileType` in `app/core/models.py`, with a migration | `FORMATS`        |
   | Category     | the `category` of the step                                | `OPERATIONS`     |

4. Run `fetch_terms` and `check`, and restart Cocos, as for a [model](#4-register-it).

## Add a Trust Rule

Cocos judges how much each prediction can be trusted with rules (see [Trust of the Predictions](semantic-layer.md#trust-of-the-predictions)). Their thresholds and texts are in `app/trust_rules.toml`. Changing a threshold, turning a rule off or rewording it needs no code, and a deployment can do it in its own copy (see [Trust rules](production.md#trust-rules)).

To add a new rule:

1. Declare it in `RULES`, in `app/semantics/trust.py`, with its thresholds, its possible outcomes and the values its texts can use.
2. Write its check, `check_<rule>(registry, facts, rule)`, and add it to `CHECKS`. `facts` holds what Cocos knows about the prediction, such as the organisms, the quality of the model and the result. The check returns the outcome and the values for its text, or `None` if it cannot judge the prediction.
3. Add its section to `app/trust_rules.toml`, with its thresholds and a text for each outcome.

   ```toml
   [rules.my_rule]
   enabled = true
   caution_below = 0.8
   low = "caution"

   [rules.my_rule.text]
   for = "The model scores {value} on its validation data, for {antibiotic}."
   low = "The model scores only {value} on its validation data, for {antibiotic}."
   ```

4. Run `python manage.py check`, which reports any mistake in the file. The tests in `app/semantics/tests/test_trust.py` show how to test a rule.
