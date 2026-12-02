---
title: Competency Queries
nav_order: 6
---

# Competency Queries

Competency queries are questions that the semantic layer of Cocos must be able to answer. Each one is a SPARQL query that checks a requirement of Cocos against real data. If a query gives the expected answer, the descriptions hold the information the requirement needs.

Three of them run on the public SPARQL endpoint of the registry (https://gin.us.es/cocos/sparql), which describes the steps and models. The other three run on the RDF that Cocos exports for a sample ([Sample Descriptions](../semantic-layer.md#sample-descriptions-rdf)), since the data of the samples is private. CQ1 to CQ4 are the ones shown in the paper that presents Cocos; CQ5 and CQ6 are additional.

| Query           | Question                                                                                  | Requirements | Runs on      | Paper      |
| --------------- | ----------------------------------------------------------------------------------------- | ------------ | ------------ | ---------- |
| [CQ1](cq1.rq)   | Which models can be applied to a sample of _E. coli_ (through the NCBITaxon hierarchy)?    | RC2, RF1     | endpoint     | yes        |
| [CQ2](cq2.rq)   | Which models predict resistance to meropenem and what quality do they declare for it?     | RD3, RF3     | endpoint     | yes        |
| [CQ3](cq3.rq)   | Which models gave a verdict about meropenem for the sample and which genes is it based on? | RC5          | exported RDF | yes        |
| [CQ4](cq4.rq)   | With which software and databases was the input of `base_bakta_90` prepared?               | RC5, RC4     | exported RDF | yes        |
| [CQ5](cq5.rq)   | Which steps produce the input of each model?                                               | RF1, RD2     | endpoint     | additional |
| [CQ6](cq6.rq)   | Which predictions of the sample should be taken with reservations, and why?                | RC4          | exported RDF | additional |

The requirements are:

- **RC2**: clinicians see which models can be applied to a sample and why the others cannot.
- **RC4**: clinicians know how much each prediction can be trusted and why.
- **RC5**: clinicians see what steps led to each prediction.
- **RD2**: developers declare the input of their model and Cocos finds the steps that prepare it.
- **RD3**: developers describe each model once, in a verifiable way, with its quality.
- **RF1**: Cocos determines which steps each model needs and runs them.
- **RF3**: model descriptions and provenance are available in standard queryable formats.

## Running Them

From the root of the repository, with the Python dependencies of Cocos installed (the script only needs `rdflib`):

```bash
python docs/competency-queries/run_queries.py                 # print the results
python docs/competency-queries/run_queries.py --save          # also write them to results/
python docs/competency-queries/run_queries.py --ttl my-sample.ttl --endpoint http://localhost:8080/sparql
```

By default it uses the public endpoint and the example sample of this folder. To query your own sample, download its RDF from its data flow page (_Provenance data_) or from `/processes/<id>/rdf/`. Its results will differ from the saved ones.

The [results](results/) folder has the results obtained on 2026-12-02, as TSV files, so they can be compared without running anything. The results of the endpoint may change as models are added to the registry.

## Example Sample

[`example/kpneumoniae-provenance.ttl`](example/kpneumoniae-provenance.ttl) is the RDF that Cocos exported for a sample of _Klebsiella pneumoniae_ ATCC BAA-2146 on https://gin.us.es/cocos. Its Illumina reads are in ENA: BioProject [PRJNA929966](https://www.ebi.ac.uk/ena/browser/view/PRJNA929966), run [SRR23290086](https://www.ebi.ac.uk/ena/browser/view/SRR23290086). Cocos assembled them with SPAdes, annotated the assembly with Bakta and applied AMRFinderPlus, `base_bakta_50`, `base_bakta_90` and `demo_carbapenemase`. The user who uploaded it appears as an anonymous `prov:Person`.
