import boto3, json, time, sys, secrets, getpass, urllib.request, zipfile, io
from pathlib import Path
sys.path.insert(0,'code')
from stack import template
session=boto3.Session(region_name='us-east-1')
cf=session.client('cloudformation')
file=Path('.live.json')
cmd=sys.argv[1]
if cmd=='create':
    if file.exists():sys.exit('Inventory exists. Check status first.')
    name='gate-'+secrets.token_hex(4)
    print('Creating',name,flush=True)
    sid=cf.create_stack(StackName=name,TemplateBody=json.dumps(template(name)),Capabilities=['CAPABILITY_IAM'])['StackId']
    file.write_text(json.dumps(dict(name=name,sid=sid)))
    cf.get_waiter('stack_create_complete').wait(StackName=sid,WaiterConfig=dict(Delay=5,MaxAttempts=100))
d=json.loads(file.read_text())
sid,name=d['sid'],d['name']
if cmd=='delete':
    pipe=session.client('codepipeline')
    try:pipe.delete_pipeline(name=name)
    except pipe.exceptions.PipelineNotFoundException:pass
    info=cf.describe_stacks(StackName=sid)["Stacks"][0]
    b={v["OutputKey"]:v["OutputValue"] for v in info.get("Outputs",[])}.get("Bucket")
    if b and info["StackStatus"]!="DELETE_COMPLETE":
        session.resource("s3").Bucket(b).object_versions.all().delete()
    print('Removing only',name,flush=True)
    cf.delete_stack(StackName=sid)
    cf.get_waiter('stack_delete_complete').wait(StackName=sid,WaiterConfig=dict(Delay=5,MaxAttempts=110))
s=cf.describe_stacks(StackName=sid)['Stacks'][0]
print(name,s['StackStatus'],'us-east-1')
if cmd in ('status','create','delete','verify'):
    items=cf.list_stack_resources(StackName=sid)['StackResourceSummaries']
    for x in items:print(x['LogicalResourceId'].ljust(22),x['ResourceStatus'])
    print(len(items),'resources')
    sys.exit()
if s['StackStatus'] not in ('CREATE_COMPLETE','UPDATE_COMPLETE'):sys.exit('Inspect CloudFormation events')
d.update({x['OutputKey']:x['OutputValue'] for x in s['Outputs']})
if cmd=='sync':
    cf.update_stack(StackName=sid,TemplateBody=json.dumps(template(name)),Capabilities=['CAPABILITY_IAM'])
    cf.get_waiter('stack_update_complete').wait(StackName=sid,WaiterConfig=dict(Delay=5,MaxAttempts=100))
    print('UPDATE_COMPLETE')
    sys.exit()
pipe=session.client('codepipeline')
fn=session.client('lambda')
cd=session.client('codedeploy')
cw=session.client('cloudwatch')
table=session.resource('dynamodb').Table(name)
if cmd in ('bad','v2','v3'):
    try:
        pipe.get_pipeline(name=name)
        exists=True
    except pipe.exceptions.PipelineNotFoundException:exists=False
    if exists:
        last=pipe.list_pipeline_executions(pipelineName=name,maxResults=1)['pipelineExecutionSummaries']
        if last and last[0]['status']=='InProgress':sys.exit('Wait for the current execution')
    src=Path('code/index.py').read_text().replace("RELEASE = 'v1'",f"RELEASE = '{cmd}'")
    if cmd=='bad':src=src.replace('Preserve amounts.','')
    else:src=src.replace('Write a short internal brief.', 'Write a concise internal brief with a next step.')
    permissions=template(name)['Resources']['Runtime']['Properties']['Policies'][0]['PolicyDocument']['Statement']
    pack=io.BytesIO()
    with zipfile.ZipFile(pack,'w') as z:
        z.writestr('index.py',src)
        z.writestr('candidate.json',json.dumps(dict(release=cmd,GUARD=d['Guard'],REV=d['Rev'])))
        z.writestr('permissions.json',json.dumps(permissions))
        for f in ('buildspec.yml','release.py'):z.write('code/'+f,f)
    session.client('s3').put_object(Bucket=d['Bucket'],Key='gateway.zip',Body=pack.getvalue())
    if not exists:
        def action(cat,provider):
            return dict(category=cat,owner='AWS',provider=provider,version='1')
        artifact=[dict(name='Candidate')]
        source=dict(name='Package',actionTypeId=action('Source','S3'),outputArtifacts=artifact,
              configuration=dict(S3Bucket=d['Bucket'],S3ObjectKey='gateway.zip',PollForSourceChanges='false'))
        build=dict(name='VerifyAndRelease',actionTypeId=action('Build','CodeBuild'),inputArtifacts=artifact,
              configuration=dict(ProjectName=name))
        pipe.create_pipeline(pipeline=dict(name=name,roleArn=d['PipelineRole'],pipelineType='V2',
              artifactStore=dict(type='S3',location=d['Bucket']),
              stages=[dict(name='Source',actions=[source]),dict(name='QualityAndCanary',actions=[build])]))
        print('Pipeline created. First execution starts automatically.')
    else:print('Execution',pipe.start_pipeline_execution(name=name)['pipelineExecutionId'])
    print(cmd,'submitted')
if cmd in ('watch','history','audit','inspect'):
    if cmd=='inspect':
        print('REST API   POST /lab/    Cognito user pools')
        print('Bedrock Guardrail',d['Guard'],'version',d['Rev'])
        print('Lambda',name,fn.get_alias(FunctionName=name,Name='live')['FunctionVersion'])
        print('Model   us.amazon.nova-micro-v1:0')
        print('CodeDeploy',cd.get_deployment_group(applicationName=name,deploymentGroupName=name)['deploymentGroupInfo']['deploymentConfigName'])
        print('Alarm',cw.describe_alarms(AlarmNames=[name])['MetricAlarms'][0]['StateValue'])
        sys.exit()
    if cmd=='watch':
        for stage in pipe.get_pipeline_state(name=name)['stageStates']:
            for action in stage['actionStates']:
                r=action.get('latestExecution',{})
                print(stage['stageName'],action['actionName'],r.get('status'),r.get('errorDetails',{}).get('code',''))
        a=fn.get_alias(FunctionName=name,Name='live')
        print('Live version',a['FunctionVersion'],'additional weights',a.get('RoutingConfig',{}).get('AdditionalVersionWeights',{}))
        print('Errors alarm',cw.describe_alarms(AlarmNames=[name])['MetricAlarms'][0]['StateValue'])
    rows=sorted(table.scan(ConsistentRead=True)['Items'],key=lambda r:r['pk'])
    for r in rows:
        if 'stage' in r and cmd!='audit':
            print(time.strftime('%H:%M:%S',time.gmtime(int(r['pk'])/1e9)),r['release'],r['stage'].ljust(14),r['detail'])
        elif cmd=='audit' and 'team' in r:
            print(r['team'].ljust(10),r['release'],r['status'].ljust(16),r['tokens'],'tokens',r['ms'],'ms')
if cmd=='logs':
    for x in session.client('logs').filter_log_events(logGroupName='/aws/codebuild/'+name)['events'][-16:]:
        print(x['message'].strip()[:150])
if cmd=='deployments':
    for i in cd.list_deployments(applicationName=name,deploymentGroupName=name)['deployments'][:5]:
        z=cd.get_deployment(deploymentId=i)['deploymentInfo']
        print(i,z['status'],z.get('creator'),z.get('errorInformation',{}).get('code',''),z['createTime'].strftime('%H:%M:%S'),z.get('completeTime','running'))
    for x in cw.describe_alarm_history(AlarmName=name,HistoryItemType='StateUpdate')['AlarmHistoryItems'][:4]:
        print(x['Timestamp'].strftime('%H:%M:%S'),x['HistorySummary'])
if cmd=='user':
    c=session.client('cognito-idp')
    a=dict(UserPoolId=d['Pool'],Username=sys.argv[2] if len(sys.argv)>2 else 'support')
    password=getpass.getpass('Choose a unique 16+ character lab password (Aa1!): ')
    if len(password)<16:sys.exit('Too short')
    c.admin_create_user(**a,MessageAction='SUPPRESS',TemporaryPassword=password)
    c.admin_set_user_password(**a,Password=password,Permanent=True)
    print(a['Username'],c.admin_get_user(**a)['UserStatus'])
elif cmd=='host':
    amp=session.client('amplify')
    target=dict(appId=d['SiteId'],branchName='main')
    job=amp.create_deployment(**target)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for f in Path('web').glob('*.*'):z.write(f,f.name)
        z.writestr('config.json',json.dumps({k:d[k] for k in ['Client','Api']}))
    try:
        with urllib.request.urlopen(urllib.request.Request(job['zipUploadUrl'],data=buf.getvalue(),method='PUT',
                 headers={'Content-Type':'application/zip'}),timeout=45) as res:print('Uploaded',res.status)
    except Exception:sys.exit('Check Amplify branch and retry')
    target['jobId']=job['jobId']
    amp.start_deployment(**target)
    for _ in range(60):
        status=amp.get_job(**target)['job']['summary']['status']
        print(status,flush=True)
        if status=='SUCCEED':print(d['Url']);break
        if status in ('FAILED','CANCELLED'):sys.exit('Inspect Amplify')
        time.sleep(4)
elif cmd=='edge':
    import urllib.error
    for headers in ({},{'X-Lab-Marker':'block-demo'}):
        req=urllib.request.Request(d['Api'],data=b'{}',headers={'Content-Type':'application/json',**headers})
        try:
            with urllib.request.urlopen(req,timeout=10) as res:print('Unexpected success',res.status)
        except urllib.error.HTTPError as e:print('WAF marker' if headers else 'No token',e.code,e.read().decode()[:120])
elif cmd=='timing':
    # Only this CLI benchmark uses a direct, unfiltered control. No user text.
    import statistics
    from index import generate,filter_text
    import os
    os.environ.update(GUARD=d['Guard'],REV=d['Rev'])
    runtime=session.client('bedrock-runtime')
    samples=[[],[]]
    for i in range(6):
        text='Summarize a duplicate charge of $42. The refund is pending.'
        start=time.monotonic()
        if i%2:text,_=filter_text(runtime,text,'INPUT')
        answer,tokens=generate(runtime,text)
        if i%2:filter_text(runtime,answer,'OUTPUT')
        ms=round((time.monotonic()-start)*1000)
        samples[i%2].append(ms)
        print('Filtered' if i%2 else 'Control ',ms,'ms',tokens,'tokens',flush=True)
    print('Median (ms)    Control',statistics.median(samples[0]),'   Filtered',statistics.median(samples[1]))
elif cmd=='acl':
    arn='arn:aws:apigateway:us-east-1::/restapis/'+d['Api'].split('/')[2].split('.')[0]+'/stages/lab'
    acl=session.client('wafv2').get_web_acl_for_resource(ResourceArn=arn)['WebACL']
    print('Web ACL',acl['Name'])
    for rule in acl['Rules']:print(rule['Name'],rule['Action'])
    g=session.client('bedrock').get_guardrail(guardrailIdentifier=d['Guard'],guardrailVersion=d['Rev'])
    print('Guardrail',g['status'],'revision',g['version'])
    for entry in g['sensitiveInformationPolicy']['piiEntities']:print(entry['type'],entry['action'])
    print('Words',g['wordPolicy']['words'])
