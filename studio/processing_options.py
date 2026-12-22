"""Deployment-controlled speech choices shared by video jobs and Studio tasks."""
from dataclasses import asdict, replace
import hashlib

import numpy as np
from . import speech, transcribe, fetch_model, config

def request(options):
    if not isinstance(options.get('asr_provider', 'legacy'), str) or not isinstance(options.get('lang', 'en'), str):
        raise ValueError('Choose a speech provider and language by name.')
    return speech.TranscriptionRequest(
        provider=options.get('asr_provider', 'legacy'), language=options.get('lang', 'en'),
        model=config.WHISPER_MODEL, revision=config.WHISPER_REVISION, threads=config.WHISPER_THREADS)


def legacy_identity(lang):
    """Fingerprint installed artifacts, without publishing their paths or touching weights in memory."""
    if transcribe.REMOTE:
        # Remote servers cannot be fingerprinted by inspecting local files. An administrator must
        # change this identity when deploying different remote weights; unversioned means no reuse.
        return 'remote:' + config.ASR_MODEL_REVISION
    directory = fetch_model.folder(lang)
    digest = hashlib.sha256()
    for path in sorted(directory.glob('*')):
        if path.is_file():
            stat = path.stat()
            digest.update(f'{path.name}:{stat.st_size}:{stat.st_mtime_ns}'.encode())
    return 'local-stat-v1:' + digest.hexdigest()


def snapshot(options):
    chosen = request(options)
    identity = legacy_identity(chosen.language) if chosen.provider == 'legacy' else chosen.revision
    if chosen.provider == 'legacy':
        chosen = replace(chosen, revision=identity)
    return {'schema': 1, 'request': asdict(chosen),
            'artifact_identity': identity}


def available(saved):
    chosen = speech.TranscriptionRequest(**saved['request'])
    if chosen.provider == 'legacy':
        return bool(transcribe.REMOTE) or fetch_model.ready(chosen.language)
    return speech.capabilities(chosen)['faster-whisper']['installed'] and speech.prepared(chosen)


def recognize(pcm, saved, on_progress=None, check_cancel=None):
    chosen = speech.TranscriptionRequest(**saved['request'])
    return speech.transcribe_audio(np.asarray(pcm, dtype=np.float32)/32768., chosen,
                                  on_progress=on_progress, check_cancel=check_cancel)


def capabilities():
    from . import content_profiles
    chosen=request({'asr_provider':'faster-whisper'})
    result=speech.capabilities(chosen)
    result['legacy']['remote_available']=bool(transcribe.REMOTE)
    result['faster-whisper']['quality_note']='Optional model: validate your language and content before relying on captions.'
    result['faster-whisper']['prepare']=(f'python -m studio.speech prepare --model {chosen.model} --revision {chosen.revision}')
    result['profiles']=[{'id':key,'label':value['label']} for key,value in content_profiles.registry().items()]
    return result
