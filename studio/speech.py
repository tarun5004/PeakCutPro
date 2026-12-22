"""Explicit, optional speech providers. Importing this module never prepares a model."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import asdict, dataclass, replace
import copy
import hashlib
import importlib.util
import json
import math
import threading
import time

import numpy as np

from . import config, ctx

SCHEMA = 1
_LANGUAGES = {'legacy': ('en', 'ar'), 'faster-whisper': ('auto', 'en', 'ar', 'hi', 'hinglish')}
_cache = OrderedDict()
_gate = threading.Lock()
_model = None
_model_key = None


@dataclass(frozen=True)
class TranscriptionRequest:
    provider: str = 'legacy'
    model: str = 'tiny'
    revision: str = 'main'
    language: str = 'en'
    device: str = 'cpu'
    threads: int = 2
    fallback: str | None = None

    def __post_init__(self):
        if self.provider not in _LANGUAGES or self.language not in _LANGUAGES[self.provider]:
            raise ValueError('Choose a provider supporting the requested language; Hindi needs faster-whisper.')
        if self.device != 'cpu' or type(self.threads) is not int or not 1 <= self.threads <= 4:
            raise ValueError('Use CPU with one to four recognition threads.')
        if self.model not in ('tiny','base','small','medium','large-v3','large-v3-turbo'):
            raise ValueError('Unknown optional speech model.')
        if not isinstance(self.revision,str) or not self.revision or len(self.revision)>128:
            raise ValueError('Supply a model revision.')
        if self.fallback is not None and (self.fallback == self.provider or self.fallback not in _LANGUAGES or
                                          self.language not in _LANGUAGES[self.fallback]):
            raise ValueError('Fallback must support the same requested language.')


@dataclass(frozen=True)
class TranscriptResult:
    words: list
    segments: list
    language: str
    language_confidence: float | None
    timing_quality: str
    provider: str
    model: str
    revision: str
    duration: float
    elapsed: float
    warnings: list

    def to_dict(self):
        return copy.deepcopy(asdict(self))


def _model_folder(request):
    identity = json.dumps([request.model,request.revision],separators=(',',':')).encode()
    return config.MODELS_DIR / 'whisper' / hashlib.sha256(identity).hexdigest()


def prepared(request):
    """Check local artifacts only; does not import a recognizer or fetch anything."""
    if request.provider == 'legacy':
        from . import fetch_model
        return fetch_model.ready(request.language)
    return all((_model_folder(request) / name).is_file() for name in ('model.bin','config.json','tokenizer.json'))


def capabilities(request=None):
    from . import fetch_model
    request = request or TranscriptionRequest(provider='faster-whisper')
    return {
        'legacy': {'languages':list(_LANGUAGES['legacy']), 'models':{k:fetch_model.ready(k) for k in ('en','ar')}},
        'faster-whisper': {'languages':list(_LANGUAGES['faster-whisper']),
                           'installed':importlib.util.find_spec('faster_whisper') is not None,
                           'model_ready':prepared(request) if request.provider == 'faster-whisper' else False,
                           'model':request.model, 'revision':request.revision,
                           'prepare':'Install requirements-asr.txt, then python -m studio.speech prepare --model tiny --revision <revision>'}}


def _get_model(request):
    global _model, _model_key
    path = _model_folder(request)
    if not prepared(request):
        raise RuntimeError('Optional speech model is not prepared. Run python -m studio.speech prepare explicitly.')
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise RuntimeError('Install requirements-asr.txt in the chosen environment first.') from None
    key = (str(path),request.threads)
    if key != _model_key:
        _model = None
        _model_key = None
        _model = WhisperModel(str(path),device='cpu',compute_type='int8',cpu_threads=request.threads,
                              num_workers=1,local_files_only=True)
        _model_key = key
    return _model


def _bounds(start,end,duration,previous):
    if (isinstance(start,bool) or isinstance(end,bool) or not isinstance(start,(int,float)) or
        not isinstance(end,(int,float)) or not math.isfinite(start) or not math.isfinite(end) or
        not 0 <= start <= end <= duration + .001 or start < previous):
        raise ValueError('Speech provider returned invalid or unordered timestamps.')
    return float(start),min(float(end),duration)


def _canonical_legacy(words, duration):
    # Legacy adds caption display holds (up to 600ms) and an 80ms minimum.
    # Validate that representation first; only then remove holds crossing the
    # next word or source boundary. Do not hide reversed/nonfinite timestamps.
    words = copy.deepcopy(words)
    previous_start = 0.
    for row in words:
        start, end = _bounds(row['s'], row['e'], duration + .61, previous_start)
        if start > duration + .01:
            raise ValueError('Legacy word starts beyond the source audio.')
        row['s'], row['e'] = min(start, duration), end
        previous_start = start
    for index, row in enumerate(words):
        next_start = words[index + 1]['s'] if index + 1 < len(words) else duration
        row['e'] = min(row['e'], next_start, duration)
    return words


def _run(audio,request,progress,cancel):
    duration = len(audio)/16000
    if request.provider == 'legacy':
        from . import transcribe, fetch_model
        def report(value):
            cancel()
            if progress: progress(value)
        words = transcribe.transcribe(audio * 32768.,on_progress=report,lang=request.language)
        cancel()
        return words,[],request.language,None,'word',fetch_model.MODELS[request.language][1],request.revision,[]
    model = _get_model(request)
    cancel()
    segments,info = model.transcribe(audio, language=None if request.language=='auto' else
                                    'hi' if request.language=='hinglish' else request.language,
                                    word_timestamps=True,beam_size=1)
    words, rows, missing = [],[],False
    for segment in segments:
        cancel()
        rows.append({'s':segment.start,'e':segment.end,'text':segment.text})
        if segment.words:
            words.extend({'w':w.word.strip(),'s':w.start,'e':w.end} for w in segment.words if w.word.strip())
        else:
            missing=True
        if progress: progress(min(1.,segment.end/duration))
    cancel()
    return words,rows,info.language,info.language_probability,'segment-only' if missing else 'word',request.model,request.revision,(['Some segments lack word alignment.'] if missing else [])


def transcribe_audio(pcm_16k_mono, request, on_progress=None, check_cancel=None):
    """Transcribe float PCM; callbacks may raise to cancel. No automatic model downloads.

    Cache is bounded per process, owner-scoped and successful-result-only; callers must persist
    their own stage checkpoint for process restarts. Legacy native decoding cannot be interrupted
    mid-native-call; cancellation is checked at progress and provider boundaries.
    """
    if not isinstance(request,TranscriptionRequest): raise TypeError('Use TranscriptionRequest.')
    audio = np.asarray(pcm_16k_mono,dtype=np.float32)
    if audio.ndim!=1 or not len(audio) or not np.isfinite(audio).all() or np.max(np.abs(audio))>1:
        raise ValueError('Supply nonempty finite mono float PCM at 16000 Hz, between -1 and 1.')
    cancel = check_cancel or (lambda: None)
    cancel()
    owner = ctx.uid()
    identity = [SCHEMA,owner,hashlib.sha256(audio.tobytes()).hexdigest(),asdict(request)]
    key = hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
    while not _gate.acquire(timeout=.1): cancel()
    try:
        cancel()
        if key in _cache:
            _cache.move_to_end(key)
            return copy.deepcopy(_cache[key])
        started = time.monotonic()
        try:
            raw = _run(audio,request,on_progress,cancel)
            used = request.provider
        except InterruptedError:
            raise
        except (RuntimeError,ImportError,OSError):
            cancel()
            if request.fallback is None: raise
            alternative = replace(request,provider=request.fallback,fallback=None)
            raw = _run(audio,alternative,on_progress,cancel)
            used = alternative.provider
        words,segments,lang,confidence,quality,model,revision,warnings = raw
        duration = len(audio)/16000
        if used == 'legacy':
            words = _canonical_legacy(words, duration)
        for rows in (words,segments):
            previous=0.
            for row in rows:
                row['s'],row['e']=_bounds(row['s'],row['e'],duration,previous)
                previous=row['e']
        expected = 'hi' if request.language == 'hinglish' else request.language
        if expected != 'auto' and lang != expected:
            raise ValueError('Speech provider did not preserve the requested language.')
        if lang not in ('en','ar','hi'):
            raise ValueError('Speech provider detected an unsupported language; choose a language explicitly.')
        if confidence is not None and (not isinstance(confidence,(int,float)) or not math.isfinite(confidence) or not 0<=confidence<=1):
            raise ValueError('Invalid language confidence.')
        cancel()
        result=TranscriptResult(words,segments,lang,confidence,quality,used,model,revision,duration,time.monotonic()-started,warnings)
        # Bound both result count and serialized footprint; large transcripts are checkpointed by callers.
        if len(json.dumps(result.to_dict(),allow_nan=False).encode()) <= 2_000_000:
            _cache[key]=copy.deepcopy(result)
            while len(_cache)>16: _cache.popitem(last=False)
        return result
    finally:
        _gate.release()


def main():
    import argparse
    parser=argparse.ArgumentParser(description='Explicit optional model preparation; may download model files.')
    parser.add_argument('command',choices=['prepare'])
    parser.add_argument('--model',default='tiny')
    parser.add_argument('--revision',required=True)
    args=parser.parse_args()
    request=TranscriptionRequest(provider='faster-whisper',model=args.model,revision=args.revision)
    from huggingface_hub import snapshot_download
    snapshot_download(repo_id='Systran/faster-whisper-'+request.model,revision=request.revision,
                      local_dir=str(_model_folder(request)),allow_patterns=['model.bin','config.json','tokenizer.json','vocabulary.*','preprocessor_config.json'])
    print('Optional model prepared. Run a licensed-sample recognition check before enabling it.')


if __name__=='__main__': main()
