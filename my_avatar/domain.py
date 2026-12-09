"""Pure, reproducible Schwartz calculations and dialogue validation."""
import hashlib
import json
import math
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from difflib import SequenceMatcher

VALUES = ('自主性', '刺激', '快楽', '達成', '権力', '安全', '同調', '伝統', '博愛', '普遍主義')
VERSION = 'my-avatar-1'
JST = timezone(timedelta(hours=9))


def day_jst(now=None):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError('Timezone-aware timestamp required')
    return now.astimezone(JST).date().isoformat()


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError('Numeric range invalid')
    return float(value)


@dataclass(frozen=True)
class LearningConfig:
    prior_weight: float = 5
    quantity_target: float = 8
    diversity_target: float = 5
    similarity: float = .88

    def __post_init__(self):
        number(self.prior_weight, 0, 100)
        number(self.quantity_target, .1, 1000)
        number(self.diversity_target, .1, 1000)
        number(self.similarity, 0, 1)


def normalized(text):
    return ''.join(unicodedata.normalize('NFKC', str(text)).lower().split())


def unique_evidence(rows, config=LearningConfig()):
    """Original IDs first; near-identical confirmed text contributes only once."""
    result, origins, texts = [], set(), []
    for row in sorted(rows, key=lambda r: str(r['source_id'])):
        if row.get('confirmed') is not True:
            continue
        origin = row.get('origin_id') or row['source_id']
        text = normalized(row.get('text', '') + '\n' + row.get('reason', ''))
        if not text or origin in origins:
            continue
        origins.add(origin)
        if any(SequenceMatcher(None, text, old).ratio() >= config.similarity for old in texts):
            continue
        texts.append(text)
        result.append(row)
    return result


def calculate(rows, value, prior=0, config=LearningConfig()):
    if value not in VALUES:
        raise ValueError('Unknown Schwartz value')
    prior = number(prior, -100, 100)
    evidence = unique_evidence(rows, config)
    numerator, denominator = config.prior_weight * prior, config.prior_weight
    items = []
    for row in evidence:
        item = next((a for a in row.get('assessments', []) if a['value'] == value), None)
        if item is None:
            continue
        r = number(item['relevance'], 0, 100)
        s = number(item['importance'], -100, 100)
        if not r:
            continue
        numerator += r * s
        denominator += r
        items.append((row, item, r / 100))
    score = 50 + (numerator / denominator if denominator else 0) / 2
    q = min(100, 100 * sum(r for _, _, r in items) / config.quantity_target)
    contexts = []
    for situation in sorted({normalized(a['situation']) for _, a, _ in items if a.get('situation', '').strip()}):
        if not any(SequenceMatcher(None,situation,old).ratio() >= config.similarity for old in contexts):
            contexts.append(situation)
    d = min(100, 100 * len(contexts) / config.diversity_target)
    # Specificity requires actual user-supplied reasons/conditions; AI cannot manufacture it.
    c = (sum(100 * sum(bool(str(a.get(k, '')).strip()) for k in ('reason', 'priority', 'exception')) / 3 * r
             for _, a, r in items) / sum(r for _, _, r in items)) if items else 0
    uncertainty = max((number(a.get('uncertainty', 0), 0, 100) for _, a, _ in items), default=0)
    learning = (.4 * q + .3 * d + .3 * c) * (1 - uncertainty / 100)
    return dict(value=value, score=round(score, 2), learning=round(learning, 2),
                q=round(q, 2), d=round(d, 2), c=round(c, 2), uncertainty=uncertainty,
                evidence_ids=[row['source_id'] for row, _, _ in items], prior=prior,
                interpretation=' / '.join(a['interpretation'] for _, a, _ in items[-3:]),
                unknowns=list(dict.fromkeys(a['unknown'] for _, a, _ in items if a.get('unknown'))),
                conditions=[a['situation'] + ': ' + a.get('priority', '') for _, a, _ in items],
                confirmation_status='user_evidence_ai_interpretation' if items else 'unconfirmed_hypothesis',
                version=VERSION)


def choose_growth(profiles, recent=()):
    by_value = {p['value']: p for p in profiles}
    # Repeated uncorrected dialogues receive a temporary exploration penalty.
    window=list(recent)[-5:]
    candidates=[v for v in VALUES if window.count(v)<2] or list(VALUES)
    return min(candidates, key=lambda v: (by_value.get(v, {}).get('learning', 0) + 15 * window.count(v), VALUES.index(v)))


def recommendation_score(scores):
    return sum(number(scores[k], 0, 100) * weight for k, weight in
               (('interest', .35), ('timeliness', .2), ('discussion', .2), ('freshness', .15), ('relevance', .1)))


def validate_dialogue(data, news_ids=(), memory_ids=(), mode='daily', target=None):
    if not isinstance(data, dict) or data.get('conversation_mode') != mode:
        raise ValueError('Dialogue mode mismatch')
    for k in ('conversation_title', 'topic_summary'):
        if not isinstance(data.get(k), str) or not data[k].strip():
            raise ValueError('Missing dialogue text')
    if data.get('target_value_type') != target:
        raise ValueError('Growth target mismatch')
    if not isinstance(data.get('topic_source_ids'), list) or not set(data['topic_source_ids']) <= set(news_ids):
        raise ValueError('Unknown news reference')
    opponent = data.get('opponent_profile')
    if not isinstance(opponent, dict) or any(not isinstance(opponent.get(k), str) or not opponent[k].strip() for k in ('name', 'role', 'stance')):
        raise ValueError('Missing fictional opponent')
    messages = data.get('messages')
    if not isinstance(messages, list) or len(messages) != 6:
        raise ValueError('Exactly six messages required')
    for i, message in enumerate(messages):
        if message.get('turn_index') != i or isinstance(message.get('turn_index'), bool) or message.get('speaker') != ('opponent' if i % 2 == 0 else 'avatar'):
            raise ValueError('Invalid turn order')
        if not isinstance(message.get('text'), str) or not message['text'].strip():
            raise ValueError('Empty message')
        refs = message.get('referenced_memory_ids')
        if not isinstance(refs, list) or not set(refs) <= set(memory_ids):
            raise ValueError('Unknown memory reference')
    return data
