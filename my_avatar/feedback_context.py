"""Comparison context is never promoted to confirmed personal evidence."""
import copy


def comparison_context(store,uid,messages,message_id,kind,original_text,version=None,include_prior=True):
    profiles=[{k:p[k] for k in ('value','score','learning','learning_version','interpretation','conditions') if k in p} for p in store.profiles(uid)] if include_prior else []
    past=[{k:e[k] for k in ('source_id','text','reason') if k in e} for e in store.evidence(uid) if e.get('confirmed') is True] if include_prior else []
    return dict(version='feedback-context-1',kind=kind,target_message_id=message_id,conversation_version=version,
                original_ai_text=original_text,original_is_prediction_not_user_evidence=True,
                conversation=[dict(id=m.get('id'),speaker=m['speaker'],text=m['text'],is_confirmed_personal_evidence=False) for m in copy.deepcopy(messages)],
                prior_confirmed_evidence=past[-30:],prior_profiles_are_estimates=True,prior_profiles=profiles)


def refresh_prior(store,uid,context):
    result=copy.deepcopy(context)
    fresh=comparison_context(store,uid,[],context['target_message_id'],context['kind'],context['original_ai_text'])
    for key in ('prior_confirmed_evidence','prior_profiles'):result[key]=fresh[key]
    return result
