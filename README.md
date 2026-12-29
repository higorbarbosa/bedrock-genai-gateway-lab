# Hands-on | Building a GenAI gateway with Amazon Bedrock Guardrails and a CI/CD pipeline

**English** · [Português (Brasil)](README.pt-BR.md)

The first time you add a model to an application, getting a useful answer is a good milestone. Once several teams share that model, a different question comes up. If you change the instructions today, how do you know the answers people rely on will still be useful tomorrow?

We'll put the shared rules behind a single API and change the prompt through a pipeline. You'll see one change rejected before deployment, a second receive a small share of traffic and a third trigger an automatic rollback. Each leaves a different trail in AWS.

**Intermediate · 35–50 min · us-east-1 · Standalone lab**

## Meet AI Control Center

AI Control Center is an internal portal where support, finance and HR share a writing assistant. Each team has rules about what its members can send to a model.

Sign in as `support` to prepare a handoff. The next agent needs to know about a duplicate $42 charge and the refund status. Do they need the customer’s phone number and email address too?

We’ll check what reaches Nova Micro, what the gateway blocks and whether a new prompt preserves the amount when suggesting a next step. The team still handles the refund.

## Architecture and request flow

![Follow one request across the top, then follow a release along the bottom. Both meet at the live alias.](architecture/gateway-en.png)

*Follow one request across the top, then follow a release along the bottom. Both meet at the live alias.* · [Editable SVG](architecture/gateway-en.svg)

1. **Sign in.** The browser loads the site from Amplify Hosting and authenticates with Amazon Cognito. Only an administrator can create accounts.

2. **Send a request.** The browser submits a token and JSON to the REST API. API Gateway checks the token before invoking the integration.

3. **Inspect at the edge.** AWS WAF evaluates the request at the API stage before authorization. A synthetic header makes this easy to test.

4. **Apply policy.** Lambda reads the username from verified claims. All three lab identities can select Micro. Selecting Pro tests the denial path.

5. **Filter and generate.** The [handler](code/index.py) calls `ApplyGuardrail` on input, `Converse` on the approved text and `ApplyGuardrail` on output. Local patterns also mask the two sample contact formats.

6. **Record the decision.** DynamoDB stores request metadata and release events. The portal filters decisions by team and shares deployment events.

7. **Package.** CloudShell uploads a versioned ZIP to the private S3 bucket.

8. **Orchestrate.** CodePipeline passes the source artifact to CodeBuild. The first execution starts on pipeline creation. Later runs start explicitly.

9. **Test.** [CodeBuild](code/release.py) checks code, permissions, prompt and response, publishes a Lambda version and starts CodeDeploy.

10. **Shift traffic.** CodeDeploy points 10% of alias traffic at the candidate for five minutes before promoting it.

11. **Roll back.** CodeDeploy monitors a CloudWatch alarm on Lambda errors for `live`. The deployment group can restore the last successful release.

<details><summary>Mermaid</summary>

```mermaid

flowchart LR

  Browser --> Cognito

  Browser --> WAF --> API[API Gateway] --> L[Lambda live]

  L --> Guardrails --> Nova --> Guardrails

  L --> DynamoDB

  S3 --> CodePipeline --> CodeBuild --> CodeDeploy --> L

  L --> CloudWatch --> CodeDeploy

```

</details>

## Prerequisites

- An isolated AWS sandbox in **US East (N. Virginia)** with CloudShell and access to the US Nova Micro inference profile. Use fictional data. Inference may run in another US Region.

- Permission to manage the services above through [CloudFormation](code/stack.py), create and pass the lab roles, invoke Bedrock, deploy Amplify and manage CodePipeline. Review the template first. No local installation or previous lab is required.

**Cost.** Allow US$5 for a short run with the supplied samples. This is an estimate, not a spending cap. WAF, hosting, builds, pipeline actions, inference and filters can incur charges. Keep the site open only for the exercise and finish with cleanup.

## Hands-on

### 1. Deploy the gateway

#### Explore the project

📂 **bedrock-genai-gateway-lab/**<br>
├─ 📄 [`code/stack.py`](code/stack.py) — defines the gateway<br>
├─ 📄 [`code/index.py`](code/index.py) — checks prompts and responses<br>
└─ 📄 [`code/release.py`](code/release.py) — runs release checks

☁️ **What will we create on AWS?**

Deployment starts with `lab.py create`. Cognito identifies callers. API Gateway and Lambda enforce policy, DynamoDB logs decisions and CodeBuild tests releases before CodeDeploy shifts traffic.

In the AWS console select **N. Virginia**, open **CloudShell** from the top bar and wait for the prompt. Keep this directory throughout the lab. `.live.json` records the unique stack ID used for cleanup.

```bash
git clone https://github.com/higorbarbosa/bedrock-genai-gateway-lab.git
cd bedrock-genai-gateway-lab
ls -1
```

Check that the listing includes `code`. If it’s missing, check your directory with `pwd` before continuing.

```bash
python3 lab.py create
python3 lab.py inspect
```

![Check the model profile, guardrail revision, alias version and deployment configuration.](images/inspect.png)

*Check the model profile, guardrail revision, alias version and deployment configuration.*

Wait for `CREATE_COMPLETE`. In **CloudFormation → Stacks**, open the printed `gate-…` stack and select **Resources**. Filter by resource type as shown below. IDs and version numbers will differ throughout the screenshots.

![AWS::Cognito shows the user pool and its browser client.](images/identity.png)

*AWS::Cognito shows the user pool and its browser client.*

![AWS::ApiGateway shows the authorizer, methods and stage. OPTIONS handles browser preflight.](images/api.png)

*AWS::ApiGateway shows the authorizer, methods and stage. OPTIONS handles browser preflight.*

![AWS::Code shows the build project and deployment resources. The pipeline comes later.](images/delivery.png)

*AWS::Code shows the build project and deployment resources. The pipeline comes later.*

### 2. Check the two controls in front of Lambda

```bash
python3 lab.py acl
python3 lab.py edge
```

![Look for LabMarker, READY, the two anonymization policies and the reserved word.](images/acl.png)

*Look for LabMarker, READY, the two anonymization policies and the reserved word.*

![Two calls without a token reach different controls. The second includes the WAF marker.](images/edge.png)

*Two calls without a token reach different controls. The second includes the WAF marker.*

The first POST reaches the authorizer and returns **401**. The second adds `X-Lab-Marker: block-demo` and WAF returns **403** before token validation. If both return 401, allow the rule to propagate and retry. The marker is a teaching rule. The REST stage also has separate best-effort throttling of 4 requests per second with a burst of 6.

### 3. Publish the portal and sign in

```bash
python3 lab.py host
python3 lab.py user
```

Wait for `SUCCEED` and open the printed HTTPS URL. At the hidden terminal prompt, choose a disposable password of at least 16 characters with upper and lower case, a digit and a symbol. Select **Customer Support**, enter it and click **Sign in**. The page is public while the stack exists. The API requires authentication.

![Department selects a Cognito username. Only support exists until you add another user.](images/login.png)

*Department selects a Cognito username. Only support exists until you add another user.*

### 4. Send a ticket and check the answer

In **Playground**, leave **Amazon Nova Micro** selected. Paste the following prompt and click **Send request**.

> Summarize a duplicate charge of $42. The refund is pending.

![Compare the filtered input with the generated summary. Check the amount and the word pending.](images/allowed.png)

*Compare the filtered input with the generated summary. Check the amount and the word pending.*

A 200 response means the request completed. Did the model add a statement the customer never made? Even a summary that preserves $42 can invent a reason for the refund. Keep that distinction in mind when we test the prompt.

### 5. Trace two more 403 responses

Keep the same text, select **Amazon Nova Pro** and submit again. The gateway checks the model before calling Bedrock. The Lambda role also restricts inference to the Micro profile and its underlying model.

![Model denied identifies the application rule. No tokens were generated.](images/denied.png)

*Model denied identifies the application rule. No tokens were generated.*

Switch back to **Micro**, click **Blocked term** and then **Send request**. Leaving Pro selected would stop the request before the word filter ran.

![ORCHID-PRIVATE triggers the word policy. The input check runs even though Converse does not.](images/blocked.png)

*ORCHID-PRIVATE triggers the word policy. The input check runs even though Converse does not.*

### 6. Inspect the audit trail

Open **Governance**. Compare the last three rows. The two denials are handled responses, so neither raises a Lambda execution error. This matters when choosing an alarm for deployment.

![The portal shows team, release, decision, tokens and elapsed time. Screenshots include earlier development runs.](images/audit.png)

*The portal shows team, release, decision, tokens and elapsed time. Screenshots include earlier development runs.*

```bash
python3 lab.py audit
```

![The operator can compare decisions across teams from CloudShell.](images/records.png)

*The operator can compare decisions across teams from CloudShell.*

Optional exercise. Run `python3 lab.py user finance`, sign out and sign in as **Finance** with a different password. Check that the team history starts empty. This demo filters a small table scan in Lambda. For a larger system, design tenant-scoped queries and enforce isolation at the data layer.

### 7. Measure the cost in time

```bash
python3 lab.py timing
```

![Three pairs of CloudShell calls produced median times of 588 ms and 861 ms.](images/timing.png)

*Three pairs of CloudShell calls produced median times of 588 ms and 861 ms.*

The script alternates a direct Nova call with a filtered call using the same synthetic text. The median difference was **273 ms** in this run. Network and generation time vary. Six calls cannot establish a latency budget. This comparison excludes the portal, API and DynamoDB.

### 8. Break the prompt before deployment

```bash
python3 lab.py bad
python3 lab.py watch
```

Open **CodePipeline → Pipelines** and choose your `gate-…` pipeline. Repeat `watch` until **QualityAndCanary** reports **Failed**. The [packaging script](lab.py) removed `Preserve amounts.` from the candidate. The test checks the literal instruction, so it can catch this edit without spending inference tokens.

```bash
python3 lab.py history | head -4
```

![Prompt regression stops the build before CodeDeploy receives a revision. The live alias stays on v1.](images/regression.png)

*Prompt regression stops the build before CodeDeploy receives a revision. The live alias stays on v1.*

The static checks flag a few unsafe Python calls and standalone wildcards in the packaged runtime policy. They cannot evaluate every IAM grant. Only allow trusted authors to write source packages because CodeBuild executes their code.

### 9. Promote a change gradually

```bash
python3 lab.py v2
python3 lab.py watch
```

The new prompt asks for a next step and retains the amount instruction. A live integration test checks masking and looks for `42` in the Nova response. A separate test mocks external calls and verifies the handler's JSON contract. Neither check proves the entire answer is correct.

```bash
python3 lab.py watch | head -5
```

![The source stage completed. QualityAndCanary remains active while CodeBuild monitors CodeDeploy.](images/pipeline.png)

*The source stage completed. QualityAndCanary remains active while CodeBuild monitors CodeDeploy.*

![During the canary the additional weight is 0.1. Lambda versions 3 and 4 correspond to releases v1 and v2 in this run.](images/weights.png)

*During the canary the additional weight is 0.1. Lambda versions 3 and 4 correspond to releases v1 and v2 in this run.*

```bash
python3 lab.py history | tail -7
```

![Of 80 probes, 70 reached the baseline and 10 reached the candidate.](images/probes.png)

*Of 80 probes, 70 reached the baseline and 10 reached the candidate.*

CodeBuild invokes `live` directly with a synthetic event. These probes skip inference. Each invocation has a chance of reaching the candidate, so 10% does not guarantee exactly eight calls. In the portal, open **Deployments → Refresh**.

![Read from the bottom up to follow the tests, deployment ID, alias weight and observed counts.](images/events.png)

*Read from the bottom up to follow the tests, deployment ID, alias weight and observed counts.*

Wait at least five minutes **from the traffic shift**. Run the following commands until CodeDeploy and the pipeline show `Succeeded`, the weight map is empty and the alarm reads `OK`. Do not start v3 before that point.

```bash
python3 lab.py deployments
python3 lab.py watch | head -5
```

![After promotion, the new version handles all calls through live.](images/stable.png)

*After promotion, the new version handles all calls through live.*

### 10. Check what actually reaches the model

Return to **Playground → PII sample → Send request** with Micro. Look at **Input after policy checks** first. The original contact details should only appear in the editable example. Check that the amount survives.

![Compare the original ticket, the input passed to Converse and the response after output filtering.](images/privacy.png)

*Compare the original ticket, the input passed to Converse and the response after output filtering.*

During development, we saw a masked answer even when the synthetic address was still present in the input. That's why the published code also checks the two example formats locally. A `Masked` badge alone only tells you that at least one side changed. Use synthetic data and broader evaluations before trusting a privacy rule.

### 11. Trigger a rollback

```bash
python3 lab.py v3
python3 lab.py watch | tail -8
```

![Keep the execution ID to distinguish this run from v2 in CodePipeline.](images/v3.png)

*Keep the execution ID to distinguish this run from v2 in CodePipeline.*

The v3 build passes the same checks. Its [handler](code/index.py) raises an exception only for a direct `legacy` probe. The portal cannot submit this event through the API. Watch **Deployments** and repeat the next commands every 20–30 seconds.

```bash
python3 lab.py deployments
python3 lab.py watch | head -5
```

The alarm tracks the **sum of Lambda Errors** for the function and alias in one 60-second period. A single error meets the threshold. Missing data is treated as non-breaching. Metric reporting and deployment status can lag behind the probes.

![Six of 80 probes reached version 5. All six failed. The other 74 ran on version 4.](images/legacy.png)

*Six of 80 probes reached version 5. All six failed. The other 74 ran on version 4.*

![The portal still shows the release that served its latest refresh. Check the probe counts to see both versions.](images/fault.png)

*The portal still shows the release that served its latest refresh. Check the probe counts to see both versions.*

![Read the alarm transition, the stopped candidate and the separate rollback deployment together.](images/rollback.png)

*Read the alarm transition, the stopped candidate and the separate rollback deployment together.*

![A failed pipeline can coexist with a healthy gateway. Check the version and the empty weight map.](images/restored.png)

*A failed pipeline can coexist with a healthy gateway. Check the version and the empty weight map.*

Return to **Playground**, submit the original ticket and confirm the response footer reads **v2**. The alias decides which version receives traffic. The newest published version can remain available for investigation.

![The gateway answers the support ticket again through the last successful release.](images/recovery.png)

*The gateway answers the support ticket again through the last successful release.*

### 12. Clean up

Sign out. Wait for all builds and deployments, including the rollback, to finish. Use the original CloudShell directory. The command removes the separate pipeline, empties all object versions in the lab bucket and deletes the stack. Never store unrelated files there.

```bash
python3 lab.py delete
python3 lab.py verify
```

![Confirm DELETE_COMPLETE. The screenshot summarizes all 30 entries. Check CloudFormation events if any resource reports DELETE_FAILED.](images/cleanup.png)

*Confirm DELETE_COMPLETE. The screenshot summarizes all 30 entries. Check CloudFormation events if any resource reports DELETE_FAILED.*

## Troubleshooting

- **Access denied.** Check the sandbox permissions, US inference profile and regional restrictions. Inspect **CloudFormation → Events** for the first failed resource. If creation rolls back, use the same folder to clean up.

- **Build failed.** Open **CodeBuild → Build history → Build logs**. Look for the first error above the final status. A failed `bad` or interrupted `v3` is expected. If `v2` fails, investigate before continuing. Do not disable the privacy check.

- **No rollback.** Check whether any probes reached v3, then inspect the alarm history and deployment status. A 10% weight is probabilistic. If v3 is promoted, wait for a healthy alarm and deploy `v2` again. Never infer a rollback from a failed build alone.

## Exam tips · AIP-C01 · Skill 2.3.5

- Identify the control by the evidence. A WAF rule, an application policy and a word filter all produced 403 responses here.

- Pair semantic evaluations with deployment metrics. A fluent but inaccurate summary can return HTTP 200 and leave Lambda Errors at zero.

- The alias rollback in this lab covers code and the embedded prompt. A change to an external policy or shared data needs its own versioning and recovery plan.

## Takeaways

The $42 ticket gave us two acceptance criteria we could inspect directly. The amount had to survive and the contact details had to disappear before inference. The pipeline checked those conditions before shifting traffic. The legacy failure showed why a release also needs an observable recovery path after the tests pass.

## References

- [Amazon Bedrock · ApplyGuardrail](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_ApplyGuardrail.html)

- [AWS Lambda · Weighted aliases](https://docs.aws.amazon.com/lambda/latest/dg/configuring-alias-routing.html)

- [AWS CodeDeploy · Deployment configurations](https://docs.aws.amazon.com/codedeploy/latest/userguide/deployment-configurations.html)

- [AWS CodeDeploy · Monitoring deployments with alarms](https://docs.aws.amazon.com/codedeploy/latest/userguide/monitoring-create-alarms.html)

- [Amazon Bedrock · Pricing](https://aws.amazon.com/bedrock/pricing/)

- [AWS WAF · Pricing](https://aws.amazon.com/waf/pricing/)

- [AWS Architecture Icons](https://aws.amazon.com/architecture/icons/)
