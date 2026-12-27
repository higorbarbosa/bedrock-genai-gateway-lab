"""Generate an isolated stack. No dependencies on other labs."""
from pathlib import Path
import json

def template(n):
    resources={}
    def add(k,typ,**props):
        resources[k]=dict(Type='AWS::'+typ,Properties=props)
        return {'Ref':k}
    def attr(k,key='Arn'):
        return {'Fn::GetAtt':[k,key]}
    def sub(s):
        return {'Fn::Sub':s.replace('@{','${')}
    def allow(a,r):
        return dict(Effect='Allow',Action=a,Resource=r)
    site=add('Site','Amplify::App',Name=n,Platform='WEB')
    add('Main','Amplify::Branch',AppId=attr('Site','AppId'),BranchName='main',EnableAutoBuild=False)
    url=sub('https://main.@{Site.DefaultDomain}')
    pool=add('Pool','Cognito::UserPool',UserPoolName=n,
             AdminCreateUserConfig=dict(AllowAdminCreateUserOnly=True),MfaConfiguration='OFF')
    app=add('Client','Cognito::UserPoolClient',UserPoolId=pool,ClientName=n,GenerateSecret=False,
            ExplicitAuthFlows=['ALLOW_USER_PASSWORD_AUTH','ALLOW_REFRESH_TOKEN_AUTH'],AccessTokenValidity=1)
    db=add('Data','DynamoDB::Table',TableName=n,BillingMode='PAY_PER_REQUEST',
           KeySchema=[dict(AttributeName='pk',KeyType='HASH')],
           AttributeDefinitions=[dict(AttributeName='pk',AttributeType='S')])
    bucket=add('Files','S3::Bucket',VersioningConfiguration=dict(Status='Enabled'),
               PublicAccessBlockConfiguration=dict(BlockPublicAcls=True,BlockPublicPolicy=True,IgnorePublicAcls=True,RestrictPublicBuckets=True))
    guard=add('Guard','Bedrock::Guardrail',Name=n,BlockedInputMessaging='POLICY_BLOCK',BlockedOutputsMessaging='POLICY_BLOCK',
              SensitiveInformationPolicyConfig=dict(PiiEntitiesConfig=[dict(Type=x,Action='ANONYMIZE') for x in ['EMAIL','PHONE']],
                  RegexesConfig=[dict(Name='ContactEmail',Pattern=r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+[.][A-Za-z]{2,}',Action='ANONYMIZE'),
                      dict(Name='ContactPhone',Pattern=r'[+]1 [0-9]{3}-[0-9]{3}-[0-9]{4}',Action='ANONYMIZE')]),
              WordPolicyConfig=dict(WordsConfig=[dict(Text='ORCHID-PRIVATE')]))
    add('ContactVersion','Bedrock::GuardrailVersion',GuardrailIdentifier=attr('Guard','GuardrailId'))
    def role(k,svc,permissions):
        add(k,'IAM::Role',AssumeRolePolicyDocument=dict(Version='2012-10-17',Statement=[
            dict(Effect='Allow',Principal=dict(Service=svc+'.amazonaws.com'),Action='sts:AssumeRole')]),
            Policies=[dict(PolicyName='lab',PolicyDocument=dict(Version='2012-10-17',Statement=permissions))])
        return attr(k)
    def logging(k,path):
        add(k,'Logs::LogGroup',LogGroupName=path+n,RetentionInDays=1)
        return allow(['logs:CreateLogStream','logs:PutLogEvents'],attr(k))
    runtime=role('Runtime','lambda',[logging('RuntimeLog','/aws/lambda/'),
        allow(['dynamodb:Scan','dynamodb:PutItem'],attr('Data')),
        allow('bedrock:ApplyGuardrail',attr('Guard','GuardrailArn')),
        allow('bedrock:InvokeModel',[sub('arn:aws:bedrock:us-east-1:@{AWS::AccountId}:inference-profile/us.amazon.nova-micro-v1:0'),
        'arn:aws:bedrock:us-*::foundation-model/amazon.nova-micro-v1:0'])])
    fn=add('Gateway','Lambda::Function',FunctionName=n,Runtime='python3.13',Role=runtime,Timeout=25,MemorySize=512,
        Handler='index.handler',Code=dict(ZipFile=Path('code/index.py').read_text()),
        Environment=dict(Variables=dict(LAB=n,ORIGIN=url,GUARD=attr('Guard','GuardrailId'),REV=attr('ContactVersion','Version'))))
    add('InitialVersion','Lambda::Version',FunctionName=fn)
    live=add('Live','Lambda::Alias',FunctionName=fn,FunctionVersion=attr('InitialVersion','Version'),Name='live')
    api=add('Api','ApiGateway::RestApi',Name=n,EndpointConfiguration=dict(Types=['REGIONAL']))
    authorizer=add('Auth','ApiGateway::Authorizer',RestApiId=api,Name=n,Type='COGNITO_USER_POOLS',
        ProviderARNs=[attr('Pool')],IdentitySource='method.request.header.Authorization')
    def headers(l):
        return {'method.response.header.'+k:v for k,v in l.items()}
    cors=headers({'Access-Control-Allow-Origin':sub("'https://main.@{Site.DefaultDomain}'"),
        'Access-Control-Allow-Headers':"'Authorization,Content-Type'",'Access-Control-Allow-Methods':"'POST,OPTIONS'"})
    add('Cors','ApiGateway::Method',RestApiId=api,ResourceId=attr('Api','RootResourceId'),HttpMethod='OPTIONS',
        AuthorizationType='NONE',Integration=dict(Type='MOCK',RequestTemplates={'application/json':'{"statusCode":200}'},
        IntegrationResponses=[dict(StatusCode='200',ResponseParameters=cors)]),
        MethodResponses=[dict(StatusCode='200',ResponseParameters={k:True for k in cors})])
    add('Post','ApiGateway::Method',RestApiId=api,ResourceId=attr('Api','RootResourceId'),HttpMethod='POST',
        AuthorizationType='COGNITO_USER_POOLS',AuthorizerId=authorizer,Integration=dict(Type='AWS_PROXY',IntegrationHttpMethod='POST',
        Uri=sub('arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/@{Live}/invocations')))
    add('Access','Lambda::Permission',FunctionName=live,Principal='apigateway.amazonaws.com',Action='lambda:InvokeFunction',
        SourceArn=sub('arn:aws:execute-api:us-east-1:@{AWS::AccountId}:@{Api}/lab/POST/'))
    dep=add('Deployment','ApiGateway::Deployment',RestApiId=api)
    resources['Deployment']['DependsOn']=['Post','Cors']
    add('Stage','ApiGateway::Stage',StageName='lab',RestApiId=api,DeploymentId=dep,
        MethodSettings=[dict(HttpMethod='*',ResourcePath='/*',ThrottlingRateLimit=4,ThrottlingBurstLimit=6)])
    def visible(metric):
        return dict(CloudWatchMetricsEnabled=True,SampledRequestsEnabled=False,MetricName=metric)
    add('Firewall','WAFv2::WebACL',Scope='REGIONAL',Name=n,DefaultAction={'Allow':{}},VisibilityConfig=visible(n),
        Rules=[dict(Name='LabMarker',Priority=0,Action={'Block':{}},VisibilityConfig=visible(n+'-marker'),
        Statement=dict(ByteMatchStatement=dict(SearchString='block-demo',FieldToMatch=dict(SingleHeader=dict(Name='x-lab-marker')),
        PositionalConstraint='EXACTLY',TextTransformations=[dict(Priority=0,Type='NONE')])))])
    add('Binding','WAFv2::WebACLAssociation',WebACLArn=attr('Firewall'),ResourceArn=sub('arn:aws:apigateway:us-east-1::/restapis/@{Api}/stages/lab'))
    resources['Binding']['DependsOn']='Stage'
    alarm=add('Alarm','CloudWatch::Alarm',AlarmName=n,Namespace='AWS/Lambda',MetricName='Errors',Statistic='Sum',
        Dimensions=[dict(Name='FunctionName',Value=n),dict(Name='Resource',Value=n+':live')],
        ComparisonOperator='GreaterThanOrEqualToThreshold',Threshold=1,EvaluationPeriods=1,Period=60,TreatMissingData='notBreaching')
    deploy=role('DeployRole','codedeploy',[allow(['lambda:GetAlias','lambda:UpdateAlias','lambda:GetProvisionedConcurrencyConfig'],
        [attr('Gateway'),live]),allow('cloudwatch:DescribeAlarms','*')])
    cd=add('App','CodeDeploy::Application',ApplicationName=n,ComputePlatform='Lambda')
    add('Group','CodeDeploy::DeploymentGroup',ApplicationName=cd,DeploymentGroupName=n,ServiceRoleArn=deploy,
        DeploymentConfigName='CodeDeployDefault.LambdaCanary10Percent5Minutes',
        DeploymentStyle=dict(DeploymentType='BLUE_GREEN',DeploymentOption='WITH_TRAFFIC_CONTROL'),
        AlarmConfiguration=dict(Enabled=True,Alarms=[dict(Name=alarm)]),
        AutoRollbackConfiguration=dict(Enabled=True,Events=['DEPLOYMENT_FAILURE','DEPLOYMENT_STOP_ON_ALARM']))
    s3=[allow(['s3:GetBucketVersioning','s3:GetBucketLocation','s3:ListBucket'],attr('Files')),
        allow(['s3:GetObject','s3:GetObjectVersion','s3:PutObject'],sub('@{Files.Arn}/*'))]
    buildrole=role('BuildRole','codebuild',s3+resources['Runtime']['Properties']['Policies'][0]['PolicyDocument']['Statement'][2:]+[logging('BuildLog','/aws/codebuild/'),
        allow(['lambda:UpdateFunctionCode','lambda:GetFunctionConfiguration','lambda:GetAlias','lambda:PublishVersion','lambda:InvokeFunction'],
              [attr('Gateway'),sub('@{Gateway.Arn}:*')]),
        allow('dynamodb:PutItem',attr('Data')),
        allow(['codedeploy:CreateDeployment','codedeploy:RegisterApplicationRevision','codedeploy:GetApplicationRevision',
            'codedeploy:GetDeploymentConfig','codedeploy:GetApplication'],[
            sub('arn:aws:codedeploy:us-east-1:@{AWS::AccountId}:application:'+n),
            sub('arn:aws:codedeploy:us-east-1:@{AWS::AccountId}:deploymentgroup:'+n+'/'+n),
            sub('arn:aws:codedeploy:us-east-1:@{AWS::AccountId}:deploymentconfig:CodeDeployDefault.LambdaCanary10Percent5Minutes')]),
        allow('codedeploy:GetDeployment','*')])
    add('Build','CodeBuild::Project',Name=n,ServiceRole=buildrole,Source=dict(Type='CODEPIPELINE'),
        Artifacts=dict(Type='CODEPIPELINE'),TimeoutInMinutes=15,
        Environment=dict(Type='LINUX_CONTAINER',ComputeType='BUILD_GENERAL1_SMALL',Image='aws/codebuild/standard:7.0',
            EnvironmentVariables=[dict(Name='LAB',Value=n)]))
    pipeline=role('PipelineRole','codepipeline',s3+[allow(['codebuild:StartBuild','codebuild:BatchGetBuilds'],attr('Build'))])
    out=dict(SiteId=attr('Site','AppId'),Url=url,Pool=pool,Client=app,Api=sub('https://@{Api}.execute-api.us-east-1.amazonaws.com/lab/'),
             Bucket=bucket,PipelineRole=pipeline,Guard=attr('Guard','GuardrailId'),Rev=attr('ContactVersion','Version'))
    return dict(Resources=resources,Outputs={k:dict(Value=v) for k,v in out.items()})
