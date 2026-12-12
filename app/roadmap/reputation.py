from datetime import datetime
from hashlib import sha256
from math import exp, floor, fsum, log
from pathlib import Path
from statistics import mean, stdev
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select

from app import models as m
from app.db import get_db
from app.roadmap import matching, models as r
from app.roadmap.common import db_now, digest, enabled, event, fail, finish, lock_chat, read_policy, replay, require, utc
from app.roadmap.dispatch import Action, Key
from app.roadmap.execution import active_dispute, assignment_deal, reviewer
from app.services.auth import get_user

router = APIRouter(prefix='/api')
POLICY = read_policy('learning_policy.json')
LEARNING_HEADS = tuple(POLICY['heads'])


class FeedbackRequest(Action):
    base_version: int = Field(ge=0, strict=True)
    communication: int = Field(ge=1, le=5, strict=True)
    quality: int | None = Field(default=None, ge=1, le=5, strict=True)
    comment: str = Field(default='', max_length=1200)
    visibility: Literal['private', 'moderation'] = 'private'


class FeedbackAction(Action):
    base_revision: int = Field(ge=0, strict=True)
    decision: Literal['approve', 'reject', 'appeal']
    reason: str = Field(min_length=1, max_length=1200)


def completion(db, deal, pilot, actor):
    if not enabled(7):
        return
    assignment = db.get(r.Assignment, deal.id)
    if not assignment or db.get(r.Outcome, ('completion', deal.id)):
        return
    offer = db.get(r.Offer, assignment.offer_id)
    now = db_now(db)
    db.add(r.Outcome(head='completion', entity_id=deal.id, snapshot_id=offer.snapshot_id, value=1, outcome_at=now))
    event(db, 'OutcomeLabelMatured', deal.id, pilot.terms_version, actor, key=f'label:completion:{deal.id}',
          refs={'head': 'completion', 'feature_snapshot_id': offer.snapshot_id,
                'evidence_id': pilot.id, 'outcome_at_utc': utc(now)})


def actor_side(deal, user):
    if deal and (user.id, user.role) in ((deal.customer_id, 'customer'), (deal.provider_id, 'provider')):
        return user.role
    fail(404, 'NOT_FOUND', 'Назначение не найдено')


@router.get('/assignments/{assignment_id}/feedback')
def feedback_history(assignment_id: str, u=Depends(get_user), db=Depends(get_db)):
    require(7)
    role = actor_side(assignment_deal(db, assignment_id), u)
    rows = db.scalars(select(r.Feedback).where(r.Feedback.assignment_id == assignment_id, r.Feedback.role == role)
                      .order_by(r.Feedback.version.desc()))
    return {'versions': [feedback_view(db, row) for row in rows]}


def feedback_decisions(db, row):
    return db.scalars(select(r.FeedbackDecision).where(
        r.FeedbackDecision.assignment_id == row.assignment_id, r.FeedbackDecision.role == row.role,
        r.FeedbackDecision.feedback_version == row.version,
    ).order_by(r.FeedbackDecision.revision.desc())).all()


def feedback_view(db, row):
    return {'version': row.version, 'observed_at': utc(row.observed_at), **row.details,
            'decisions': [{'revision': item.revision, 'decision': item.decision,
                           'reason': item.reason, 'observed_at': utc(item.observed_at)}
                          for item in feedback_decisions(db, row)]}


@router.post('/assignments/{assignment_id}/feedback', status_code=201)
def record_feedback(assignment_id: str, body: FeedbackRequest, key: Key = None, u=Depends(get_user), db=Depends(get_db)):
    require(7)
    deal = assignment_deal(db, assignment_id)
    role = actor_side(deal, u)
    lock_chat(db, deal.chat_id)
    db.refresh(deal)
    command = replay(db, u.id, 'record_feedback', key, [assignment_id, body.model_dump()])
    if command.result is not None:
        return command.result
    pilot = db.scalar(select(m.Pilot).where(m.Pilot.deal_id == deal.id))
    if (not pilot or pilot.status not in ('accepted', 'rejected') or active_dispute(db, deal.id)
            or (body.quality is not None and (pilot.status != 'accepted' or role != 'customer'))):
        fail(409, 'FEEDBACK_NOT_AVAILABLE', 'Учитываются только доступные для оценки завершённые этапы')
    latest = db.scalar(select(r.Feedback.version).where(r.Feedback.assignment_id == deal.id, r.Feedback.role == role)
                       .order_by(r.Feedback.version.desc()).limit(1)) or 0
    if latest != body.base_version:
        fail(409, 'FEEDBACK_VERSION', 'Откройте актуальную версию отзыва')
    new = r.Feedback(assignment_id=deal.id, role=role, version=latest+1, actor_id=u.id, observed_at=db_now(db),
                     details={**body.model_dump(exclude={'base_version'}), 'source_pilot_id': pilot.id,
                              'moderation': 'pending' if body.visibility == 'moderation' else 'private'})
    db.add(new)
    event(db, 'FeedbackRecorded', deal.id, new.version, u.id, key=f'feedback:{deal.id}:{role}:{new.version}',
          command=key, refs={'assignment_id': deal.id, 'actor_role': role, 'feedback_version': new.version})
    return finish(db, command, feedback_view(db, new))


@router.get('/assignments/{assignment_id}/feedback/{role}/{version}/moderation')
def review_feedback(assignment_id: str, role: Literal['customer', 'provider'], version: int,
                    u=Depends(get_user), db=Depends(get_db)):
    require(7)
    deal = assignment_deal(db, assignment_id)
    row = db.get(r.Feedback, (assignment_id, role, version))
    if not deal or not reviewer(u, deal) or not row or row.details['visibility'] != 'moderation':
        fail(404, 'NOT_FOUND', 'Отзыв не найден')
    lock_chat(db, deal.chat_id)
    event(db, 'FeedbackReviewAccess', deal.id, version, u.id, key=f'feedback-access:{deal.id}:{role}:{version}:{u.id}',
          refs={'actor_role': role, 'feedback_version': version})
    return finish(db, None, feedback_view(db, row))


@router.post('/assignments/{assignment_id}/feedback/{role}/{version}/moderation')
def decide_feedback(assignment_id: str, role: Literal['customer', 'provider'], version: int,
                    body: FeedbackAction, key: Key = None, u=Depends(get_user), db=Depends(get_db)):
    require(7)
    deal = assignment_deal(db, assignment_id)
    row = db.get(r.Feedback, (assignment_id, role, version))
    if not deal or not row or row.details['visibility'] != 'moderation' or (
        body.decision == 'appeal' and (u.id != row.actor_id or u.role != role)
        or body.decision != 'appeal' and not reviewer(u, deal)
    ):
        fail(404, 'NOT_FOUND', 'Отзыв не найден')
    lock_chat(db, deal.chat_id)
    command = replay(db, u.id, 'feedback_decision', key, [assignment_id, role, version, body.model_dump()])
    if command.result is not None:
        return command.result
    decisions = feedback_decisions(db, row)
    previous = decisions[0] if decisions else None
    if body.base_revision != (previous.revision if previous else 0):
        fail(409, 'MODERATION_VERSION', 'Откройте актуальную версию решения')
    allowed = {None: {'approve', 'reject'}, 'reject': {'appeal'}, 'appeal': {'approve', 'reject'}, 'approve': set()}
    if body.decision not in allowed[previous.decision if previous else None]:
        fail(409, 'MODERATION_TRANSITION', 'Это действие недоступно на текущем этапе')
    decision = r.FeedbackDecision(assignment_id=assignment_id, role=role, feedback_version=version,
                                  revision=body.base_revision + 1, actor_id=u.id, decision=body.decision,
                                  reason=body.reason)
    db.add(decision)
    event(db, 'FeedbackDecisionRecorded', deal.id, decision.revision, u.id,
          key=f'feedback-decision:{deal.id}:{role}:{version}:{decision.revision}', command=key,
          refs={'actor_role': role, 'feedback_version': version, 'decision': body.decision})
    return finish(db, command, feedback_view(db, row))


def project_simplex(values, lower, upper):
    left = min(x - bound for x, bound in zip(values, upper)) - 1
    right = max(x - bound for x, bound in zip(values, lower)) + 1
    for _ in range(45):
        middle = (left + right) / 2
        total = fsum(min(hi, max(lo, x - middle)) for x, lo, hi in zip(values, lower, upper))
        if total > 1:
            left = middle
        else:
            right = middle
    return [min(hi, max(lo, x - (left + right) / 2)) for x, lo, hi in zip(values, lower, upper)]


class Head:
    def __init__(self):
        self.parent = {mode: [matching.PROFILES[mode][k] / 10_000 for k in matching.FEATURE_IDS]
                       for mode in matching.MODES}
        self.weights = {mode: vector.copy() for mode, vector in self.parent.items()}
        self.bias = 0.0

    def predict(self, x, mix):
        score = fsum(mix[mode] * fsum(w * v for w, v in zip(weights, x)) for mode, weights in self.weights.items())
        logit = self.bias + POLICY['logit_scale'] * (score - .5)
        return 1 / (1 + exp(-max(-40, min(40, logit))))

    def update(self, x, mix, outcome):
        err = outcome - self.predict(x, mix)
        rate = POLICY['learning_rate']
        minimum, maximum = POLICY['head_weight_bounds']
        for mode, weights in self.weights.items():
            gradient = [w + rate * (err * POLICY['logit_scale'] * mix[mode] * (v - .5)
                                    - POLICY['anchor_regularization'] * (w - start))
                        for w, start, v in zip(weights, self.parent[mode], x)]
            self.weights[mode] = project_simplex(gradient, [minimum] * len(x), [maximum] * len(x))
        self.bias = max(-8, min(8, self.bias + rate * err))


def candidate_profiles(heads):
    out = {}
    for mode in matching.MODES:
        parent = [matching.PROFILES[mode][k] for k in matching.FEATURE_IDS]
        lower, upper = [(9 * x + 9) // 10 for x in parent], [11 * x // 10 for x in parent]
        weights = [fsum(POLICY['candidate_head_mix'][name] * heads[name].weights[mode][i] for name in LEARNING_HEADS)
                   for i in range(len(parent))]
        projected = [v * 10_000 for v in project_simplex(weights, [x * .9 / 10_000 for x in parent],
                                                       [x * 1.1 / 10_000 for x in parent])]
        bps = [max(lo, min(hi, floor(p))) for p, lo, hi in zip(projected, lower, upper)]
        for direction in (1, -1):
            while (10_000 - sum(bps)) * direction > 0:
                position = max((i for i in range(len(bps)) if lower[i] <= bps[i] + direction <= upper[i]),
                               key=lambda i: (direction * (projected[i] - bps[i]), -i))
                bps[position] += direction
        out[mode] = dict(zip(matching.FEATURE_IDS, bps))
    return out


def evaluate(rows, heads):
    metrics = {}
    for name in LEARNING_HEADS:
        errors = [(heads[name].predict(x, mix), value) for head, _, _, _, x, mix, value in rows if head == name]
        margins = [(p - y) ** 2 for p, y in errors]
        if len(errors) < 2:
            metrics[name] = {'observations': len(errors)}
            continue
        margin = 1.96 * stdev(margins) / len(margins)**.5
        metrics[name] = {'observations': len(errors), 'brier': mean(margins),
                         'brier_descriptive_interval': [max(0., mean(margins) - margin), min(1., mean(margins) + margin)],
                         'logloss': mean(-log(max(1e-12, p if y else 1 - p)) for p, y in errors)}
    return metrics


def train_shadow(db, cutoff):
    require(7)
    rows = []
    query = select(r.Outcome, r.FeatureSnapshot, m.MatchRun).join(
        r.FeatureSnapshot, r.Outcome.snapshot_id == r.FeatureSnapshot.id
    ).join(m.MatchRun, r.FeatureSnapshot.run_id == m.MatchRun.id).where(
        r.Outcome.outcome_at <= cutoff, r.Outcome.ingested_at <= cutoff,
    ).order_by(r.Outcome.outcome_at, r.Outcome.head, r.Outcome.entity_id)
    for label, snapshot, run in db.execute(query):
        trace = snapshot.trace
        observed = datetime.fromisoformat(trace['observed_at']).replace(tzinfo=None)
        if not observed <= label.outcome_at <= label.ingested_at or trace['schema'] != matching.FEATURE_VERSION:
            continue
        rows.append((label.head, label.entity_id, run.project_id, utc(label.outcome_at),
                     [trace['values'][k] for k in matching.FEATURE_IDS], trace['mix'], label.value))
    # Keep projects out of both splits and do not split simultaneous observations.
    holdout_start = rows[int(.8 * len(rows))][3] if rows else None
    validation = [row for row in rows if row[3] >= holdout_start]
    validation_projects = {row[2] for row in validation}
    training = [row for row in rows if row[3] < holdout_start and row[2] not in validation_projects]
    sizes = {name: sum(row[0] == name for row in training) for name in LEARNING_HEADS}
    adequate = min(sizes.values()) >= POLICY['min_new_mature_labels_per_head']
    report = {'state': 'SHADOW' if adequate else 'INSUFFICIENT_MATURE_LABELS',
              'mode': 'shadow_only', 'training_sizes': sizes, 'data_hash': digest(rows),
              'temporal_holdout_start': holdout_start, 'known_overlap': False,
              'parent': matching.WEIGHT_VERSION, 'policy': POLICY['version'], 'cutoff': utc(cutoff),
              'feature_schema': matching.FEATURE_VERSION, 'public_weights': matching.WEIGHT_VERSION,
              'code_hash': sha256(Path(__file__).read_bytes()).hexdigest()}
    if adequate:
        heads = {name: Head() for name in LEARNING_HEADS}
        report['parent_validation'] = evaluate(validation, heads)
        for name, _, _, _, x, mix, value in training:
            heads[name].update(x, mix, value)
        report['candidate_profiles'] = candidate_profiles(heads)
        report['shadow_validation'] = evaluate(validation, heads)
    version = digest(report)
    previous = db.get(r.ShadowVersion, version)
    if not previous:
        db.add(r.ShadowVersion(id=version, parent=matching.WEIGHT_VERSION, cutoff=cutoff, report=report))
        event(db, 'WeightVersionProposed' if adequate else 'ShadowRunRecorded', version[:36], 1, None,
              key=f'shadow:{version}', refs={'parent_id': matching.WEIGHT_VERSION,
                                            'data_hash': report['data_hash'], 'report_id': version,
                                            'feature_schema_version': matching.FEATURE_VERSION,
                                            'cutoff_utc': report['cutoff']})
        db.commit()
    return {'id': version, **report}
