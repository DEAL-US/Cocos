"""Celery tasks that run one task of a process: run_step starts it and poll_step follows external jobs."""
import logging
from datetime import timedelta

from celery import shared_task
from celery.exceptions import MaxRetriesExceededError, WorkerLostError
from celery.signals import task_failure, worker_ready
from django.utils import timezone

# Module import: core.orchestration imports this module to launch tasks.
from core import orchestration
from core.models import Failure, Task, TaskStatus
from core.steps import Busy, StepError, cocos_software, get_step
from notifications.services import (
    notify_user_conversion_complete,
    notify_user_conversion_failed,
    notify_user_conversion_started,
    notify_user_conversion_warning,
)

logger = logging.getLogger(__name__)

MAX_TRIES = 100
RETRY_DELAY = 60
# How long Cocos waits for an external job, queue included, before giving up on it
MAX_JOB_TIME = timedelta(days=2)


def _get_task(task_id):
    task = Task.objects.select_related('process__user').filter(id=task_id).first()
    return task.concrete if task else None


NOT_QUEUED_REASON = "Cocos could not start it"
NEXT_STEPS_FAILED = ("Cocos could not start what comes after the {step} for the sample {sample}. "
                     "Request it again from the sample page.")
EXTRACTION_WARNING = ("The annotation of the sample {sample} is complete, but Cocos could not read its genes, "
                      "so no model can use it yet. Download its Bakta JSON from the sample page and "
                      "upload it again in Annotate, Import Bakta JSON.")


# --- Notifications: users are told when each request (a batch of plan nodes) starts and finishes,
# and about every failure. Tasks outside a plan count as a batch of their own.
def _batch(task):
    if not task.plan_node:
        return [], [task]
    nodes = orchestration.batch_nodes(task.process, task.plan_node)
    tasks_by_node = orchestration.latest_tasks(task.process)
    return nodes, [tasks_by_node[node['id']] for node in nodes if node['id'] in tasks_by_node]


def _batch_label(task, nodes):
    return get_step(nodes[0]['step']).label if nodes else task.get_step().label


def _is_prediction_batch(nodes):
    # A prediction request can start with preparation steps; its predictions have a run.
    return any('run' in node for node in nodes)


def _notify_started(task):
    nodes, tasks = _batch(task)
    if any(other.pk != task.pk and other.started_at for other in tasks):
        return
    if _is_prediction_batch(nodes):
        message = f"The prediction for the sample {task.process.name} has started and is now running."
    else:
        message = f"The {_batch_label(task, nodes)} for the sample {task.process.name} has started and is now running."
    notify_user_conversion_started(task.process.user, task, message)


def _notify_if_batch_done(task):
    nodes, tasks = _batch(task)
    if _is_prediction_batch(nodes):
        return  # prediction requests finish with their PredictionRun
    if nodes:
        tasks_by_node = {other.plan_node: other for other in tasks}
        done = all(
            node['id'] in tasks_by_node and (
                tasks_by_node[node['id']].status == TaskStatus.COMPLETED
                or orchestration.is_soft_failure(tasks_by_node[node['id']], node))
            for node in nodes
        )
        if not done:
            return
    notify_user_conversion_complete(
        task.process.user, task,
        f"The {_batch_label(task, nodes)} for the sample {task.process.name} is complete. You can now access your results.",
    )


# --- Task lifecycle
def start_task(task, job_id=None):
    task.status = TaskStatus.RUNNING
    task.started_at = timezone.now()
    task.external_job_id = job_id
    task.save(update_fields=['status', 'started_at', 'external_job_id', 'updated_at'])
    _notify_started(task)
    task.get_step().on_task_started(task)


def record_software(task):
    """Keep the software the task used: Cocos, and what its step reports. A step that cannot
    report it (e.g. the bio service is unreachable) leaves only Cocos."""
    try:
        used = list(task.get_step().software(task))
    except Exception:
        logger.exception("Unable to get the software used by task %s (%s)", task.id, task.step)
        used = []
    task.software = [cocos_software()] + used


def complete_task(task):
    task.status = TaskStatus.COMPLETED
    task.finished_at = timezone.now()
    record_software(task)
    task.save(update_fields=['status', 'finished_at', 'software', 'updated_at'])
    _notify_if_batch_done(task)
    task.get_step().on_task_finished(task)
    if not task.plan_node:
        return
    try:
        orchestration.advance_plan(task.process)
    except Exception:
        logger.exception("Could not start the nodes after task %s (%s)", task.id, task.step)
        cancelled = _cancel_blocked_nodes(task, all_nodes=True)
        if not any('run' in node for node in cancelled):  # a prediction run tells the user itself
            notify_user_conversion_failed(task.process.user, task, NEXT_STEPS_FAILED.format(
                step=task.get_step().label, sample=task.process.name))


def failure_message(task, permanent=False, reason=None):
    """What the user is told when `task` fails: which step of which sample, why if `reason` says
    it in their terms, and whether running it again could work."""
    step = task.get_step()
    step = f"The {'model ' if step.category == 'prediction' else ''}{step.label} for the sample {task.process.name}"
    reason = f": {reason.rstrip('.')}" if reason else ""
    if permanent:
        return f"{step} could not process its input{reason}. Running it again with the same input would fail too."
    return f"{step} could not finish{reason}. Running it again may work."


def fail_task(task, error, permanent=False, reason=None):
    """Mark `task` as failed. `error` is kept with the task (its technical details), `permanent`
    says that running it again would fail again, and `reason`, if given, tells the user why."""
    logger.error("Task %s (%s) failed: %s", task.id, task.step, error)
    task.status = TaskStatus.FAILED
    task.finished_at = timezone.now()
    task.error = error
    task.failure = Failure.PERMANENT if permanent else Failure.TRANSIENT
    record_software(task)
    task.save(update_fields=['status', 'finished_at', 'error', 'failure', 'software', 'updated_at'])
    if task.plan_node and orchestration.is_soft_failure(task, orchestration.find_node(task.process, task.plan_node)):
        notify_user_conversion_warning(task.process.user, task, EXTRACTION_WARNING.format(sample=task.process.name))
        _notify_if_batch_done(task)
    else:
        notify_user_conversion_failed(task.process.user, task, failure_message(task, permanent, reason))
    task.get_step().on_task_finished(task)
    if task.plan_node:
        _cancel_blocked_nodes(task)


def _cancel_blocked_nodes(task, all_nodes=False):
    """Cancel the nodes that can no longer run because `task` failed (e.g. predictions after a
    failed preparation step), and return them. Other blocked nodes stay, so retrying the failed node
    continues the plan; with `all_nodes`, every node waiting for `task` is cancelled."""
    process = task.process
    nodes = [node for node in orchestration.blocked_nodes(process, task.plan_node)
             if all_nodes or get_step(node['step']).cancel_when_blocked]
    if not nodes:
        return []
    orchestration.cancel_nodes(process, {node['id'] for node in nodes})
    for node in nodes:
        get_step(node['step']).on_node_cancelled(process, node, task)
    return nodes


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=1, max_retries=MAX_TRIES)
def run_step(self, task_id):
    """Start a pending task: run a local step, or submit an external job and start polling it."""
    task = _get_task(task_id)
    if task is None or task.status != TaskStatus.PENDING:
        logger.info("Task %s is not pending, nothing to run", task_id)
        return

    step = task.get_step()
    if not step.is_external:
        start_task(task)
        try:
            step.process(task)
        except StepError as error:
            fail_task(task, str(error), permanent=True, reason=str(error))
        except Exception:
            logger.exception("Unexpected error running task %s (%s)", task.id, task.step)
            fail_task(task, f"Unexpected error in {step.label}", reason="an unexpected error happened")
        else:
            complete_task(task)
        return

    # Connection errors propagate and are retried by Celery.
    result = step.process(task)
    if isinstance(result, Busy):
        logger.info("Bio service busy for task %s, will retry later", task.id)
        try:
            self.retry(countdown=RETRY_DELAY)
        except MaxRetriesExceededError:
            logger.error("Max retries exhausted starting task %s", task.id)
            fail_task(task, "The service was busy at every try", reason="the service that runs it was busy for too long")
        return

    start_task(task, job_id=result.job_id)
    poll_step.delay(task.id)


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=10, max_retries=MAX_TRIES)
def poll_step(self, task_id):
    """Follow the external job of a running task and collect its outputs when it finishes."""
    task = _get_task(task_id)
    if task is None or task.status != TaskStatus.RUNNING:
        logger.info("Task %s is not running, stopping poll", task_id)
        return

    step = task.get_step()
    external_status, code = step.job_status(task.external_job_id)

    if code == 404:
        fail_task(task, "External job not found", reason="the service that ran it lost the job")
        return

    status = step.task_status(external_status)

    if status == TaskStatus.FAILED:
        error, permanent = step.job_failure(task.external_job_id)
        fail_task(task, error, permanent=permanent)
        return

    if status == TaskStatus.COMPLETED:
        try:
            step.collect(task)
        except Exception:
            logger.exception("Unable to collect results of task %s, will retry", task.id)
            try:
                self.retry(countdown=RETRY_DELAY)
            except MaxRetriesExceededError:
                fail_task(task, "Max retries exceeded while collecting results", reason="its results could not be downloaded")
            return
        complete_task(task)
        return

    if timezone.now() - task.started_at > MAX_JOB_TIME:
        fail_task(task, f"The job did not finish within {MAX_JOB_TIME}",
                  reason="the service that runs it took too long")
        return
    # A new poll, not a retry: waiting for a long job must not use up the retries for errors
    poll_step.apply_async((task.id,), countdown=RETRY_DELAY)


# --- Tasks that Celery gave up on: their worker process died (out of memory, restart), or an error
# such as an unreachable service outlasted the retries. Celery never runs their except clause.
LOST_REASON = "it stopped unexpectedly, because the server ran out of memory or was restarted"
UNREACHABLE_REASON = "Cocos could not reach the service that runs it"


@task_failure.connect
def fail_abandoned_task(sender=None, task_id=None, exception=None, args=None, kwargs=None, **_):
    """Fail the task that run_step or poll_step gave up on, so that it can be retried. Celery sends
    this signal from the main worker process, which is still alive."""
    name = getattr(sender, 'name', None)
    if name not in (run_step.name, poll_step.name):
        return
    cocos_task_id = (args or [None])[0] or (kwargs or {}).get('task_id')
    task = _get_task(cocos_task_id)
    if task is None or task.status not in (TaskStatus.PENDING, TaskStatus.RUNNING):
        return
    lost = isinstance(exception, WorkerLostError)
    if lost and name == poll_step.name:
        poll_step.apply_async((task.id,), countdown=RETRY_DELAY)  # its job goes on in the external service
        return
    fail_task(task, repr(exception), reason=LOST_REASON if lost else UNREACHABLE_REASON)


@worker_ready.connect
def recover_running_tasks(**_):
    """When the worker starts, no local task can still be running: fail those left as running.
    The jobs of external tasks go on in their service, but their polls may have been lost with
    the old worker: poll them again.
    This assumes a single Cocos worker: with several, a worker starting up would fail the tasks
    that another worker is running."""
    for task in Task.objects.filter(status=TaskStatus.RUNNING):
        task = task.concrete
        if task.get_step().is_external:
            poll_step.delay(task.id)
        else:
            fail_task(task, "Worker restarted while the task was running", reason=LOST_REASON)
