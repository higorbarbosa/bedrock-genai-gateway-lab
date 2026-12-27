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
