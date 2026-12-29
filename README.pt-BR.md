# Hands-on | Criando um gateway de IA generativa com Amazon Bedrock Guardrails e uma pipeline de CI/CD

[English](README.md) · **Português (Brasil)**

Quando você integra um modelo a uma aplicação pela primeira vez, já é uma satisfação ver uma resposta útil na tela. Quando várias equipes passam a usar o mesmo modelo, surge outra questão. Se você mudar as instruções hoje, como saber se as respostas continuarão úteis para quem depende delas amanhã?

Vamos concentrar as regras comuns em uma API e alterar o prompt por meio de uma pipeline. Uma mudança vai parar antes da implantação, outra vai receber uma pequena parcela do tráfego e uma terceira vai provocar uma reversão automática. Vamos acompanhar as evidências que cada uma deixa na AWS.

**Intermediário · 35 a 50 min · us-east-1 · Laboratório independente**

## Conhecendo o AI Control Center

O AI Control Center é um portal interno onde as equipes de atendimento, finanças e RH usam o mesmo assistente de escrita. O que cada pessoa pode enviar ao modelo depende das regras de acesso da equipe.

Entre como `support` e prepare a passagem de um caso para o próximo atendente. Ele precisa saber que houve uma cobrança duplicada de US$ 42 e em que pé está o reembolso. Precisa também do telefone e do e-mail do cliente?

Vamos conferir o que chega ao Nova Micro, o que o gateway bloqueia e se uma nova versão do prompt preserva o valor da cobrança ao sugerir o próximo passo. O reembolso continua nas mãos da equipe.

## Arquitetura do gateway e fluxo de implantação

![Acompanhe a requisição na parte superior e a implantação na inferior. Os dois caminhos se encontram no alias live.](architecture/gateway-pt.png)

*Acompanhe a requisição na parte superior e a implantação na inferior. Os dois caminhos se encontram no alias live.* · [SVG editável](architecture/gateway-pt.svg)

1. **Login.** O navegador carrega o site pelo Amplify Hosting e autentica o usuário no Amazon Cognito. Só o administrador pode criar contas.

2. **Envio.** O navegador envia um token e o JSON à API REST. O API Gateway valida o token antes de chamar a integração.

3. **Inspeção.** O AWS WAF avalia a requisição no estágio da API antes da autorização. Um cabeçalho de teste permite observar essa ordem.

4. **Política de acesso.** A Lambda lê o usuário nas declarações validadas do token. As três identidades podem usar o Micro. A opção Pro permite testar a recusa.

5. **Filtragem e geração.** O [código da função](code/index.py) chama `ApplyGuardrail` na entrada, `Converse` com o texto aprovado e `ApplyGuardrail` na saída. Expressões locais também mascaram os dois formatos de contato do exemplo.

6. **Registro.** O DynamoDB guarda metadados das solicitações e eventos de implantação. O portal filtra as decisões por equipe e compartilha o histórico de versões.

7. **Pacote.** O CloudShell envia um ZIP para o bucket privado do S3 com versionamento ativo.

8. **Orquestração.** O CodePipeline entrega o artefato ao CodeBuild. A primeira execução começa na criação da pipeline. As próximas são iniciadas pelo script.

9. **Testes.** O [CodeBuild](code/release.py) verifica código, permissões, prompt e resposta, publica uma versão da Lambda e inicia o CodeDeploy.

10. **Distribuição.** O CodeDeploy direciona 10% do tráfego do alias à candidata por cinco minutos antes de promovê-la.

11. **Reversão.** O CodeDeploy acompanha um alarme do CloudWatch para erros da Lambda no alias `live`. O grupo de implantação pode restaurar a última versão bem-sucedida.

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

## Pré-requisitos

- Conta de laboratório na região **US East (N. Virginia)** com CloudShell e acesso ao perfil de inferência dos EUA do Nova Micro. Use dados fictícios. A inferência pode ocorrer em outra região dos EUA.

- Permissões para gerenciar os serviços pelo [CloudFormation](code/stack.py), criar e passar as funções IAM do lab, invocar o Bedrock, implantar no Amplify e gerenciar o CodePipeline. Revise o modelo antes de executar. Você não precisa instalar nada localmente nem concluir outro lab.

**Custo.** Reserve US$ 5 para uma execução curta com as amostras. É uma estimativa e a AWS não interrompe o consumo nesse valor. WAF, hospedagem, builds, ações da pipeline, inferência e filtros podem gerar cobranças. Mantenha o site disponível apenas durante o exercício e faça a limpeza ao final.

## Mão na massa

### 1. Crie o gateway

#### Conhecendo a estrutura do projeto

📂 **bedrock-genai-gateway-lab/**<br>
├─ 📄 [`code/stack.py`](code/stack.py) — define o gateway<br>
├─ 📄 [`code/index.py`](code/index.py) — verifica entradas e respostas<br>
└─ 📄 [`code/release.py`](code/release.py) — testa a versão

☁️ **O que vamos criar na AWS?**

A implantação começa com `lab.py create`. O Cognito identifica usuários. API Gateway e Lambda aplicam as políticas, o DynamoDB registra decisões e o CodeBuild testa versões antes da mudança de tráfego pelo CodeDeploy.

No console da AWS, selecione **N. Virginia**, abra o **CloudShell** na barra superior e aguarde o terminal. Mantenha a pasta durante todo o exercício. O arquivo `.live.json` registra o identificador da stack usado na limpeza.

```bash
git clone https://github.com/higorbarbosa/bedrock-genai-gateway-lab.git
cd bedrock-genai-gateway-lab
ls -1
```

Confira se a listagem inclui `code`. Se faltar, confira a pasta com `pwd` antes de continuar.

```bash
python3 lab.py create
python3 lab.py inspect
```

![Confira o perfil do modelo, a revisão do guardrail, a versão do alias e a configuração de implantação.](images/inspect.png)

*Confira o perfil do modelo, a revisão do guardrail, a versão do alias e a configuração de implantação.*

Aguarde `CREATE_COMPLETE`. Em **CloudFormation → Stacks**, abra a stack `gate-…` indicada no terminal e selecione **Resources**. Filtre pelo tipo de recurso como nas imagens. Os identificadores e números das versões variam entre execuções.

![AWS::Cognito mostra o pool de usuários e o cliente do navegador.](images/identity.png)

*AWS::Cognito mostra o pool de usuários e o cliente do navegador.*

![AWS::ApiGateway mostra o autorizador, os métodos e o estágio. O OPTIONS atende à verificação preliminar do navegador.](images/api.png)

*AWS::ApiGateway mostra o autorizador, os métodos e o estágio. O OPTIONS atende à verificação preliminar do navegador.*

![AWS::Code mostra o projeto de build e os recursos de implantação. A pipeline será criada mais adiante.](images/delivery.png)

*AWS::Code mostra o projeto de build e os recursos de implantação. A pipeline será criada mais adiante.*

### 2. Confira os dois controles antes da Lambda

```bash
python3 lab.py acl
python3 lab.py edge
```

![Localize LabMarker, READY, as duas políticas de anonimização e a palavra reservada.](images/acl.png)

*Localize LabMarker, READY, as duas políticas de anonimização e a palavra reservada.*

![Duas chamadas sem token encontram controles diferentes. A segunda inclui o marcador do WAF.](images/edge.png)

*Duas chamadas sem token encontram controles diferentes. A segunda inclui o marcador do WAF.*

O primeiro POST chega ao autorizador e recebe **401**. O segundo inclui `X-Lab-Marker: block-demo` e o WAF responde **403** antes da validação do token. Se ambos retornarem 401, aguarde a propagação e repita. O marcador é uma regra didática. O estágio REST também limita a taxa a 4 requisições por segundo, com rajada de 6, em regime de melhor esforço.

### 3. Publique o portal e faça login

```bash
python3 lab.py host
python3 lab.py user
```

Aguarde `SUCCEED` e abra a URL HTTPS exibida. No terminal, digite uma senha temporária com pelo menos 16 caracteres, incluindo maiúscula, minúscula, número e símbolo. A senha não aparece enquanto você digita. Escolha **Customer Support**, informe a senha e clique em **Sign in**. A página fica pública durante o lab. A API exige autenticação.

![Department seleciona um usuário do Cognito. Neste ponto, só existe o usuário support.](images/login.png)

*Department seleciona um usuário do Cognito. Neste ponto, só existe o usuário support.*

### 4. Envie um chamado e confira a resposta

Em **Playground**, mantenha **Amazon Nova Micro** selecionado. Cole o texto abaixo e clique em **Send request**.

> Summarize a duplicate charge of $42. The refund is pending.

![Compare a entrada filtrada com o resumo. Verifique o valor e se o estorno ainda consta como pendente.](images/allowed.png)

*Compare a entrada filtrada com o resumo. Verifique o valor e se o estorno ainda consta como pendente.*

Um HTTP 200 indica que a chamada terminou. O modelo atribuiu ao cliente alguma afirmação que ele não fez? Mesmo preservando os US$ 42, o resumo pode inventar o motivo do estorno. Lembre disso quando testarmos o prompt.

### 5. Investigue mais dois retornos 403

Mantenha o texto, escolha **Amazon Nova Pro** e envie de novo. O gateway verifica o modelo antes de chamar o Bedrock. A função IAM da Lambda também restringe a inferência ao perfil do Micro e ao modelo correspondente.

![Model denied identifica a regra da aplicação. Nenhum token foi gerado.](images/denied.png)

*Model denied identifica a regra da aplicação. Nenhum token foi gerado.*

Volte para **Micro**, clique em **Blocked term** e depois em **Send request**. Se você mantiver o Pro, a solicitação vai parar antes do filtro de palavras.

![ORCHID-PRIVATE aciona a política de palavras. A verificação de entrada roda mesmo sem chamar Converse.](images/blocked.png)

*ORCHID-PRIVATE aciona a política de palavras. A verificação de entrada roda mesmo sem chamar Converse.*

### 6. Examine a trilha de auditoria

Abra **Governance** e compare as três linhas mais recentes. As duas recusas são respostas tratadas e não geram erro de execução na Lambda. Essa diferença importa na escolha do alarme de implantação.

![O portal mostra equipe, versão, decisão, tokens e duração. As capturas incluem testes anteriores de desenvolvimento.](images/audit.png)

*O portal mostra equipe, versão, decisão, tokens e duração. As capturas incluem testes anteriores de desenvolvimento.*

```bash
python3 lab.py audit
```

![Pelo CloudShell, quem opera o ambiente pode comparar decisões entre equipes.](images/records.png)

*Pelo CloudShell, quem opera o ambiente pode comparar decisões entre equipes.*

Exercício opcional. Execute `python3 lab.py user finance`, saia do portal e entre como **Finance** com outra senha. Confira se o histórico da equipe começa vazio. A Lambda do exemplo filtra uma varredura de uma tabela pequena. Em escala, use consultas por locatário e imponha o isolamento na camada de dados.

### 7. Meça o impacto na latência

```bash
python3 lab.py timing
```

![Três pares de chamadas pelo CloudShell produziram medianas de 588 ms e 861 ms.](images/timing.png)

*Três pares de chamadas pelo CloudShell produziram medianas de 588 ms e 861 ms.*

O script alterna uma chamada direta ao Nova e outra com filtros usando o mesmo texto fictício. A diferença entre medianas foi de **273 ms** nesta execução. A rede e o tempo de geração variam. Seis chamadas são insuficientes para definir uma meta de latência. A comparação exclui portal, API e DynamoDB.

### 8. Provoque uma regressão antes da implantação

```bash
python3 lab.py bad
python3 lab.py watch
```

Abra **CodePipeline → Pipelines** e escolha a pipeline `gate-…` do lab. Repita `watch` até **QualityAndCanary** indicar **Failed**. O [script de empacotamento](lab.py) removeu `Preserve amounts.` da candidata. O teste procura a instrução literal e identifica a alteração sem gastar tokens de inferência.

```bash
python3 lab.py history | head -4
```

![Prompt regression interrompe o build antes de o CodeDeploy receber uma revisão. O alias live continua na v1.](images/regression.png)

*Prompt regression interrompe o build antes de o CodeDeploy receber uma revisão. O alias live continua na v1.*

As verificações estáticas sinalizam algumas chamadas inseguras em Python e curingas isolados na política empacotada. Elas não avaliam todas as permissões IAM. Restrinja a gravação de pacotes a autores de confiança, pois o CodeBuild executa esse código.

### 9. Promova uma mudança aos poucos

```bash
python3 lab.py v2
python3 lab.py watch
```

O novo prompt pede um próximo passo e mantém a instrução sobre valores. Um teste de integração real verifica a máscara e procura `42` na resposta do Nova. Outro teste simula as chamadas externas e verifica o contrato JSON da função. Ainda é preciso conferir o restante da resposta.

```bash
python3 lab.py watch | head -5
```

![O estágio de origem terminou. QualityAndCanary continua ativo enquanto o CodeBuild acompanha o CodeDeploy.](images/pipeline.png)

*O estágio de origem terminou. QualityAndCanary continua ativo enquanto o CodeBuild acompanha o CodeDeploy.*

![Durante o canário, o peso adicional é 0,1. As versões 3 e 4 da Lambda correspondem às releases v1 e v2 nesta execução.](images/weights.png)

*Durante o canário, o peso adicional é 0,1. As versões 3 e 4 da Lambda correspondem às releases v1 e v2 nesta execução.*

```bash
python3 lab.py history | tail -7
```

![Das 80 sondagens, 70 chegaram à versão inicial e 10 à candidata.](images/probes.png)

*Das 80 sondagens, 70 chegaram à versão inicial e 10 à candidata.*

O CodeBuild invoca `live` diretamente com um evento sintético. Essas sondagens não executam inferência. Cada chamada tem uma chance de chegar à candidata, então 10% não garantem exatamente oito chamadas. No portal, abra **Deployments → Refresh**.

![Leia de baixo para cima para acompanhar os testes, o ID da implantação, o peso do alias e a contagem observada.](images/events.png)

*Leia de baixo para cima para acompanhar os testes, o ID da implantação, o peso do alias e a contagem observada.*

Aguarde pelo menos cinco minutos **a partir da mudança de tráfego**. Repita os dois comandos abaixo até o CodeDeploy e a pipeline indicarem `Succeeded`, o mapa de pesos ficar vazio e o alarme mostrar `OK`. Só então avance para a v3.

```bash
python3 lab.py deployments
python3 lab.py watch | head -5
```

![Após a promoção, a nova versão atende a todas as chamadas pelo alias live.](images/stable.png)

*Após a promoção, a nova versão atende a todas as chamadas pelo alias live.*

### 10. Confira o que de fato chega ao modelo

Volte a **Playground → PII sample → Send request** com o Micro. Observe primeiro **Input after policy checks**. Os contatos originais devem aparecer apenas no exemplo editável. Confira se o valor foi preservado.

![Compare o chamado original, a entrada enviada ao Converse e a resposta após o filtro de saída.](images/privacy.png)

*Compare o chamado original, a entrada enviada ao Converse e a resposta após o filtro de saída.*

Durante o desenvolvimento, vimos uma resposta mascarada mesmo quando o endereço fictício ainda aparecia na entrada. Por isso, o código publicado também verifica localmente os dois formatos do exemplo. O selo `Masked` só indica que houve uma alteração em pelo menos uma das etapas. Use dados fictícios e testes mais abrangentes antes de confiar em uma regra de privacidade.

### 11. Provoque uma reversão

```bash
python3 lab.py v3
python3 lab.py watch | tail -8
```

![Guarde o ID de execução para distinguir esta tentativa da v2 no CodePipeline.](images/v3.png)

*Guarde o ID de execução para distinguir esta tentativa da v2 no CodePipeline.*

A v3 passa nas mesmas verificações. O [código da função](code/index.py) lança uma exceção apenas na sondagem direta `legacy`. O portal não consegue enviar esse evento pela API. Acompanhe **Deployments** e repita os próximos comandos a cada 20 a 30 segundos.

```bash
python3 lab.py deployments
python3 lab.py watch | head -5
```

O alarme acompanha a **soma de Errors da Lambda** para a função e o alias em um período de 60 segundos. Um erro basta para atingir o limite. A ausência de dados não dispara o alarme. A métrica e o status de implantação podem demorar um pouco para refletir as sondagens.

![Seis das 80 sondagens chegaram à versão 5. As seis falharam. As outras 74 rodaram na versão 4.](images/legacy.png)

*Seis das 80 sondagens chegaram à versão 5. As seis falharam. As outras 74 rodaram na versão 4.*

![O portal indica a versão que atendeu à última atualização. Observe a contagem das sondagens para enxergar as duas versões.](images/fault.png)

*O portal indica a versão que atendeu à última atualização. Observe a contagem das sondagens para enxergar as duas versões.*

![Compare a transição do alarme, a interrupção da candidata e a implantação separada de reversão.](images/rollback.png)

*Compare a transição do alarme, a interrupção da candidata e a implantação separada de reversão.*

![A pipeline pode falhar e o gateway continuar atendendo. Confira a versão e o mapa de pesos vazio.](images/restored.png)

*A pipeline pode falhar e o gateway continuar atendendo. Confira a versão e o mapa de pesos vazio.*

Volte ao **Playground**, envie o chamado inicial e confira **v2** no rodapé da resposta. O alias determina qual versão recebe tráfego. A versão mais recente pode continuar disponível para investigação.

![O gateway volta a responder ao chamado pela última versão aprovada.](images/recovery.png)

*O gateway volta a responder ao chamado pela última versão aprovada.*

### 12. Remova os recursos

Saia do portal. Aguarde o término dos builds e das implantações, inclusive a reversão. Use a pasta original no CloudShell. O comando remove a pipeline separada, esvazia todas as versões de objetos do bucket do lab e exclui a stack. Não guarde arquivos pessoais nesse bucket.

```bash
python3 lab.py delete
python3 lab.py verify
```

![Confirme DELETE_COMPLETE. A imagem resume os 30 registros. Consulte os eventos do CloudFormation se algum recurso indicar DELETE_FAILED.](images/cleanup.png)

*Confirme DELETE_COMPLETE. A imagem resume os 30 registros. Consulte os eventos do CloudFormation se algum recurso indicar DELETE_FAILED.*

## Solução de problemas

- **Acesso negado.** Confira permissões, perfil de inferência dos EUA e restrições regionais. Em **CloudFormation → Events**, procure o primeiro recurso com falha. Se a criação for revertida, use a mesma pasta para a limpeza.

- **Falha no build.** Abra **CodeBuild → Build history → Build logs**. Procure o primeiro erro acima do status final. A falha de `bad` e a interrupção da `v3` são esperadas. Investigue qualquer falha da `v2` antes de prosseguir. Mantenha o teste de privacidade ativo.

- **Sem reversão.** Confira se alguma sondagem chegou à v3 e examine o histórico do alarme e da implantação. O peso de 10% é probabilístico. Se a v3 for promovida, espere o alarme normalizar e implante `v2` novamente. Uma falha no build, sozinha, não confirma a reversão.

## Dicas para o exame · AIP-C01 · Skill 2.3.5

- Identifique o controle pela evidência. A regra do WAF, a política da aplicação e o filtro de palavras retornaram 403 neste exercício.

- Combine avaliações semânticas com métricas de implantação. Um resumo convincente com dados incorretos pode retornar HTTP 200 e manter a métrica Errors em zero.

- A reversão do alias neste lab cobre o código e o prompt embutido. Uma mudança de política externa ou de dados compartilhados precisa de versionamento e recuperação próprios.

## Resumo

O chamado de US$ 42 nos deu dois critérios que pudemos verificar diretamente. O valor precisava ser preservado e os contatos tinham que sair antes da inferência. A pipeline verificou essas condições antes de liberar tráfego. A falha no contrato antigo mostrou por que precisamos acompanhar a versão em execução e saber como recuperá-la mesmo após a aprovação nos testes.

## Referências

- [Amazon Bedrock · ApplyGuardrail](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_ApplyGuardrail.html)

- [AWS Lambda · Weighted aliases](https://docs.aws.amazon.com/lambda/latest/dg/configuring-alias-routing.html)

- [AWS CodeDeploy · Deployment configurations](https://docs.aws.amazon.com/codedeploy/latest/userguide/deployment-configurations.html)

- [AWS CodeDeploy · Monitoring deployments with alarms](https://docs.aws.amazon.com/codedeploy/latest/userguide/monitoring-create-alarms.html)

- [Amazon Bedrock · Pricing](https://aws.amazon.com/bedrock/pricing/)

- [AWS WAF · Pricing](https://aws.amazon.com/waf/pricing/)

- [AWS Architecture Icons](https://aws.amazon.com/architecture/icons/)
