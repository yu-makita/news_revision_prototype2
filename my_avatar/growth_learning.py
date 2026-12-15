"""Growth targets are review obligations, never confirmed personal evidence."""
from .domain import VALUES


def learning_context(conversation):
    if conversation.get('conversation_mode') != 'growth':return {}
    target=conversation.get('target_value_type')
    if target not in VALUES:return {}
    from .free_story import VALUE_MEANINGS
    metadata=conversation.get('generation_metadata') or {}
    return dict(growth_context=dict(target=target,definition=VALUE_MEANINGS[target],
                perspective=conversation.get('perspective',metadata.get('perspective')),
                conflict=conversation.get('conflict',metadata.get('conflict')),
                story=conversation.get('story',metadata.get('story')),
                is_personal_evidence=False))


INSTRUCTION='''
今回はgrowth_context.targetの成長対話。対象価値観は必ず検討し、target_reviewに対象名・判定・理由を返す。
判定はrelated（本人の確定発言から関係する判断が分かる）、unrelated（今回の訂正・承認は対象と無関係）、insufficient（判断材料不足）。
対象はassessmentsにも必ず1件含める。relatedでは関連度を正とし、重視しない判断も負方向の重視度で評価する。
unrelated/insufficientでは対象のrelevanceとimportanceを0にし、interpretation/unknownおよびreportがあればその根拠欄に理由や不足を記す。
その他9価値観は関連のあるものだけ評価し、無関係なものは省略する。
対象として選ばれた事実、story、perspective、conflictは分析の着眼点と会話の文脈であり、本人の価値観の根拠ではない。
文脈で短い確定発言の対象を解釈してよいが、未承認のAI発言を本人の意見として採用しない。
対象というだけで関連度・重視度を高くせず、口調だけの訂正から新しい判断を捏造しない。評点や学習度の上昇を目的にしない。
'''


def review_schema(base,target):
    import copy
    schema=copy.deepcopy(base)
    schema['properties']['target_review']=dict(type='object',additionalProperties=False,
        properties=dict(value=dict(type='string',enum=[target]),
                        status=dict(type='string',enum=['related','unrelated','insufficient']),
                        explanation=dict(type='string',minLength=1)),
        required=['value','status','explanation'])
    schema['required'].append('target_review')
    return schema


def validate_review(data,target):
    review=data['target_review']
    items=[a for a in data['assessments'] if a['value']==target]
    if len(items)!=1 or not review['explanation'].strip():raise ValueError('Missing growth target assessment')
    item=items[0]
    if review['status']=='related':
        if item['relevance']<=0:raise ValueError('Related target needs positive relevance')
    elif item['relevance']!=0 or item['importance']!=0:
        raise ValueError('Unsupported target must not contribute to learning')
