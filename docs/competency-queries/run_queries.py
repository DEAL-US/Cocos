"""Run the competency queries of Cocos.

CQ1, CQ2, CQ5, CQ9 and CQ10 run on the public SPARQL endpoint of the registry.
CQ3, CQ4, CQ6, CQ7 and CQ8 run on the RDF that Cocos exports for a sample (by default, the example in this folder).

Usage, from the root of the repository:
    python docs/competency-queries/run_queries.py [--endpoint URL] [--ttl FILE] [--save]

With --save, each result is also written to results/cqN.tsv. Needs rdflib.
"""
import argparse
import json
import urllib.parse
import urllib.request
from pathlib import Path

from rdflib import Graph

HERE = Path(__file__).resolve().parent
ENDPOINT = "https://gin.us.es/cocos/sparql"
EXAMPLE_TTL = HERE / "example" / "kpneumoniae-provenance.ttl"
ENDPOINT_QUERIES = ["cq1", "cq2", "cq5", "cq9", "cq10"]
SAMPLE_QUERIES = ["cq3", "cq4", "cq6", "cq7", "cq8"]
PREFIXES = {
    "http://purl.obolibrary.org/obo/": "obo:",
    "http://edamontology.org/": "edam:",
    "https://w3id.org/amrf/": "amrf:",
    "https://schema.org/": "schema:",
    "https://w3id.org/cocos/model/": "model:",
    "https://w3id.org/cocos/step/": "step:",
}


def short(value):
    """Shorten the IRIs of a value with the prefixes above."""
    if value is None:
        return ""
    text = str(value)
    for iri, prefix in PREFIXES.items():
        text = text.replace(iri, prefix)
    return " ".join(text.split())


def read_query(name):
    return (HERE / f"{name}.rq").read_text(encoding="utf-8")


def query_endpoint(endpoint, query):
    """Run a SELECT query on a SPARQL endpoint and return its variables and rows."""
    url = endpoint + "?" + urllib.parse.urlencode({"query": query})
    request = urllib.request.Request(url, headers={"Accept": "application/sparql-results+json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = json.load(response)
    variables = data["head"]["vars"]
    rows = [[short(b[v]["value"]) if v in b else "" for v in variables] for b in data["results"]["bindings"]]
    return variables, rows


def query_graph(graph, query):
    """Run a SELECT query on an rdflib graph and return its variables and rows."""
    result = graph.query(query)
    variables = [str(v) for v in result.vars]
    rows = [[short(value) for value in row] for row in result]
    return variables, rows


def to_tsv(variables, rows):
    lines = ["\t".join(variables)] + ["\t".join(row) for row in rows]
    return "\n".join(lines) + "\n"


def report(name, where, variables, rows, save):
    print(f"== {name.upper()} ({where}): {len(rows)} rows")
    print(to_tsv(variables, rows))
    if save:
        results = HERE / "results"
        results.mkdir(exist_ok=True)
        (results / f"{name}.tsv").write_text(to_tsv(variables, rows), encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description="Run the competency queries of Cocos.")
    parser.add_argument("--endpoint", default=ENDPOINT, help="SPARQL endpoint of the registry")
    parser.add_argument("--ttl", default=EXAMPLE_TTL, help="RDF exported by Cocos for a sample")
    parser.add_argument("--save", action="store_true", help="write each result to results/cqN.tsv")
    args = parser.parse_args()

    for name in ENDPOINT_QUERIES:
        variables, rows = query_endpoint(args.endpoint, read_query(name))
        report(name, "endpoint", variables, rows, args.save)

    graph = Graph().parse(args.ttl)
    for name in SAMPLE_QUERIES:
        variables, rows = query_graph(graph, read_query(name))
        report(name, "exported RDF", variables, rows, args.save)


if __name__ == "__main__":
    main()
