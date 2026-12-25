"""Run one private Azure upload through PeakCutPro captioning and export."""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from azure.data.tables import TableClient
from azure.identity import ManagedIdentityCredential
from azure.storage.blob import BlobServiceClient, ContentSettings
from azure.storage.queue import QueueServiceClient

from studio import ctx, editor, editor_render, media, speech


MODEL_REVISION = 'd90ca5fe260221311c53c58e660288d3deb8d356'
MAX_SOURCE_BYTES = 256 * 1024**2
CLIP_SECONDS = 45
JOB_ID = re.compile(r'[a-f0-9]{32}\Z')


def parse_message(content):
    request = json.loads(content)
    if not isinstance(request, dict):
        raise ValueError('Invalid queue message.')
    job_id, language, etag = (request.get(key) for key in ('job_id', 'language', 'etag'))
    if (not isinstance(job_id, str) or not JOB_ID.fullmatch(job_id)
            or language not in ('auto', 'en', 'hi', 'hinglish')
            or not isinstance(etag, str) or not 0 < len(etag) <= 128):
        raise ValueError('Invalid video job fields.')
    return job_id, language, etag


def caption_clip(source, destination, audio_info, duration, language):
    if not audio_info['has_audio']:
        raise ValueError('The source video has no audio track.')
    wav = destination.with_suffix('.wav')
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', *editor_render.INPUT_FLAGS,
                    '-i', str(source), '-map', '0:a:0', '-t', str(duration),
                    '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', str(wav)],
                   check=True, timeout=75)
    request = speech.TranscriptionRequest(provider='faster-whisper', model='tiny',
                                          revision=MODEL_REVISION, language=language)
    pcm = media.load_audio(wav).astype('float32') / 32768.0
    transcript = speech.transcribe_audio(pcm, request)
    if transcript.timing_quality != 'word' or not transcript.words:
        raise ValueError('No aligned speech was found in the clip.')
    return transcript


def save_once(blob, source, content_type):
    try:
        blob.upload_blob(source, overwrite=False, content_settings=ContentSettings(content_type=content_type))
    except ResourceExistsError:
        pass


def process(blobs, job_id, language, etag):
    source_blob = blobs.get_blob_client('inputs', f'{job_id}/source.mp4')
    output = blobs.get_container_client('outputs')
    properties = source_blob.get_blob_properties()
    if not 0 < properties.size <= MAX_SOURCE_BYTES or properties.etag != etag:
        raise ValueError('The source is too large, empty or changed after queueing.')
    result = output.get_blob_client(f'{job_id}/clip.mp4')
    if result.exists():
        return
    checkpoint = output.get_blob_client(f'{job_id}/transcript.json')
    with tempfile.TemporaryDirectory(prefix='peakcut-cloud-') as temporary:
        work = Path(temporary)
        source, clip = work / 'input.mp4', work / 'clip.mp4'
        with source.open('wb') as file:
            source_blob.download_blob(etag=etag, match_condition=MatchConditions.IfNotModified).readinto(file)
        audio_info = editor.probe_media(source, 'video')
        duration = min(CLIP_SECONDS, audio_info['duration'])
        try:
            transcript = json.loads(checkpoint.download_blob().readall())
        except ResourceNotFoundError:
            with ctx.as_user(job_id):
                recognized = caption_clip(source, clip, audio_info, duration, language)
            transcript = {'words': recognized.words, 'language': recognized.language,
                          'input_etag': etag, 'requested_language': language}
            save_once(checkpoint, json.dumps(transcript), 'application/json; charset=utf-8')
        if transcript['input_etag'] != etag or transcript['requested_language'] != language:
            raise ValueError('The transcript belongs to different input options.')
        project = {
            'assets': [{'id': 'source', **audio_info}],
            'canvas': {'aspect': '9:16', 'fit': 'contain', 'background': '#000000', 'resolution': 720},
            'segments': [{'asset_id': 'source', 'in': 0, 'out': duration, 'volume': 1,
                          'crop': {'x': 0, 'y': 0, 'w': 1, 'h': 1}}],
            'captions': {'enabled': True, 'words': [{**word, 'asset_id': 'source'} for word in transcript['words']],
                         'style': {'font': 'Noto Sans', 'size': 48, 'color': '#ffffff', 'position': 'bottom'}},
            'overlays': [], 'music': None,
        }
        editor_render.render_project(project, {'source': source}, clip)
        save_once(output.get_blob_client(f'{job_id}/clip.srt'), clip.with_suffix('.srt').read_bytes(), 'text/plain; charset=utf-8')
        with clip.open('rb') as file:
            save_once(result, file, 'video/mp4')


def run():
    account = os.environ['PEAKCUT_STORAGE_ACCOUNT']
    credential = ManagedIdentityCredential(client_id=os.environ['AZURE_CLIENT_ID'])
    queues = QueueServiceClient(f'https://{account}.queue.core.windows.net', credential=credential)
    queue = queues.get_queue_client('media-jobs')
    message = queue.receive_message(visibility_timeout=1200)
    if message is None:
        return
    poison = queues.get_queue_client('media-jobs-poison')
    try:
        job_id, language, etag = parse_message(message.content)
    except ValueError:
        poison.send_message(message.content)
        queue.delete_message(message)
        return
    table = TableClient(f'https://{account}.table.core.windows.net', 'MediaJobs', credential=credential)
    blobs = BlobServiceClient(f'https://{account}.blob.core.windows.net', credential=credential)

    def status(state):
        table.upsert_entity({'PartitionKey': 'pilot', 'RowKey': job_id, 'state': state})

    if message.dequeue_count > 3:
        if blobs.get_blob_client('outputs', f'{job_id}/clip.mp4').exists():
            status('Completed')
        else:
            poison.send_message(message.content)
            status('Failed')
        queue.delete_message(message)
        return
    status('Processing')
    try:
        process(blobs, job_id, language, etag)
    except ValueError as error:
        print(f'Invalid media or options: {error}', flush=True)
        poison.send_message(message.content)
        status('Failed')
    else:
        status('Completed')
    queue.delete_message(message)


if __name__ == '__main__':
    run()
