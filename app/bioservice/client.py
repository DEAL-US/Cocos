import logging
import os

import requests

logger = logging.getLogger(__name__)

BASE = os.getenv("ANNOTATION_BASE", "http://localhost:8000")

if os.getenv("MOCK", "false").lower() == "true":
    BASE = os.getenv("MOCK_ANNOTATION_BASE", "http://localhost:8000")

def get_job_status(job_id):
    response = requests.get(f"{BASE}/jobs/{job_id}", timeout=30)
    if response.status_code == 404:
        return None, 404
    response.raise_for_status()
    status = response.json()["status"]
    return status, response.status_code

def get_tools():
    """The tools and databases the bio service has installed, by kind of job (GET /tools)."""
    response = requests.get(f"{BASE}/tools", timeout=5)
    response.raise_for_status()
    return response.json()

def get_job_failure(job_id):
    """(error, permanent) of a failed job: its message, and whether a tool failed on its input
    (error_kind 'input'), so that running it again would fail again. Out of time or memory
    ('resources'), something internal, or an older service that does not say, are not permanent."""
    response = requests.get(f"{BASE}/jobs/{job_id}", timeout=30)
    response.raise_for_status()
    job = response.json()
    return job.get("message") or "External job failed", job.get("error_kind") == "input"

def get_job_software(job_id):
    """The tools and databases a job used, as the bio service reports them ([] if it does not know the job)."""
    response = requests.get(f"{BASE}/jobs/{job_id}", timeout=30)
    if response.status_code == 404:
        return []
    response.raise_for_status()
    return response.json().get("software", [])

def sequence_illumina(fastq_content, fastq_2_content, annotate=False):
    resp = requests.post(
        f"{BASE}/assembly/illumina?annotate=" + str(annotate).lower(),
        files={
            "r1": ("r1", fastq_content, "application/gzip"),
            "r2": ("r2", fastq_2_content, "application/gzip"),
        },
        timeout=60,
    )
    if resp.status_code == 503:
        logger.info("The bio service is busy")
        return resp.json()
    resp.raise_for_status()
    return resp.json()

def sequence_ont(fastq_content, annotate=False, assembler=None):
    """Submit an ONT assembly; without `assembler` ('raven' or 'flye'), the service uses its default."""
    url = f"{BASE}/assembly/ont?annotate=" + str(annotate).lower()
    if assembler:
        url += f"&assembler={assembler}"
    try:
        resp = requests.post(
            url,
            files={"reads": ("reads", fastq_content, "application/gzip")},
            timeout=300,
        )
    except requests.exceptions.ReadTimeout:
        logger.warning("The bio service did not answer in time to an ONT assembly; trying again later")
        return {"status": "busy"}
    except requests.exceptions.RequestException as e:
        logger.warning("Could not send an ONT assembly to the bio service: %s", e)
        raise
    if resp.status_code == 503:
        logger.info("The bio service is busy")
        return resp.json()
    resp.raise_for_status()
    return resp.json()

def annotate_from_fasta(fasta_content, threads=4):
    resp = requests.post(
        f"{BASE}/annotation/bakta/upload?threads={threads}",
        files={"assembly": ("sequences.fasta", fasta_content, "application/octet-stream")},
        timeout=30,
    )
    if resp.status_code == 503:
        logger.info("The bio service is busy")
        return resp.json()
    resp.raise_for_status()
    return resp.json()

def delete_job(job_id):
    """Delete a job and its files from the bio service. A job it no longer has is already gone."""
    response = requests.delete(f"{BASE}/jobs/{job_id}", timeout=30)
    if response.status_code != 404:
        response.raise_for_status()

def download_bakta_json_result(job_id):
    response = requests.get(f"{BASE}/annotation/{job_id}/download?format=json", timeout=300)
    response.raise_for_status()
    return response.json()

def download_assembly_fasta_result(job_id):
    response = requests.get(f"{BASE}/assembly/{job_id}/download", timeout=300)
    response.raise_for_status()
    return response.content