import json

from django.test import TestCase
from django.urls import reverse, set_script_prefix
from rdflib import Graph, Literal, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import RDF

from conversion.tests.test_flows import ConversionFlowMixin, bakta_json
from core.testing import FakeBioService
from semantics.namespaces import AMRF, COCOS, DQV, EDAM, SCHEMA, SD, VOID
from semantics.registry.description import REGISTRY, SPARQL_ENDPOINT
from semantics.registry.graph import registry_graph
from semantics.views import RESULT_FORMATS

MODEL = COCOS['model/base_bakta_50']


class ResourcePagesTests(TestCase):
    """The IRIs of the registry resolve to a page for browsers and to RDF for RDF clients."""

    def test_a_model_is_a_page_for_browsers(self):
        response = self.client.get('/model/base_bakta_50', HTTP_ACCEPT='text/html')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, str(MODEL))
        self.assertContains(response, 'Gene report')                      # label of its input data
        self.assertContains(response, 'href="/model/base_bakta_50#genes"')  # its input, on the same page

    def test_links_between_pages_keep_the_path_the_server_is_deployed_under(self):
        set_script_prefix('/cocos/')  # what the WSGI handler does with SCRIPT_NAME; the test client does not
        self.addCleanup(set_script_prefix, '/')

        response = self.client.get('/model/base_bakta_50', HTTP_ACCEPT='text/html')

        self.assertContains(response, 'href="/cocos/model/base_bakta_50#genes"')

    def test_version_iris_of_the_vocabulary_are_not_pages_of_this_server(self):
        response = self.client.get('/amrf/', HTTP_ACCEPT='text/html')

        self.assertContains(response, 'href="https://w3id.org/amrf/0.1.0"')
        self.assertNotContains(response, 'href="/amrf/0.1.0"')

    def test_the_page_of_a_model_says_how_it_was_built_how_well_it_works_and_its_data(self):
        response = self.client.get('/model/base_bakta_50', HTTP_ACCEPT='text/html')

        for text in ('How it was built', 'Bakta 1.9.4', 'https://doi.org/10.6019/S-BSST2698',
                     'F1 score', '0.71', 'cefotaxime', '1845 isolates', 'Salmonella enterica', 'weights/amikacin.pt'):
            self.assertContains(response, text)
        self.assertNotContains(response, 'dqv:hasQualityMeasurement')  # the measurements are summarized, not listed

    def test_the_rdf_of_a_model_has_all_its_measurements(self):
        turtle = Graph().parse(data=self.client.get('/model/base_bakta_50', HTTP_ACCEPT='text/turtle').content,
                               format='turtle')
        self.assertGreater(len(list(turtle.objects(MODEL, DQV.hasQualityMeasurement))), 100)

    def test_a_model_is_turtle_or_json_ld_for_rdf_clients(self):
        turtle = Graph().parse(data=self.client.get('/model/base_bakta_50', HTTP_ACCEPT='text/turtle').content,
                               format='turtle')
        self.assertIn((MODEL, SCHEMA.featureList, EDAM.operation_3482), turtle)
        self.assertEqual(turtle.value(URIRef(f'{MODEL}#genes'), SCHEMA.additionalType), EDAM.data_0916)

        json_ld = Graph().parse(data=self.client.get('/model/base_bakta_50?format=jsonld').content, format='json-ld')
        self.assertTrue(isomorphic(json_ld, turtle))  # the same graph (its blank nodes get new ids)

    def test_steps_vocabulary_and_shapes(self):
        step = Graph().parse(data=self.client.get('/step/bakta_annotation?format=ttl').content, format='turtle')
        self.assertIn((COCOS['step/bakta_annotation'], RDF.type, SCHEMA.SoftwareApplication), step)

        self.assertContains(self.client.get('/amrf/', HTTP_ACCEPT='text/html'), 'predicts resistance to')
        term = Graph().parse(data=self.client.get('/amrf/BaktaJSON?format=jsonld').content, format='json-ld')
        self.assertIn((AMRF.BaktaJSON, RDF.type, URIRef('http://www.w3.org/2002/07/owl#Class')), term)
        shapes = Graph().parse(data=self.client.get('/amrf/shapes?format=ttl').content, format='turtle')
        self.assertTrue(len(shapes))

    def test_the_registry_lists_every_model_and_step(self):
        response = self.client.get('/registry/', HTTP_ACCEPT='text/html')
        self.assertContains(response, 'href="/model/base_bakta_50"')
        self.assertContains(response, 'href="/step/bakta_annotation"')

    def test_the_registry_draws_its_data_flow(self):
        response = self.client.get('/registry/', HTTP_ACCEPT='text/html')
        self.assertContains(response, 'id="flow-data"')
        self.assertContains(response, '"url": "/model/base_bakta_50"')
        self.assertContains(response, 'vendor/cytoscape.min.js')

    def test_steps_and_models_link_to_their_node_in_the_data_flow(self):
        self.assertContains(self.client.get('/model/base_bakta_50', HTTP_ACCEPT='text/html'),
                            '/registry/?focus=model-base_bakta_50#data-flow')
        self.assertContains(self.client.get('/step/bakta_annotation', HTTP_ACCEPT='text/html'),
                            '/registry/?focus=step-bakta_annotation#data-flow')

    def test_the_void_description_of_the_registry_is_well_known(self):
        void = Graph().parse(data=self.client.get('/.well-known/void', HTTP_ACCEPT='text/turtle').content,
                             format='turtle')
        self.assertIn((REGISTRY, RDF.type, VOID.Dataset), void)
        self.assertEqual(void.value(REGISTRY, VOID.sparqlEndpoint), SPARQL_ENDPOINT)

        self.assertContains(self.client.get('/.well-known/void', HTTP_ACCEPT='text/html'), 'Cocos registry')
        any_client = self.client.get('/.well-known/void')  # VoID clients may not say what they accept
        self.assertEqual(any_client['Content-Type'], 'text/turtle; charset=utf-8')

    def test_the_registry_can_be_downloaded_as_its_void_says(self):
        response = self.client.get('/registry.ttl')
        dump = Graph().parse(data=response.content, format='turtle')
        self.assertEqual(len(dump), len(registry_graph()))

    def test_unknown_resources_are_not_found(self):
        self.assertEqual(self.client.get('/model/no_such_model').status_code, 404)
        self.assertEqual(self.client.get('/amrf/noSuchTerm').status_code, 404)


class SparqlEndpointTests(ConversionFlowMixin, TestCase):
    """A public, read-only SPARQL endpoint over the registry only."""

    def query(self, query, method='get', accept=None, **kwargs):
        headers = {'HTTP_ACCEPT': accept} if accept else {}
        if method == 'get':
            return self.client.get(reverse('semantics:sparql'), {'query': query}, **headers)
        return self.client.post(reverse('semantics:sparql'), query, **headers, **kwargs)

    def test_select_with_the_usual_prefixes(self):
        self.client.logout()  # public
        response = self.query('SELECT ?model WHERE { ?model schema:featureList edam:operation_3482 }')

        self.assertEqual(response['Content-Type'], 'application/sparql-results+json; charset=utf-8')
        self.assertEqual(response['Access-Control-Allow-Origin'], '*')
        models = {row['model']['value'] for row in json.loads(response.content)['results']['bindings']}
        self.assertIn(str(MODEL), models)

    def test_result_formats(self):
        ask = self.query('ASK { ?s amrf:predictsResistanceTo ?o }')
        self.assertTrue(json.loads(ask.content)['boolean'])

        csv = self.query('SELECT ?s WHERE { ?s a schema:SoftwareApplication } LIMIT 1', accept='text/csv')
        self.assertEqual(csv['Content-Type'], 'text/csv; charset=utf-8')

        construct = self.query(f'CONSTRUCT {{ ?s ?p ?o }} WHERE {{ ?s ?p ?o FILTER(?s = <{MODEL}>) }}',
                               method='post', content_type='application/sparql-query')
        self.assertIn((MODEL, SCHEMA.taxonomicRange, None), Graph().parse(data=construct.content, format='turtle'))

    def test_without_a_query_it_describes_itself(self):
        response = self.client.get(reverse('semantics:sparql'), HTTP_ACCEPT='text/turtle')

        self.assertEqual(response['Access-Control-Allow-Origin'], '*')
        description = Graph().parse(data=response.content, format='turtle')
        self.assertEqual(description.value(SPARQL_ENDPOINT, SD.endpoint), SPARQL_ENDPOINT)
        formats = set(description.objects(SPARQL_ENDPOINT, SD.resultFormat))
        self.assertEqual(len(formats), len(RESULT_FORMATS) + 2)  # and Turtle and JSON-LD for graphs
        dataset = description.value(SPARQL_ENDPOINT, SD.defaultDataset)
        self.assertEqual(description.value(dataset, SD.defaultGraph), REGISTRY)
        self.assertIn((REGISTRY, VOID.triples, None), description)

        self.assertContains(self.client.get(reverse('semantics:sparql'), HTTP_ACCEPT='text/html'), 'sd:Service')

    def test_its_void_description_can_be_queried(self):
        response = self.query('SELECT ?endpoint WHERE { ?registry a void:Dataset ; void:sparqlEndpoint ?endpoint }')
        rows = json.loads(response.content)['results']['bindings']
        self.assertEqual([row['endpoint']['value'] for row in rows], [str(SPARQL_ENDPOINT)])

    def test_refused_queries(self):
        cases = {
            'empty': '',
            'too long': 'SELECT * WHERE { ?s ?p ?o } #' + 'x' * 10_000,
            'update': 'INSERT DATA { <urn:a> <urn:b> <urn:c> }',
            'load': 'LOAD <http://example.org/data.ttl>',
            'service': 'SELECT * WHERE { SERVICE <http://example.org/sparql> { ?s ?p ?o } }',
        }
        for label, query in cases.items():
            with self.subTest(label):
                self.assertEqual(self.query(query).status_code, 400)

    def test_valid_queries_it_cannot_answer_are_bad_requests_not_server_errors(self):
        cases = {  # the registry is one graph, not a dataset; CSV is only defined for SELECT results
            'named graphs': ('SELECT ?g WHERE { GRAPH ?g { ?s ?p ?o } }', None),
            'ASK as CSV': ('ASK { ?s ?p ?o }', 'text/csv'),
        }
        for label, (query, accept) in cases.items():
            with self.subTest(label):
                response = self.query(query, accept=accept)
                self.assertEqual(response.status_code, 400)
                self.assertContains(response, 'cannot answer', status_code=400)

    def test_the_samples_of_the_users_are_never_exposed(self):
        with FakeBioService():
            self.client.post(reverse('conversion:annotation_from_json'), data={'feature_file': bakta_json()})

        response = self.query('ASK { ?sample a schema:Dataset }')

        self.assertFalse(json.loads(response.content)['boolean'])
        self.assertFalse(json.loads(self.query(f'ASK {{ ?s schema:name {Literal("sample.json").n3()} }}').content)['boolean'])
