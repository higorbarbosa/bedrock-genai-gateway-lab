import re, json, os, time, uuid
import boto3

RELEASE = 'v1'
POLICY = {'support': 'micro', 'finance': 'micro', 'hr': 'micro'}
SYSTEM = 'Write a short internal brief. Preserve amounts. Do not invent details.'
MODEL = 'us.amazon.nova-micro-v1:0'


def allowed(team, model):
    return team in POLICY and POLICY[team] == model == 'micro'


def filter_text(runtime, text, source):
    reply = runtime.apply_guardrail(guardrailIdentifier=os.environ['GUARD'],
        guardrailVersion=os.environ['REV'], source=source, content=[{'text': {'text': text}}])
    output = text if reply['action'] == 'NONE' else ''.join(x['text'] for x in reply.get('outputs', []))
    if not output or output == 'POLICY_BLOCK':
        raise ValueError('Policy blocked')
    # Also enforce the lab's two known contact formats before inference.
    output = re.sub(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+[.][A-Za-z]{2,}', '{EMAIL}', output)
    output = re.sub(r'[+]1 [0-9]{3}-[0-9]{3}-[0-9]{4}', '{PHONE}', output)
    return output, output != text


def generate(runtime, text):
    result = runtime.converse(modelId=MODEL, system=[dict(text=SYSTEM)],
        messages=[dict(role='user', content=[dict(text=text)])],
        inferenceConfig=dict(temperature=0, maxTokens=100))
    return result['output']['message']['content'][0]['text'], result['usage']['totalTokens']


def handler(event, context):
    # Only direct IAM-authorized Lambda probes have this shape.
    if event.get('probe') and 'requestContext' not in event:
        if RELEASE == 'v3' and event['probe'] == 'legacy':
            raise RuntimeError('Synthetic legacy contract regression')
        return {'release': RELEASE}
    start = time.monotonic()
    table = boto3.resource('dynamodb').Table(os.environ['LAB'])
    team = event['requestContext']['authorizer']['claims']['cognito:username']
    def respond(code, **data):
        headers = {'Access-Control-Allow-Origin': os.environ['ORIGIN'], 'Content-Type':'application/json'}
        return dict(statusCode=code, headers=headers, body=json.dumps(data, default=int))
    body = json.loads(event.get('body') or '{}')
    if body.get('action') == 'history':
        items = table.scan(ConsistentRead=True)['Items']
        rows = [r for r in items if r.get('team') == team or 'stage' in r]
        return respond(200, release=RELEASE, team=team, rows=sorted(rows,key=lambda x:x['pk'],reverse=True)[:60])
    def record(status, code, tokens=0, **data):
        meta = dict(pk=str(time.time_ns())+'-'+uuid.uuid4().hex[:6], team=team,
                    release=RELEASE, status=status, tokens=tokens, ms=round((time.monotonic()-start)*1000))
        table.put_item(Item=meta)
        return respond(code, **meta, **data)
    if not allowed(team,body.get('model')):
        return record('Model denied',403)
    text = body.get('text')
    if not isinstance(text,str) or not 1 <= len(text.strip()) <= 1200:
        return record('Invalid input',400)
    runtime = boto3.client('bedrock-runtime')
    try:
        clean, masked = filter_text(runtime,text,'INPUT')
        answer,tokens = generate(runtime,clean)
        safe, changed = filter_text(runtime,answer,'OUTPUT')
        return record('Masked' if masked or changed else 'Allowed',200,tokens,filtered=clean,answer=safe)
    except ValueError:
        return record('Blocked',403)
