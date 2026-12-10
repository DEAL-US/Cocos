import hashlib
import os
import shutil
import tempfile
import zipfile

from django.conf import settings
from django.template.defaultfilters import filesizeformat

from core import models as core_models

GB = 1024 ** 3


def sha256_of(source):
    """SHA-256 (hex) of a file: a path, or a Django file (read from the start, in chunks)."""
    digest = hashlib.sha256()
    if isinstance(source, (str, os.PathLike)):
        with open(source, 'rb') as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        return digest.hexdigest()
    with source.open('rb') as stream:
        for chunk in stream.chunks():
            digest.update(chunk)
    return digest.hexdigest()


def check_space(user, uploads):
    """Refuse the `uploads` of `user` if storing them would leave less free disk on the server than
    COCOS_MIN_FREE_DISK_GB, or take the files of `user` over COCOS_USER_QUOTA_GB."""
    size = sum(upload.size for upload in uploads if upload)
    min_free = settings.COCOS_MIN_FREE_DISK_GB
    if min_free and shutil.disk_usage(settings.MEDIA_ROOT).free - size < min_free * GB:
        raise ValueError('The server is running out of disk space and cannot take new files now. Please try again later.')
    quota = settings.COCOS_USER_QUOTA_GB
    if quota and used_space(user) + size > quota * GB:
        raise ValueError(f'Your files can take up to {filesizeformat(quota * GB)}, and this upload would go over it. '
                         'Ask the administrators of this server for more space.')


def used_space(user):
    """Bytes taken by the files of `user`: their uploads and the results of their samples."""
    files = (file.file for file in core_models.File.objects.filter(user=user))
    return sum(file.size for file in files if file.storage.exists(file.name))


def upload_file(file, user, file_type):
    """Upload a file to the system, associating it with a user and file type."""
    if not file:
        raise ValueError("No file provided for upload.")

    file_obj = core_models.File(user=user, file_type=file_type)

    file_obj.file.save(file.name, file, save=True)

    return file_obj

def create_file_zip(uploads):
    """A zip of `uploads`, open at its start, that is deleted when it is closed. The files are
    stored as they are: reads usually come compressed already."""
    temp_file = tempfile.TemporaryFile(suffix='.zip')
    try:
        with zipfile.ZipFile(temp_file, 'w', compression=zipfile.ZIP_STORED) as zip_file:
            for upload in uploads:
                filename = os.path.basename(upload.file.name)
                with upload.file.open('rb') as source:
                    with zip_file.open(filename, 'w', force_zip64=True) as destination:
                        while chunk := source.read(1024 * 1024):
                            destination.write(chunk)
    except Exception:
        temp_file.close()
        raise
    temp_file.seek(0)
    return temp_file