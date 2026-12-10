"""RDF views: the description and the data flow of a sample (private, for its owner) and the public registry.

The registry is public: a read-only SPARQL endpoint over it, and a page for each step, model,
AMRF term and the shapes, so that their IRIs (https://w3id.org/cocos/..., https://w3id.org/amrf/...)
resolve through w3id, which redirects them here. Browsers get HTML; RDF clients get Turtle, JSON-LD, RDF/XML or N-Triples.
"""
import os
import re
import signal
import tempfile
import threading
import zipfile
from contextlib import contextmanager

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import get_script_prefix, reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.vary import vary_on_headers
from pyparsing import ParseException
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import DCTERMS, OWL, RDF, RDFS
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.parserutils import CompValue

from core.models import ProcessGroup, TaskStatus
from core.orchestration import permanent_failures
from core.steps import UnknownStepError, used_software_labels
from prediction.models import PredictionRun
from prediction.services import assess_predictions

from .flow import registry_flow, sample_flow, tool_node_id
from .model_page import model_page
from .namespaces import AMRF, BSC, COCOS, PREFIXES, SCHEMA, bind_prefixes
from .registry.description import REGISTRY, SPARQL_ENDPOINT, service_description
from .registry.graph import registry_graph
from .registry.vocabulary import load_vocabulary
from .provenance import task_iri
from .rocrate import prediction_crate, write_crate
from .sample import sample_graph
from .trust import add_trust
from .validation import shapes_graph

JSON_LD = 'application/ld+json'
TURTLE = 'text/turtle'
RDF_FORMATS = {  # rdflib format: media type
    'turtle': TURTLE, 'json-ld': JSON_LD, 'xml': 'application/rdf+xml', 'nt': 'application/n-triples',
}
FORMAT_NAMES = {  # ?format=
    'ttl': 'turtle', 'turtle': 'turtle', 'jsonld': 'json-ld', 'json-ld': 'json-ld',
    'rdf': 'xml', 'xml': 'xml', 'nt': 'nt', 'html': 'html',
}
RESULT_FORMATS = {  # SELECT and ASK results, by media type
    'application/sparql-results+json': 'json',
    'application/sparql-results+xml': 'xml',
    'text/csv': 'csv',
}
MAX_QUERY_LENGTH = 10_000
QUERY_TIME_LIMIT = 10  # seconds
MAX_RESULT_ROWS = 10_000


# --- Content negotiation

def rdf_format(request, default='turtle', html=True):
    """'html' (if `html`) or the rdflib format of RDF the client wants: ?format=, or else the media
    type it prefers in its Accept header (by q value, then by order). `default` when it names none
    of them (or only */*)."""
    offered = {media_type: name for name, media_type in RDF_FORMATS.items()}
    if html:
        offered['text/html'] = 'html'
    requested = FORMAT_NAMES.get(request.GET.get('format', ''))
    if requested in offered.values():
        return requested
    best, best_q = default, 0.0
    for media_type, q in _accepted(request.headers.get('Accept', '')):
        if media_type in offered and q > best_q:
            best, best_q = offered[media_type], q
    return best


def _accepted(header):
    """(media type, q) of each media type of an Accept header, in its order."""
    for part in header.split(','):
        media_type, *params = (piece.strip() for piece in part.split(';'))
        q = 1.0
        for param in params:
            name, _, value = param.partition('=')
            if name.strip() == 'q':
                try:
                    q = float(value)
                except ValueError:
                    q = 0.0
        if media_type:
            yield media_type.lower(), q


def rdf_response(graph, rdf_format):
    response = HttpResponse(graph.serialize(format=rdf_format), content_type=f'{RDF_FORMATS[rdf_format]}; charset=utf-8')
    response['Access-Control-Allow-Origin'] = '*'
    return response


# --- The sample, for its owner

@vary_on_headers('Accept')
@login_required
def process_rdf_view(request, process_id):
    """The RDF description of a process of the user, with its provenance and the trust of its
    predictions: Turtle, or the RDF format the client asks for."""
    process = get_object_or_404(ProcessGroup, id=process_id, user=request.user)
    graph, _ = _full_description(request, process)
    return rdf_response(graph, rdf_format(request, html=False))


@login_required
def prediction_crate_view(request, process_id, run_id):
    """A completed prediction of a process of the user as an RO-Crate (a zip, see semantics.rocrate)."""
    process = get_object_or_404(ProcessGroup, id=process_id, user=request.user)
    run = get_object_or_404(PredictionRun, id=run_id, process=process, status=TaskStatus.COMPLETED)
    graph, sample = _full_description(request, process)
    metadata, files = prediction_crate(run, graph, sample)
    archive = tempfile.SpooledTemporaryFile(max_size=50 * 1024 * 1024)
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        write_crate(zip_file, metadata, files, graph.serialize(format='turtle'))
    archive.seek(0)
    return FileResponse(archive, as_attachment=True, filename=f'prediction-{run.pk}-ro-crate.zip',
                        content_type='application/zip')


def _full_description(request, process):
    """(graph, IRI) of the RDF description of a process, with its provenance and the trust of its predictions."""
    sample = URIRef(request.build_absolute_uri(reverse('conversion:process_status', args=[process.id])))
    graph = sample_graph(process, sample_iri=str(sample), content_url=lambda file: _file_url(request, process, file),
                         with_provenance=True)
    for task, model_name, antibiotic, term, trust in assess_predictions(process, graph, sample):
        add_trust(graph, task_iri(sample, task), model_name, antibiotic, term, trust)
    return graph, sample


def _file_url(request, process, file):
    return request.build_absolute_uri(reverse('conversion:process_file', args=[process.id, file.id]))


@login_required
def process_flow_view(request, process_id):
    """The data flow of the registry with the state of a process of the user on it."""
    process = get_object_or_404(ProcessGroup, id=process_id, user=request.user)
    graph = sample_graph(process, sample_iri=f'urn:cocos:process:{process.pk}')
    latest = _latest_tasks(process)
    files = {
        str(file.pk): {'name': os.path.basename(file.file.name),
                       'url': reverse('conversion:process_file', args=[process.id, file.pk])}
        for file in {link.file for task in process.tasks.all() for link in (*task.task_inputs.all(), *task.task_outputs.all())}
    }
    return render(request, 'semantics/sample_flow.html', {
        'process': process,
        'flow': sample_flow(
            registry_graph(), graph,
            runs={node: task.status for node, task in latest.items()},
            software={node: used_software_labels(task) for node, task in latest.items()},
            url_of=local_url,
            failed=permanent_failures(process),
        ),
        'files': files,
    })


def _latest_tasks(process):
    """{flow node id: the latest task of that step or model} of a process."""
    latest = {}
    for task in process.tasks.order_by('id'):
        try:
            step = task.get_step()
        except UnknownStepError:
            continue
        if step.category == 'prediction':
            latest[tool_node_id(step.model_name, is_model=True)] = task
        else:
            latest[tool_node_id(step.key, is_model=False)] = task
    return latest


# --- The public registry: SPARQL endpoint

@csrf_exempt
@vary_on_headers('Accept')
def sparql_view(request):
    """Read-only SPARQL endpoint over the registry (SPARQL 1.1 protocol: GET ?query= or POST).

    A GET with no query gets the Service Description of the endpoint. SELECT and ASK results are
    JSON (default), XML or CSV (only SELECT); CONSTRUCT and DESCRIBE results are Turtle (default) or JSON-LD. The usual prefixes (schema, edam, obo, amrf...) are predefined.
    Updates, SERVICE (queries to other endpoints) and queries over MAX_QUERY_LENGTH are refused, and
    so are queries that run longer than QUERY_TIME_LIMIT or give more than MAX_RESULT_ROWS rows.
    """
    if request.method == 'OPTIONS':
        return _cors(HttpResponse())
    if request.method == 'GET' and 'query' not in request.GET:
        return _service_description(request)
    if request.method == 'GET':
        query = request.GET.get('query', '')
    elif request.method == 'POST':
        is_raw = request.content_type == 'application/sparql-query'
        try:
            query = request.body.decode('utf-8') if is_raw else request.POST.get('query', '')
        except UnicodeDecodeError:
            return _error('The query is not valid UTF-8.')
    else:
        return _cors(HttpResponse(status=405))

    if not query.strip():
        return _error('Missing query. Send it as ?query=... or in a POST.')
    if len(query) > MAX_QUERY_LENGTH:
        return _error(f'The query is longer than {MAX_QUERY_LENGTH} characters.')
    try:
        prepared = prepareQuery(query, initNs=PREFIXES)
    except ParseException as error:
        return _error(f'Not a valid SPARQL query (updates are not accepted): {error}')
    if _uses_service(prepared.algebra):
        return _error('SERVICE (queries to other endpoints) is not allowed.')

    accept = request.headers.get('Accept', '')
    registry = registry_graph()
    try:  # a valid query rdflib cannot answer here (e.g. GRAPH over a single graph, ASK as CSV) is the client's
        with _time_limit(QUERY_TIME_LIMIT):
            result = registry.query(prepared)
            if result.type == 'SELECT' and len(result.bindings) > MAX_RESULT_ROWS:
                return _error(f'The query gives more than {MAX_RESULT_ROWS} rows. Add a LIMIT or narrow it.')
            if result.type in ('SELECT', 'ASK'):
                media_type = next((media for media in RESULT_FORMATS if media in accept), 'application/sparql-results+json')
                return _cors(HttpResponse(result.serialize(format=RESULT_FORMATS[media_type]),
                                          content_type=f'{media_type}; charset=utf-8'))
            graph = bind_prefixes(Graph()) + result.graph
    except QueryTimeout:
        return _error(f'The query took longer than {QUERY_TIME_LIMIT} s. Add a LIMIT or narrow its patterns.')
    except Exception as error:  # rdflib raises plain Exceptions for these
        return _error(f'The endpoint cannot answer this query: {error}')
    return rdf_response(graph, rdf_format(request, html=False))


class QueryTimeout(Exception):
    pass


@contextmanager
def _time_limit(seconds):
    """Interrupt the code inside after `seconds`. Only where a timer signal can do it: in the main
    thread on POSIX, as in the gunicorn workers of production; elsewhere there is no limit."""
    if not hasattr(signal, 'setitimer') or threading.current_thread() is not threading.main_thread():
        yield
        return

    def interrupt(signum, frame):
        raise QueryTimeout()

    previous = signal.signal(signal.SIGALRM, interrupt)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def _service_description(request):
    """What the endpoint offers (SPARQL 1.1 Service Description): RDF, or its Turtle for browsers."""
    graph = service_description(registry_graph())
    rdf = rdf_format(request)
    if rdf != 'html':
        return _cors(rdf_response(graph, rdf))
    return render(request, 'semantics/resource.html', {
        'title': 'Cocos SPARQL endpoint', 'iri': str(SPARQL_ENDPOINT), 'filename': 'sparql',
        'turtle': graph.serialize(format='turtle'),
    })


def _uses_service(node):
    if isinstance(node, CompValue):
        return node.name == 'ServiceGraphPattern' or any(_uses_service(value) for value in node.values())
    if isinstance(node, (list, tuple)):
        return any(_uses_service(value) for value in node)
    return False


def _cors(response):
    response['Access-Control-Allow-Origin'] = '*'
    response['Access-Control-Allow-Headers'] = 'Content-Type, Accept'
    response['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
    return response


def _error(message):
    return _cors(HttpResponse(message, status=400, content_type='text/plain; charset=utf-8'))


# --- The public registry: one page per resource

@vary_on_headers('Accept')
def registry_view(request):
    """The whole registry: an index of its steps and models, or all of it as RDF."""
    graph = registry_graph()
    rdf = rdf_format(request, default='html')
    if rdf != 'html':
        return rdf_response(graph, rdf)
    tools = sorted(
        ({'name': str(graph.value(tool, SCHEMA.name) or tool),
          'description': str(graph.value(tool, SCHEMA.description) or ''),
          'url': local_url(tool),
          'is_model': str(tool).startswith(str(COCOS['model/']))}
         for tool in graph.subjects(RDF.type, SCHEMA.SoftwareApplication)),
        key=lambda tool: tool['name'],
    )
    return render(request, 'semantics/registry.html', {
        'sections': [
            ('Processing steps', 'bi-diagram-3', [tool for tool in tools if not tool['is_model']]),
            ('Prediction models', 'bi-cpu', [tool for tool in tools if tool['is_model']]),
        ],
        'flow': registry_flow(graph, local_url),
    })


def query_editor_view(request):
    """A SPARQL editor (YASGUI) on the endpoint of the registry."""
    return render(request, 'semantics/query_editor.html', {
        'endpoint': request.build_absolute_uri(reverse('semantics:sparql')),
    })


@vary_on_headers('Accept')
def void_view(request):
    """The VoID description of the registry, where VoID clients look for it (/.well-known/void).
    Turtle unless a browser asks for HTML."""
    return _resource(request, registry_graph(), REGISTRY, default='turtle')


def registry_dump_view(request):
    """The whole registry as a Turtle file: its void:dataDump."""
    response = rdf_response(registry_graph(), 'turtle')
    response['Content-Disposition'] = 'inline; filename="cocos-registry.ttl"'
    return response


@vary_on_headers('Accept')
def step_view(request, key):
    return _resource(request, registry_graph(), COCOS[f'step/{key}'], flow_node=tool_node_id(key, is_model=False))


@vary_on_headers('Accept')
def model_view(request, name):
    return _resource(request, registry_graph(), COCOS[f'model/{name}'], flow_node=tool_node_id(name, is_model=True),
                     is_model=True)


# Shown in their own sections of the page of a model (see semantics.model_page), not in its table.
MODEL_SECTIONS = ('dqv:hasQualityMeasurement', 'schema:hasPart', 'prov:wasDerivedFrom')


@vary_on_headers('Accept')
def vocabulary_view(request):
    """The AMRF vocabulary: its header and every term."""
    vocabulary = load_vocabulary()
    rdf = rdf_format(request, default='html')
    if rdf != 'html':
        return rdf_response(vocabulary, rdf)
    # Its own terms: it also declares the reused terms they extend (IAO, EDAM), which are not shown
    terms = sorted((subject for subject in set(vocabulary.subjects()) - {URIRef(str(AMRF))}
                    if str(subject).startswith(str(AMRF))), key=str)
    return render(request, 'semantics/resource.html', {
        'title': 'AMRF: AntiMicrobial Resistance Framework vocabulary',
        'iri': str(AMRF),
        'filename': 'amrf',
        'subjects': [_subject(vocabulary, URIRef(str(AMRF)))] + [_subject(vocabulary, term) for term in terms],
    })


@vary_on_headers('Accept')
def vocabulary_term_view(request, term):
    """An AMRF term, or the vocabulary itself under the IRI of its current version (amrf:0.2.0)."""
    vocabulary = load_vocabulary()
    if term == str(vocabulary.value(AMRF[''], OWL.versionInfo)):
        return vocabulary_view(request)
    return _resource(request, vocabulary, AMRF[term])


@vary_on_headers('Accept')
def shapes_version_view(request, version):
    """The shapes under the IRI of their current version (https://w3id.org/amrf/shapes/0.2.0). w3id
    sends older versions to their archive."""
    if version != str(shapes_graph().value(AMRF['shapes'], OWL.versionInfo)):
        raise Http404('This server only has the current version of the AMRF shapes.')
    return shapes_view(request)


@vary_on_headers('Accept')
def shapes_view(request):
    """The AMRF SHACL shapes: the Turtle, also in the browser."""
    rdf = rdf_format(request, default='html')
    if rdf != 'html':
        return rdf_response(shapes_graph(), rdf)
    return render(request, 'semantics/resource.html', {
        'title': 'AMRF shapes', 'iri': str(AMRF) + 'shapes', 'filename': 'amrf-shapes',
        'turtle': bind_prefixes(Graph() + shapes_graph()).serialize(format='turtle'),
    })


def _resource(request, graph, iri, flow_node=None, is_model=False, default='html'):
    """The page or the RDF of `iri` (`default` when the request does not say which). `flow_node` is
    its node in the data flow of the registry, if any.
    The page of a model shows how it was built, its quality and its files in their own sections, and
    only its inputs and outputs among its parts; the RDF has all of them."""
    description = describe(graph, iri)
    if not len(description):
        raise Http404(f'{iri} is not in the registry')
    rdf = rdf_format(request, default=default)
    if rdf != 'html':
        return rdf_response(description, rdf)
    if is_model:
        parts = set(description.objects(iri, BSC.input)) | set(description.objects(iri, BSC.output))
    else:
        parts = {s for s in description.subjects() if s != iri and isinstance(s, URIRef)}
    subjects = [_subject(graph, subject) for subject in [iri] + sorted(parts, key=str)]
    if is_model:
        for predicate in MODEL_SECTIONS:
            subjects[0]['properties'].pop(predicate, None)
    return render(request, 'semantics/resource.html', {
        'title': str(graph.value(iri, SCHEMA.name) or graph.value(iri, RDFS.label) or graph.value(iri, DCTERMS.title)
                     or iri),
        'iri': str(iri),
        'filename': str(iri).rstrip('/').rsplit('/', 1)[-1],
        'subjects': subjects,
        'flow_node': flow_node,
        'model': model_page(graph, iri) if is_model else None,
    })


def describe(graph, iri):
    """The triples about `iri`, its parts (IRIs `iri#...`, such as its inputs) and its blank nodes."""
    description = bind_prefixes(Graph())
    pending, seen = [iri], set()
    while pending:
        node = pending.pop()
        if node in seen:
            continue
        seen.add(node)
        for triple in graph.triples((node, None, None)):
            description.add(triple)
            value = triple[2]
            if isinstance(value, BNode) or str(value).startswith(f'{iri}#'):
                pending.append(value)
    return description


def _subject(graph, subject):
    """A subject and its properties, ready for the template."""
    names = graph.namespace_manager
    properties = {}
    for predicate, value in sorted(graph.predicate_objects(subject), key=lambda pair: (str(pair[0]), str(pair[1]))):
        properties.setdefault(names.normalizeUri(predicate), []).append(_value(graph, value))
    return {'iri': str(subject), 'fragment': str(subject).partition('#')[2], 'properties': properties}


def _value(graph, value):
    if isinstance(value, Literal):
        return {'text': str(value)}
    if isinstance(value, BNode):
        return {'text': ', '.join(str(o) for o in graph.objects(value, SCHEMA.name)) or 'blank node'}
    label = graph.value(value, RDFS.label) or registry_graph().value(value, RDFS.label)
    return {'text': str(label) if label else graph.namespace_manager.normalizeUri(value),
            'iri': str(value), 'url': local_url(value)}


def local_url(iri):
    """The page of this server for a registry IRI (what w3id redirects to), under the path the
    server is deployed at, or the IRI itself. Version IRIs of the vocabulary (e.g. amrf:0.1.0) stay
    as they are: w3id sends the current version to this server and older ones to their archive."""
    iri = str(iri)
    for namespace, path in ((str(COCOS), ''), (str(AMRF), 'amrf/')):
        if iri.startswith(namespace):
            rest = iri[len(namespace):]
            if namespace == str(AMRF) and re.fullmatch(r'\d+(\.\d+)*', rest):
                return iri
            return get_script_prefix() + path + rest
    return iri
