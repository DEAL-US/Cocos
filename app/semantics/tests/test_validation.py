from django.test import SimpleTestCase
from rdflib import Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS

from semantics.registry.descriptors import load_descriptor, model_descriptor_path, model_iri
from semantics.namespaces import AMRF, EDAM, OBO, SCHEMA
from semantics.registry.graph import build_registry_graph
from semantics.registry.vocabulary import load_vocabulary
from semantics.validation import shapes_graph, validate, violations

MODEL = model_iri('base_bakta_50')
GENES = f'{MODEL}#genes'
PREDICTIONS = f'{MODEL}#predictions'


def problems_of(graph):
    return {(problem.focus, problem.path, problem.severity) for problem in validate(graph)}


class RegistryValidationTests(SimpleTestCase):
    def test_the_registry_and_the_vocabulary_conform_to_the_shapes(self):
        """Fails when a descriptor, a generated step or the AMRF vocabulary breaks a shape."""
        self.assertEqual([str(problem) for problem in violations(validate(build_registry_graph(include_terms=False)))], [])

    def test_missing_recommended_properties_are_only_warnings(self):
        problems = problems_of(load_descriptor(model_descriptor_path('base_bakta_50')))
        self.assertIn((str(MODEL), 'schema:license', 'Warning'), problems)
        self.assertNotIn((str(MODEL), 'schema:citation', 'Warning'), problems)  # its paper is out


class ShapesCatchMistakesTests(SimpleTestCase):
    def setUp(self):
        self.graph = load_descriptor(model_descriptor_path('base_bakta_50'))

    def assertViolation(self, focus, path):
        self.assertIn((str(focus), path, 'Violation'), problems_of(self.graph))

    def test_a_tool_without_url(self):
        self.graph.remove((MODEL, SCHEMA.url, None))
        self.assertViolation(MODEL, 'schema:url')

    def test_an_antibiotic_that_is_not_an_antibiotic(self):
        self.graph.add((MODEL, AMRF.predictsResistanceTo, OBO.NCBITaxon_562))
        self.assertViolation(MODEL, 'amrf:predictsResistanceTo')

    def test_a_model_without_organisms(self):
        self.graph.remove((MODEL, SCHEMA.taxonomicRange, None))
        self.assertViolation(MODEL, 'schema:taxonomicRange')

    def test_a_file_parameter_without_format(self):
        self.graph.remove((None, SCHEMA.encodingFormat, None))
        self.assertViolation(PREDICTIONS, '')  # the sh:or of the parameter shape

    def test_the_genes_need_no_format(self):
        self.assertNotIn(str(GENES), {focus for focus, _, severity in problems_of(self.graph) if severity == 'Violation'})

    def test_an_own_term_without_justification(self):
        self.graph.add((AMRF.newTerm, RDFS.label, Literal('new term')))
        self.graph.add((AMRF.newTerm, RDFS.comment, Literal('A term nobody justified.')))
        self.graph.add((AMRF.newTerm, RDFS.isDefinedBy, AMRF['']))
        self.assertViolation(AMRF.newTerm, 'skos:editorialNote')


class VocabularyTests(SimpleTestCase):
    """What the AMRF vocabulary itself says about its terms."""

    def setUp(self):
        self.vocabulary = load_vocabulary()

    def test_the_antibiotics_a_model_predicts_are_aro_classes_not_instances(self):
        """An rdfs:range would make each antibiotic an instance of 'antibiotic molecule'; the shapes
        check instead that it is a subclass of it, and a scope note says so."""
        self.assertIsNone(self.vocabulary.value(AMRF.predictsResistanceTo, RDFS.range))
        note = str(self.vocabulary.value(AMRF.predictsResistanceTo, SKOS.scopeNote))
        self.assertIn('ARO_1000003', note)

    def test_the_reused_terms_it_extends_say_what_they_are(self):
        """So that tools that read only this file (e.g. OOPS!) know that they are a class or a property."""
        extended = {parent for predicate in (RDFS.subClassOf, RDFS.subPropertyOf)
                    for parent in self.vocabulary.objects(None, predicate) if not str(parent).startswith(str(AMRF))}
        self.assertEqual(extended, {EDAM.format_3464, OBO.IAO_0000136})
        self.assertIn((EDAM.format_3464, RDF.type, OWL.Class), self.vocabulary)
        self.assertIn((OBO.IAO_0000136, RDF.type, OWL.ObjectProperty), self.vocabulary)
        for term in extended:
            self.assertIsNotNone(self.vocabulary.value(term, RDFS.label), term)

    def test_the_shapes_are_an_ontology_with_the_iri_they_are_served_at(self):
        """https://w3id.org/amrf/shapes, not amrfsh: (…/shapes#), which only names each shape."""
        shapes = shapes_graph()
        self.assertEqual(set(shapes.subjects(RDF.type, OWL.Ontology)), {URIRef(f'{AMRF}shapes')})
        self.assertIsNotNone(shapes.value(URIRef(f'{AMRF}shapes'), OWL.versionInfo))

    def test_the_vocabulary_and_the_shapes_have_the_same_version_under_their_own_iri(self):
        """Each version IRI is the ontology IRI plus the version, e.g. https://w3id.org/amrf/shapes/0.2.0,
        and both point to the release before, which held the vocabulary and the shapes together."""
        shapes = shapes_graph()
        for graph, ontology in ((self.vocabulary, AMRF['']), (shapes, URIRef(f'{AMRF}shapes'))):
            version = str(graph.value(ontology, OWL.versionInfo))
            self.assertEqual(graph.value(ontology, OWL.versionIRI),
                             URIRef(f'{AMRF}{version}' if ontology == AMRF[''] else f'{ontology}/{version}'))
            self.assertIsNotNone(graph.value(ontology, OWL.priorVersion))
        self.assertEqual(self.vocabulary.value(AMRF[''], OWL.versionInfo), shapes.value(URIRef(f'{AMRF}shapes'), OWL.versionInfo))
