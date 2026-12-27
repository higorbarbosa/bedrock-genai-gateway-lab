"""Run only in the lab CodeBuild project. Never accept external source archives."""
import time, io, json, os, ast, zipfile, collections
from pathlib import Path
import boto3

name=os.environ['LAB']
spec=json.loads(Path('candidate.json').read_text())
v=spec['release']
db=boto3.resource('dynamodb').Table(name)
fn=boto3.client('lambda')
cd=boto3.client('codedeploy')


def note(stage,detail):
    print(v,stage,detail,flush=True)
    db.put_item(Item=dict(pk=str(time.time_ns()),stage=stage,release=v,detail=str(detail)))


def check(ok,why):
    if not ok:
        note('Rejected',why)
        raise RuntimeError(why)


def tests():
    text=Path('index.py').read_text()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node,ast.Call):
            check(getattr(node.func,'id','') not in ('eval','exec') and
                  getattr(node.func,'attr','') not in ('system','popen'),'Unsafe call')
    policies=json.loads(Path('permissions.json').read_text())
    for statement in policies:
        for field in ['Action','Resource']:
            values=statement[field]
            for value in values if isinstance(values,list) else [values]:
                check(value!='*','Unrestricted '+field)
    note('Static checks','No forbidden calls or unrestricted gateway grants')
    import index
    check(index.allowed('support','micro') and not index.allowed('support','pro')
          and not index.allowed('guest','micro'),'Model policy')
    check('Preserve amounts' in index.SYSTEM,'Prompt regression: missing amount instruction')
    note('Unit tests','Policy and prompt contract passed')
    # Run a deterministic privacy fixture against the provisioned guardrail.
    for key in ['GUARD','REV']:
        os.environ[key]=spec[key]
    runtime=boto3.client('bedrock-runtime')
    clean,masked=index.filter_text(runtime,'Email sam@example.com about the $42 refund.','INPUT')
    check(masked and 'sam@example.com' not in clean,'PII fixture')
    answer,tokens=index.generate(runtime,clean)
    check('42' in answer and tokens>0,'Amount regression')
    from unittest.mock import patch
    os.environ['ORIGIN']='https://example.org'
    event=dict(requestContext={'authorizer':{'claims':{'cognito:username':'support'}}},
               body=json.dumps(dict(model='micro',text='Sample')))
    with patch('index.boto3.resource'),patch('index.boto3.client'),patch('index.filter_text',return_value=('Sample',False)),patch('index.generate',return_value=(answer,tokens)):
        response=index.handler(event,None)
        payload=json.loads(response['body'])
        check(response['statusCode']==200 and payload['tokens']==tokens and payload['answer']=='Sample','JSON contract')
    note('Integration','PII masked and amount retained by Nova Micro')
    return text


def promote(text):
    alias=dict(FunctionName=name,Name='live')
    before=fn.get_alias(**alias)
    check(not before.get('RoutingConfig',{}).get('AdditionalVersionWeights'),'Active canary')
    current=before['FunctionVersion']
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:z.writestr('index.py',text)
    fn.update_function_code(FunctionName=name,ZipFile=buf.getvalue())
    fn.get_waiter('function_updated_v2').wait(FunctionName=name)
    target=fn.publish_version(FunctionName=name,Description=v)['Version']
    app={'version':0.0,'Resources':[{'Gateway':{'Type':'AWS::Lambda::Function','Properties':
         dict(Name=name,Alias='live',CurrentVersion=current,TargetVersion=target)}}]}
    dep=cd.create_deployment(applicationName=name,deploymentGroupName=name,description=v,
        revision=dict(revisionType='AppSpecContent',appSpecContent=dict(content=json.dumps(app))))['deploymentId']
    note('Deploy',dep+'   '+current+' → '+target)
    sampled=False
    for _ in range(102):
        info=cd.get_deployment(deploymentId=dep)['deploymentInfo']
        state=info['status']
        if state in ['Succeeded','Stopped','Failed']:
            note(state,dep+' '+info.get('errorInformation',{}).get('code',''))
            if state!='Succeeded':raise RuntimeError(state)
            return
        weights=fn.get_alias(**alias).get('RoutingConfig',{}).get('AdditionalVersionWeights',{})
        if weights and not sampled:
            note('Canary',str(weights))
            counts=collections.Counter()
            for i in range(80):
                r=fn.invoke(FunctionName=name,Qualifier='live',Payload=b'{"probe":"legacy"}')
                r['Payload'].read()
                counts[r['ExecutedVersion']]+=1
                if 'FunctionError' in r: counts['errors']+=1
                time.sleep(.08)
            note('80 probes',dict(counts))
            sampled=True
        time.sleep(5)
    raise TimeoutError(dep)


if __name__=='__main__':
    note('Build','Testing candidate')
    promote(tests())
