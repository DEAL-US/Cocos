---
title: Competency Queries
nav_order: 6
---

# Competency Queries

Competency queries are questions that the semantic layer of Cocos must be able to answer. Each one is a SPARQL query that checks a requirement of Cocos against real data. If a query gives the expected answer, the descriptions hold the information the requirement needs.

Three of them run on the public SPARQL endpoint of the registry (https://gin.us.es/cocos/sparql), which describes the steps and models. The other three run on the RDF that Cocos exports for a sample ([Sample Descriptions](../semantic-layer.md#sample-descriptions)), since the data of the samples is private.

| Query         | Question                                                                                   | Requirements | Runs on      |
| ------------- | ------------------------------------------------------------------------------------------ | ------------ | ------------ |
| [CQ1](cq1.rq) | Which models can be applied to a sample of _E. coli_ (through the NCBITaxon hierarchy)?    | RC2          | endpoint     |
| [CQ2](cq2.rq) | Which models predict resistance to meropenem and what quality do they declare for it?      | RD3          | endpoint     |
| [CQ3](cq3.rq) | Which models gave a verdict about meropenem for the sample and which genes is it based on? | RC5          | exported RDF |
| [CQ4](cq4.rq) | With which software and databases was the input of `base_bakta_90` prepared?               | RC4, RC5     | exported RDF |
| [CQ5](cq5.rq) | Which steps produce the input of each model?                                               | RF1, RD2     | endpoint     |
| [CQ6](cq6.rq) | Which predictions of the sample should be taken with reservations, and why?                | RC4          | exported RDF |

Requirements starting with RC are those of clinicians, RD those of developers and RF those of the framework.

| Requirement | Description                                                                         |
| ----------- | ----------------------------------------------------------------------------------- |
| RC2         | Clinicians see which models can be applied to a sample and why the others cannot    |
| RC4         | Clinicians know how much each prediction can be trusted and why                     |
| RC5         | Clinicians see what steps led to each prediction                                    |
| RD2         | Developers declare the input of their model, and Cocos finds the steps that prepare it |
| RD3         | Developers describe each model once, in a verifiable way, with its quality          |
| RF1         | Cocos determines which steps each model needs and runs them                         |

## Running Them

Run the script from the root of the repository. It only needs `rdflib`, which comes with the Python dependencies of Cocos.

```bash
python docs/competency-queries/run_queries.py                 # print the results
python docs/competency-queries/run_queries.py --save          # also write them to results/
python docs/competency-queries/run_queries.py --ttl my-sample.ttl --endpoint http://localhost:8080/sparql
```

By default it uses the public endpoint and the example sample of this folder. To query your own sample, download its RDF from its data flow page (_Provenance data_) or from `/processes/<id>/rdf/`. Its results will differ from the saved ones.

The [results](results/) folder has the results obtained on 2026-12-02, as TSV files, so they can be compared without running anything. The results of the endpoint may change as models are added to the registry.

## Example Sample

[`example/kpneumoniae-provenance.ttl`](example/kpneumoniae-provenance.ttl) is the RDF that Cocos exported for a sample of _Klebsiella pneumoniae_ ATCC BAA-2146 on https://gin.us.es/cocos. Its Illumina reads are in ENA: BioProject [PRJNA929966](https://www.ebi.ac.uk/ena/browser/view/PRJNA929966), run [SRR23290086](https://www.ebi.ac.uk/ena/browser/view/SRR23290086). Cocos assembled the reads, annotated the assembly and applied four models, with these versions, which the RDF also records.

| Step       | Software and databases                                                                         |
| ---------- | ---------------------------------------------------------------------------------------------- |
| Assembly   | SPAdes 4.3.0                                                                                   |
| Annotation | Bakta 1.12.1, with its light database 6.0                                                      |
| Prediction | AMRFinderPlus 4.2.7 with its database 2026-10-29.1 and AMRrules 1.0.1, `base_bakta_50` 1.0.0, `base_bakta_90` 1.0.0 and `demo_carbapenemase` 0.1.0 |

The user who uploaded it appears as an anonymous `prov:Person`.
