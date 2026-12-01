"""Conversion steps run on the bio service (assembly, annotation) or locally (gene extraction).

There is one gene extraction step per registered parser with a descriptor.
"""
import json
import os

from bioservice import client as bio_api_client
from bioservice.steps import BioServiceStep, submission_result
from core.models import File, TaskStatus
from core.steps import DataKind, LocalStep, Port, StepError, register_step, register_step_provider
from notifications.services import notify_user_conversion_warning

from .models import ConversionTask
from .parsers import PARSERS, parse_file

FASTQ = File.FileType.FASTQ
FASTA = File.FileType.FASTA
JSON = File.FileType.JSON

ASSEMBLY_OUTPUT = Port('assembly', DataKind.ASSEMBLY, FASTA)
ANNOTATION_OUTPUT = Port('annotation', DataKind.ANNOTATED_GENOME, JSON)

class ConversionBioServiceStep(BioServiceStep):
    """A conversion run in the bio service, which stores the assembly or annotation it downloads."""
    task_model = ConversionTask

    def save_assembly(self, task):
        if self.already_saved(task, 'assembly'):
            return
        content = bio_api_client.download_assembly_fasta_result(task.external_job_id)
        if not content:
            raise ValueError('Downloaded FASTA content is empty')
        filename = f"assembly_{task.external_job_id}.fasta"
        task.save_output('assembly', content, FASTA, filename)

    def save_annotation(self, task):
        if self.already_saved(task, 'annotation'):
            return
        payload = bio_api_client.download_bakta_json_result(task.external_job_id)
        if isinstance(payload, list):
            payload = {'features': payload}
        elif not isinstance(payload, dict):
            raise ValueError('Downloaded annotation payload has invalid format')
        filename = f"annotation_{task.external_job_id}.json"
        task.save_output('annotation', json.dumps(payload).encode('utf-8'), JSON, filename)


class AssemblyStep(ConversionBioServiceStep):
    """Assembly on the bio service. With `annotate`, the service also runs Bakta in the same job."""
    category = 'assembly'
    technology = ''
    annotate = False

    @property
    def finished_status(self):
        # With auto-annotation the job reports 'assembled' first and only finishes when annotated.
        return 'annotated' if self.annotate else 'assembled'

    def collect(self, task):
        self.save_assembly(task)
        if self.annotate:
            self.save_annotation(task)

    def software_of(self, tools):
        assembly = self.assembler_software(tools, self.default_parameters.get('assembler'))
        return assembly + (tools['annotation'] if self.annotate else [])

    def assembler_software(self, tools, assembler):
        """What an assembly with `assembler` uses, out of GET /tools (KeyError if it is not installed).
        Without an assembler, or from a service that does not list them, what its default uses."""
        if assembler is None or 'assemblers' not in tools:
            return tools['assembly'][self.technology]
        return tools['assemblers'][self.technology]['available'][assembler]


# The assemblers of ONT reads the user can choose; the first one is the default.
ONT_ASSEMBLERS = ('raven', 'flye')


@register_step
class AssemblyONT(AssemblyStep):
    key = 'assembly_ont'
    label = 'Assembly · ONT'
    description = 'Assembles Oxford Nanopore reads into a genome assembly in the bio service.'
    technology = 'ont'
    consumes = (Port('reads', DataKind.READS, FASTQ),)
    produces = (ASSEMBLY_OUTPUT,)
    default_parameters = {'assembler': ONT_ASSEMBLERS[0]}

    def process(self, task):
        # Plans made before the assembler could be chosen have none: the service uses its default.
        response = bio_api_client.sequence_ont(task.read_input('reads'), annotate=self.annotate,
                                               assembler=task.parameters.get('assembler'))
        return submission_result(response)


@register_step
class AssemblyIllumina(AssemblyStep):
    key = 'assembly_illumina'
    label = 'Assembly · Illumina'
    description = 'Assembles paired-end Illumina reads (R1 and R2) into a genome assembly in the bio service.'
    technology = 'illumina'
    consumes = (Port('r1', DataKind.READS, FASTQ), Port('r2', DataKind.READS, FASTQ))
    produces = (ASSEMBLY_OUTPUT,)

    def process(self, task):
        response = bio_api_client.sequence_illumina(task.read_input('r1'), task.read_input('r2'), annotate=self.annotate)
        return submission_result(response)


@register_step
class AssemblyONTAnnotated(AssemblyONT):
    key = 'assembly_ont_annotated'
    label = 'Assembly + Annotation · ONT'
    description = 'Assembles Oxford Nanopore reads and annotates the assembly with Bakta in the same bio service job.'
    annotate = True
    produces = (ASSEMBLY_OUTPUT, ANNOTATION_OUTPUT)


@register_step
class AssemblyIlluminaAnnotated(AssemblyIllumina):
    key = 'assembly_illumina_annotated'
    label = 'Assembly + Annotation · Illumina'
    description = 'Assembles paired-end Illumina reads and annotates the assembly with Bakta in the same bio service job.'
    annotate = True
    produces = (ASSEMBLY_OUTPUT, ANNOTATION_OUTPUT)


@register_step
class BaktaAnnotation(ConversionBioServiceStep):
    """Bakta annotation of an assembly uploaded to the bio service."""
    key = 'bakta_annotation'
    label = 'Annotation'
    description = 'Annotates a genome assembly with Bakta in the bio service.'
    category = 'annotation'
    finished_status = 'annotated'
    consumes = (Port('assembly', DataKind.ASSEMBLY, FASTA),)
    produces = (ANNOTATION_OUTPUT,)
    default_parameters = {'threads': 4}

    def process(self, task):
        response = bio_api_client.annotate_from_fasta(task.read_input('assembly'), threads=task.parameters['threads'])
        return submission_result(response)

    def software_of(self, tools):
        return tools['annotation']

    def collect(self, task):
        self.save_annotation(task)


GENE_EXTRACTION_STEP_PREFIX = 'extract_'


class GeneExtractionStep(LocalStep):
    """Extract the genes of an annotation with a registered parser and link them to the file."""
    category = 'extraction'
    task_model = ConversionTask

    def __init__(self, parser_name, parser):
        self.parser_name = parser_name
        self.key = f'{GENE_EXTRACTION_STEP_PREFIX}{parser_name}'
        self.label = parser.description.label
        self.consumes = parser.description.inputs
        self.produces = parser.description.outputs
        self.default_parameters = dict(parser.default_options)

    def process(self, task):
        file = task.input_file('annotation')
        try:
            data = PARSERS[self.parser_name].read(file)
        except ValueError:
            raise StepError('Error decoding JSON file.')
        try:
            parse_file(self.parser_name, data, file, user=task.process.user, options=task.parameters)
        except Exception:
            raise StepError('Error parsing features.')
        # The genes are linked to the annotation file itself.
        task.add_output('genes', file)

    def on_task_finished(self, task):
        if task.status != TaskStatus.COMPLETED:
            return
        file = task.output_file('genes')
        if not file.annotated_genes.exists():
            notify_user_conversion_warning(
                task.process.user, task,
                f"No genes were found in {os.path.basename(file.file.name)}, so it cannot be used for predictions.",
            )


@register_step_provider
def gene_extraction_steps():
    steps = (
        GeneExtractionStep(name, parser)
        for name, parser in PARSERS.items()
        if getattr(parser, 'description', None) is not None
    )
    return {step.key: step for step in steps}
