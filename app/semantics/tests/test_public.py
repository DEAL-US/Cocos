import json
import signal
from unittest import skipUnless
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse, set_script_prefix
from rdflib import Graph, Literal, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import OWL, RDF

from conversion.tests.test_flows import ConversionFlowMixin, bakta_json
from core.testing import FakeBioService
from semantics.namespaces import AMRF, COCOS, DQV, EDAM, FORMATS, SCHEMA, SD, VOID
from semantics.registry.description import REGISTRY, SPARQL_ENDPOINT
from semantics.registry.graph import registry_graph
from semantics.registry.vocabulary import load_vocabulary
from semantics.validation import shapes_graph
from semantics.views import RDF_FORMATS, RESULT_FORMATS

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

    def test_version_iris_of_the_vocabulary_are_linked_through_w3id(self):
        """w3id decides where each version is: the current one here, older ones in their archive."""
        version = str(load_vocabulary().value(AMRF[''], OWL.versionIRI))

        response = self.client.get('/amrf/', HTTP_ACCEPT='text/html')

        self.assertContains(response, f'href="{version}"')
        self.assertNotContains(response, f'href="/amrf/{version.removeprefix(str(AMRF))}"')

    def test_the_current_version_of_the_vocabulary_is_the_vocabulary(self):
        version = str(load_vocabulary().value(AMRF[''], OWL.versionInfo))

        page = self.client.get(f'/amrf/{version}', HTTP_ACCEPT='text/html')
        turtle = self.client.get(f'/amrf/{version}', HTTP_ACCEPT='text/turtle')

        self.assertContains(page, 'AMRF: AntiMicrobial Resistance Framework vocabulary')
        self.assertTrue(isomorphic(Graph().parse(data=turtle.content, format='turtle'), load_vocabulary()))

    def test_the_current_version_of_the_shapes_are_the_shapes(self):
        version = str(shapes_graph().value(AMRF['shapes'], OWL.versionInfo))

        turtle = self.client.get(f'/amrf/shapes/{version}', HTTP_ACCEPT='text/turtle')

        self.assertTrue(isomorphic(Graph().parse(data=turtle.content, format='turtle'), shapes_graph()))

    def test_other_versions_are_not_served_here(self):
        """w3id sends older versions to their archive; this server only has the current one."""
        self.assertEqual(self.client.get('/amrf/0.0.1').status_code, 404)
        self.assertEqual(self.client.get('/amrf/shapes/0.0.1').status_code, 404)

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
        page = self.client.get('/amrf/', HTTP_ACCEPT='text/html')
        self.assertTrue(all(subject['iri'].startswith(str(AMRF)) for subject in page.context['subjects']))  # only its own terms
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


class ContentNegotiationTests(TestCase):
    """Each IRI gives HTML to browsers and the RDF format a client prefers (Accept, with its q values)."""

    RDF = {'text/turtle': 'turtle', 'application/ld+json': 'json-ld',
           'application/rdf+xml': 'xml', 'application/n-triples': 'nt'}

    def get(self, path='/model/base_bakta_50', accept=None, **params):
        return self.client.get(path, params, **({'HTTP_ACCEPT': accept} if accept else {}))

    def test_every_rdf_format_by_its_media_type(self):
        for media_type, rdflib_format in self.RDF.items():
            with self.subTest(media_type):
                response = self.get(accept=media_type)
                self.assertEqual(response['Content-Type'], f'{media_type}; charset=utf-8')
                self.assertIn((MODEL, RDF.type, None), Graph().parse(data=response.content, format=rdflib_format))

    def test_every_format_by_name_in_the_url(self):
        for name, media_type in (('ttl', 'text/turtle'), ('jsonld', 'application/ld+json'), ('rdf', 'application/rdf+xml'),
                                 ('nt', 'application/n-triples'), ('html', 'text/html')):
            with self.subTest(name):
                self.assertTrue(self.get(format=name)['Content-Type'].startswith(media_type))

    def test_the_preferred_format_wins(self):
        self.assertTrue(self.get(accept='text/turtle;q=0.1, application/ld+json')['Content-Type'].startswith('application/ld+json'))
        self.assertTrue(self.get(accept='text/html;q=0, application/rdf+xml;q=0.5')['Content-Type'].startswith('application/rdf+xml'))
        # what an OWL tool such as Protege asks for: RDF/XML first
        owl_tool = 'application/rdf+xml, application/xml;q=0.7, text/plain;q=0.1, */*;q=0.09'
        self.assertTrue(self.get('/amrf/', accept=owl_tool)['Content-Type'].startswith('application/rdf+xml'))

    def test_browsers_and_clients_that_ask_for_nothing_we_offer_get_the_default(self):
        browser = 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'
        self.assertTrue(self.get(accept=browser)['Content-Type'].startswith('text/html'))
        self.assertTrue(self.get(accept='application/pdf')['Content-Type'].startswith('text/html'))
        self.assertTrue(self.get('/.well-known/void', accept='*/*')['Content-Type'].startswith('text/turtle'))

    def test_responses_say_they_depend_on_accept(self):
        for path in ('/model/base_bakta_50', '/step/bakta_annotation', '/amrf/', '/amrf/BaktaJSON', '/amrf/shapes',
                     '/registry/', '/.well-known/void', reverse('semantics:sparql')):
            for accept in ('text/html', 'text/turtle'):
                with self.subTest(path=path, accept=accept):
                    self.assertIn('Accept', self.get(path, accept=accept).get('Vary', ''))

    def test_the_results_of_construct_in_any_rdf_format(self):
        response = self.get(reverse('semantics:sparql'), accept='application/rdf+xml',
                            query=f'CONSTRUCT {{ ?s ?p ?o }} WHERE {{ ?s ?p ?o FILTER(?s = <{MODEL}>) }}')
        self.assertEqual(response['Content-Type'], 'application/rdf+xml; charset=utf-8')
        self.assertIn((MODEL, RDF.type, None), Graph().parse(data=response.content, format='xml'))
        description = Graph().parse(data=self.get(reverse('semantics:sparql'), accept='text/turtle').content, format='turtle')
        self.assertLessEqual({FORMATS.RDF_XML, FORMATS['N-Triples']}, set(description.objects(None, SD.resultFormat)))

    def test_the_void_description_lists_every_rdf_format(self):
        void = Graph().parse(data=self.get('/.well-known/void', accept='text/turtle').content, format='turtle')
        self.assertLessEqual({FORMATS.Turtle, FORMATS['JSON-LD'], FORMATS.RDF_XML, FORMATS['N-Triples']},
                             set(void.objects(REGISTRY, VOID.feature)))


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

    def test_the_query_editor_is_public_and_queries_this_endpoint(self):
        self.client.logout()
        response = self.client.get(reverse('semantics:query_editor'))
        self.assertContains(response, f'data-endpoint="http://testserver{reverse("semantics:sparql")}"')

    def test_without_a_query_it_describes_itself(self):
        response = self.client.get(reverse('semantics:sparql'), HTTP_ACCEPT='text/turtle')

        self.assertEqual(response['Access-Control-Allow-Origin'], '*')
        description = Graph().parse(data=response.content, format='turtle')
        self.assertEqual(description.value(SPARQL_ENDPOINT, SD.endpoint), SPARQL_ENDPOINT)
        formats = set(description.objects(SPARQL_ENDPOINT, SD.resultFormat))
        self.assertEqual(len(formats), len(RESULT_FORMATS) + len(RDF_FORMATS))  # and every RDF format for graphs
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
        not_utf8 = self.query(b'SELECT * WHERE { ?s ?p "\xff" }', method='post', content_type='application/sparql-query')
        self.assertEqual(not_utf8.status_code, 400)

    @patch('semantics.views.MAX_RESULT_ROWS', 1)
    def test_queries_with_too_many_rows_are_refused(self):
        response = self.query('SELECT ?s WHERE { ?s ?p ?o }')
        self.assertContains(response, 'more than 1 rows', status_code=400)
        self.assertEqual(self.query('SELECT ?s WHERE { ?s ?p ?o } LIMIT 1').status_code, 200)

    @skipUnless(hasattr(signal, 'setitimer'), 'the time limit needs a timer signal (POSIX)')
    @patch('semantics.views.QUERY_TIME_LIMIT', 0.01)
    def test_queries_that_run_too_long_are_stopped(self):
        response = self.query('SELECT (COUNT(*) AS ?n) WHERE { ?a ?b ?c . ?d ?e ?f . ?g ?h ?i }')
        self.assertContains(response, 'took longer than', status_code=400)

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
