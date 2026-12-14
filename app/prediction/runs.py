"""Prediction runs: one request that predicts with several models, each model as its own task."""
import csv
import logging
from io import StringIO

from django.core.files.base import ContentFile
from django.db import transaction

from core.models import File, TaskStatus
from core.orchestration import latest_tasks
from notifications.services import notify_user_conversion_complete, notify_user_conversion_failed

from .adapters.registry import get_antibiotic_label, get_model_label
from .models import NO_RESULT, PredictionRun
from .results import result_label

logger = logging.getLogger(__name__)

FINISHED = (TaskStatus.COMPLETED, TaskStatus.FAILED)


def mark_run_started(run_id):
    with transaction.atomic():
        run = PredictionRun.objects.select_for_update().get(pk=run_id)
        if run.status == TaskStatus.PENDING:
            run.status = TaskStatus.RUNNING
            run.save(update_fields=['status', 'updated_at'])


def finish_run_if_done(run_id, last_task):
    """When every model of the run has finished, build the matrix and the CSV and notify the user.

    Every prediction node of the run must have a finished task, or be cancelled because its
    preparation failed. Models that failed, were cancelled, or could not predict an antibiotic
    appear as NO_RESULT. If every model was cancelled or failed, the run fails.
    """
    with transaction.atomic():
        run = PredictionRun.objects.select_for_update().select_related('process').get(pk=run_id)
        if run.status in FINISHED:
            return False
        nodes = [node for node in run.process.plan if node.get('run') == run.pk and not node.get('cancelled')]
        tasks_by_node = latest_tasks(run.process)
        tasks = [tasks_by_node.get(node['id']) for node in nodes]
        if any(task is None or task.status not in FINISHED for task in tasks):
            return False

        tasks = [task.concrete for task in tasks]  # PredictionTask, with its results

        if not tasks:
            run.status = TaskStatus.FAILED
            run.save()
            notify_user_conversion_failed(run.process.user, last_task,
                                          f"The prediction for the sample {run.process.name} could not run, because "
                                          "a step that prepares its data failed. The sample page says why.")
            return True

        if all(task.status == TaskStatus.FAILED for task in tasks):
            run.status = TaskStatus.FAILED
            run.save()
            return _notify_run_finished(run, last_task)

        results_by_model = {task.get_step().model_name: task.results for task in tasks}
        matrix = {
            'models': run.selected_models,
            'antibiotics': run.selected_antibiotics,
            'data': [
                [results_by_model.get(model, {}).get(antibiotic, NO_RESULT) for model in run.selected_models]
                for antibiotic in run.selected_antibiotics
            ],
        }
        try:
            models, rows = prepare_prediction_csv(matrix)
            run.output_csv = create_prediction_csv(run, [get_model_label(model) for model in models], rows)
            run.data = matrix['data']
            run.status = TaskStatus.COMPLETED
        except Exception:
            logger.exception("Could not build the results of prediction run %s", run.pk)
            run.status = TaskStatus.FAILED
        run.save()
    return _notify_run_finished(run, last_task)


def _notify_run_finished(run, last_task):
    user = run.process.user
    if run.status == TaskStatus.COMPLETED:
        notify_user_conversion_complete(user, last_task, f"The prediction for the sample {run.process.name} is complete. "
                                                         "You can now see its results.")
    else:
        notify_user_conversion_failed(user, last_task, f"The prediction for the sample {run.process.name} failed. "
                                                       "See the sample page for details.")
    return True


# CSV of a run

def prepare_prediction_csv(matrix):
    if not isinstance(matrix, dict):
        raise ValueError('Invalid matrix payload.')

    models = matrix.get('models')
    antibiotics = matrix.get('antibiotics')
    data = matrix.get('data')

    if not all(isinstance(value, list) for value in [models, antibiotics, data]):
        raise ValueError('Invalid matrix structure.')

    if len(antibiotics) != len(data):
        raise ValueError('Matrix data size mismatch.')

    for row in data:
        if not isinstance(row, list) or len(row) != len(models):
            raise ValueError('Matrix rows must match models length.')

    rows = []

    for antibiotic, results in zip(antibiotics, data):
        # The average is of the probabilities only: a call (e.g. R) has none.
        scores = [result['score'] for result in results
                  if isinstance(result, dict) and result.get('score') is not None]
        average = round(sum(scores) / len(scores), 4) if scores else ''

        rows.append([get_antibiotic_label(antibiotic)] + [result_label(result) for result in results] + [average])

    return models, rows

def create_prediction_csv(task, models, rows):
    """Store the combined CSV of a prediction. `task` is a PredictionTask or a PredictionRun."""
    if not task:
        raise ValueError('Missing prediction task.')

    if not models:
        raise ValueError('Missing models.')

    if not rows:
        raise ValueError('Missing prediction rows.')

    output = StringIO()
    writer = csv.writer(output)

    writer.writerow(['Antibiotic', *models, 'Average probability'])
    writer.writerows(rows)

    csv_file = File(user=task.process.user, file_type=File.FileType.CSV)

    filename = f'prediction_{task.id}.csv'

    csv_file.file.save(filename, ContentFile(output.getvalue().encode('utf-8')), save=True)
    return csv_file
