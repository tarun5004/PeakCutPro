"""Pure, versioned content strategies. Heuristic confidence is not probability.

PEAKCUT_CONTENT_PROFILES_FILE is a trusted deployment setting, never a request
parameter. Returned dictionaries are independent JSON snapshots; callers may
serialize or modify their own copy without changing another job or the registry.
"""

import copy
import json
import math
import os
from pathlib import Path
import re


IDS = ('gaming', 'podcast', 'lecture', 'spiritual', 'music', 'sports',
       'entertainment', 'news', 'general')
COMPONENTS = ('hook', 'relevance', 'context', 'clarity', 'value', 'audio', 'visual', 'boundary')


def _number(value, minimum=0, maximum=None):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value < minimum
            or (maximum is not None and value > maximum)):
        raise ValueError('Expected a finite number within the allowed range')
    return value


def _weights(value):
    if not isinstance(value, dict) or set(value) != set(COMPONENTS):
        raise ValueError('Weights require exactly eight scoring components')
    values = {key: _number(value[key]) for key in COMPONENTS}
    # Scale first to avoid overflow for otherwise valid large finite weights.
    scale = max(values.values())
    if scale == 0:
        raise ValueError('Weights must have a positive total')
    total = sum(v / scale for v in values.values())
    return {key: (v / scale) / total for key, v in values.items()}


def _text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 2000:
        raise ValueError('Profile instructions must be nonempty bounded text')


def registry():
    """Load and validate trusted JSON; return independent normalized profiles."""
    path = os.environ.get('PEAKCUT_CONTENT_PROFILES_FILE') or Path(__file__).with_suffix('.json')
    try:
        with open(path, encoding='utf-8') as stream:
            raw = stream.read(262145)
        if len(raw) > 262144:
            raise ValueError('Content profile configuration is too large')
        config = json.loads(raw)
        if not isinstance(config, dict) or set(config) != {'version', 'profiles'}:
            raise ValueError('Expected version and profiles')
        version = config['version']
        if type(version) is not int or version < 1:
            raise ValueError('Profile version must be a positive integer')
        profiles = config['profiles']
        if not isinstance(profiles, dict) or set(profiles) != set(IDS):
            raise ValueError('Configuration must contain all nine content profiles')
        for profile in profiles.values():
            if not isinstance(profile, dict) or set(profile) != {
                    'label', 'selection', 'context', 'duration', 'weights',
                    'instructions', 'signals', 'metadata', 'keywords'}:
                raise ValueError('Invalid profile fields')
            for key in ('label', 'selection', 'context', 'instructions', 'metadata'):
                _text(profile[key])
            duration = profile['duration']
            if not isinstance(duration, dict) or set(duration) != {'min', 'max'}:
                raise ValueError('Duration needs min and max seconds')
            _number(duration['min'], minimum=1)
            _number(duration['max'], minimum=duration['min'])
            signals = profile['signals']
            if not isinstance(signals, dict) or set(signals) != {'audio', 'visual'}:
                raise ValueError('Audio and visual preferences required')
            for value in signals.values():
                _text(value)
            keywords = profile['keywords']
            if not isinstance(keywords, list) or len(keywords) > 64:
                raise ValueError('Expected bounded keyword list')
            for keyword in keywords:
                _text(keyword)
            profile['weights'] = _weights(profile['weights'])
            profile['version'] = version
        return profiles
    except (OSError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise ValueError('Invalid content profile configuration') from exc


def classify(title, transcript='', *, threshold=.65):
    """Bounded English/Hindi keyword evidence, not learned or calibrated quality.

    Two distinct signals are required for the default threshold. Match whole
    phrases (including Unicode); a single mention cannot settle the category.
    Source text is only searched and is never included in prompt instructions.
    """
    _number(threshold, maximum=1)
    if not isinstance(title, str) or not isinstance(transcript, str):
        raise ValueError('Title and transcript must be text')
    text = (title[:1000] + ' ' + transcript[:24000]).casefold()
    ranked = []
    for identifier, profile in registry().items():
        if identifier == 'general':
            continue
        keywords = dict.fromkeys(word.casefold() for word in profile['keywords'])
        evidence = [word for word in keywords
                    if re.search(r'(?<!\w)' + re.escape(word) + r'(?!\w)', text)]
        ranked.append({'id': identifier, 'score': len(evidence), 'evidence': evidence})
    ranked.sort(key=lambda item: -item['score'])
    best = ranked[0]
    # Penalize competing categories; numbers express rule strength only.
    confidence = min(.95, best['score'] * .36) / (1 + ranked[1]['score'] * .5)
    resolved = best['id'] if confidence >= threshold and best['score'] else 'general'
    return {'resolved': resolved, 'candidate': best['id'] if best['score'] else 'general',
            'confidence': confidence, 'confidence_kind': 'heuristic',
            'threshold': threshold, 'evidence': best['evidence'], 'alternatives': ranked}


def resolve_profile(requested='auto', classification=None, overrides=None):
    """Resolve manual/auto choice into a fresh JSON snapshot.

    Request overrides accept only complete weight maps. Deployment config owns
    prompts and strategy rules; source text cannot supply instructions or paths.
    """
    profiles = registry()
    if not isinstance(requested, str) or requested not in (*IDS, 'auto'):
        raise ValueError('Unknown content profile')
    confidence = None
    resolved, source = requested, 'manual'
    if requested == 'auto':
        classification = classification or {}
        if not isinstance(classification, dict):
            raise ValueError('Classification must be a dictionary')
        confidence = _number(classification.get('confidence', 0), maximum=1)
        threshold = _number(classification.get('threshold', .65), maximum=1)
        candidate = classification.get('resolved', 'general')
        if candidate not in IDS:
            raise ValueError('Unknown classified profile')
        resolved = candidate if confidence >= threshold else 'general'
        source = 'heuristic' if resolved != 'general' else 'fallback'
    snapshot = copy.deepcopy(profiles[resolved])
    if overrides is not None:
        if not isinstance(overrides, dict) or set(overrides) - {'weights'}:
            raise ValueError('Only scoring weights may be overridden')
        if 'weights' in overrides:
            snapshot['weights'] = _weights(overrides['weights'])
    snapshot.update(requested=requested, resolved=resolved, source=source, confidence=confidence)
    return snapshot


def prompt_guidance(snapshot):
    """Format an already trusted resolved snapshot, without source evidence."""
    return '\n'.join([
        'Preserve the original speaker meaning; retain complete context and sentence boundaries.',
        snapshot['selection'], snapshot['context'], snapshot['instructions'], snapshot['metadata'],
        f"Preferred duration: {snapshot['duration']['min']}-{snapshot['duration']['max']} seconds.",
        f"Audio: {snapshot['signals']['audio']}", f"Visual: {snapshot['signals']['visual']}",
    ])
