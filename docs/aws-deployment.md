# Build e implantação AWS

## Escopo

O template [../infra/template.yaml](../infra/template.yaml) é um template AWS SAM. Ele não cria o cluster Aurora DSQL nem aplica o DDL de [../sql/schema.sql](../sql/schema.sql). O deployment cria as três Lambdas, a Step Functions Standard, roles de execução e o EventBridge Scheduler.

## Pré-requisitos de implantação

1. Uma conta/região AWS e permissões para CloudFormation, SAM, Lambda, Step Functions, EventBridge Scheduler, IAM e Aurora DSQL.
2. Um cluster Aurora DSQL existente; `DSQLClusterArn` e `DSQLHost` são parâmetros obrigatórios e não têm valores reais padrão no template.
3. A região correspondente ao cluster, fornecida sem incluir endpoints privados ou identificadores em arquivos versionados ou documentação.
4. Uma análise de custos e alertas de orçamento configurados fora deste template.
5. Aprovação para aplicar o schema e para habilitar o agendamento.

As Lambdas recebem as configurações de conexão por variáveis de ambiente e geram tokens IAM em tempo de execução. O hostname DSQL precisa ser fornecido no deploy guiado; não há endpoint de ambiente no template. O template concede `dsql:DbConnectAdmin` às três funções e configura o usuário DSQL `admin`; veja a análise de IAM abaixo.

## Processo recomendado

1. Revise os parâmetros e valores padrão do template. Forneça `DSQLHost` e `DSQLClusterArn` durante o deploy guiado, usando os valores do ambiente por canal protegido; não os inclua em arquivos versionados.
2. Crie ou confirme o schema DSQL conforme o processo de mudança de banco. `scripts/apply_schema.py` executa DDL e deve ser usado somente após aprovação; este projeto não executa migrations automaticamente no deployment.
3. Construa o pacote SAM:

   ```powershell
   sam build --template-file infra\template.yaml
   ```

4. Revise o template empacotado e os parâmetros. Inicie o processo guiado de implantação em ambiente autorizado:

   ```powershell
   sam deploy --guided --template-file .aws-sam\build\template.yaml
   ```

   O processo guiado solicita `DSQLHost` e `DSQLClusterArn` quando não há valores configurados. Para uma atualização do stack existente, informe o hostname que já está associado ao ambiente, obtido por canal protegido; remover o default do template não altera recursos implantados. O SAM pode criar `samconfig.toml`; o `.gitignore` deste projeto o exclui porque pode guardar valores locais de configuração.
5. Verifique funções, permissões e a Step Functions após o change aprovado.
6. O Scheduler do template é criado como `DISABLED`. Confirme expressão e fuso (UTC) e habilite-o explicitamente somente após validar a implantação.
7. Faça uma execução controlada e confira staging, publicação, logs e custos.

Os comandos acima são documentação; nenhuma implantação foi executada como parte desta auditoria.

## Agendamento

A expressão cron padrão é `cron(0 10 * * ? *)`, avaliada em UTC; 10:00 UTC corresponde a 07:00 em Brasília (UTC-3). O recurso não declara propriedade de fuso horário e tem `State: DISABLED` no template. O ambiente implantado foi informado como habilitado para execução diária às 07:00 de Brasília. Esse estado real não altera o estado inicial do template nem deve ser presumido em uma nova implantação.

## Recursos e permissões declarados

- Lambda SGS, Focus e Publish usam Python 3.12; cada função recebe `AWSLambdaBasicExecutionRole` e a permissão de conexão DSQL definida no template.
- A Step Functions pode invocar as três funções.
- A role do Scheduler pode iniciar a máquina de estados.
- O template não declara cluster DSQL, alarmes CloudWatch, políticas de retenção de logs, budgets, Secrets Manager, dashboards ou recursos S3.

## IAM e privilégios DSQL

Atualmente, cada uma das três Lambdas recebe `dsql:DbConnectAdmin` no ARN do cluster inteiro. O código de conexão gera um token de administrador e usa o usuário de banco `admin`. Assim, as funções SGS e Focus, que precisam gravar suas próprias tabelas de staging, recebem o mesmo nível de conexão privilegiada da função Publish, que também lê staging e grava analytics. A restrição ao ARN do cluster limita o recurso IAM, mas não restringe por schema ou tabela.

Esse desenho simplifica a autenticação e está alinhado ao código implantado, mas aumenta o raio de impacto de uma execução comprometida, exposição de token ou falha de aplicação. A role básica de execução CloudWatch e as permissões de invocação da Step Functions são separadas; Scheduler e Step Functions não recebem acesso direto ao DSQL.

**Recomendação, não implementada:** avaliar usuários/roles de banco dedicados e o caminho IAM `dsql:DbConnect` para credenciais não administrativas, com grants mínimos por função. Por exemplo, SGS e Focus precisariam escrever e verificar seus próprios objetos de staging; Publish precisaria ler staging e escrever/atualizar os objetos analytics necessários. DDL deve permanecer em uma identidade administrativa separada do runtime. Antes de qualquer mudança, validar suporte de autenticação e grants no Aurora DSQL em ambiente não produtivo, ajustar o gerador de token e configuração da aplicação, revisar policies por função e testar todo o fluxo. Essa alteração exige coordenação de IAM, roles do banco e código; não foi aplicada e não deve ser inferida como segura para o ambiente atual.

## Validação sem implantação

Para validar sintaxe e regras SAM localmente:

```powershell
sam validate --lint --template-file infra\template.yaml
```

Validação local não cria nem atualiza recursos AWS.

## Checklist antes de publicar ou implantar

- Confirmar que `DSQLHost` e `DSQLClusterArn` foram fornecidos para o ambiente correto por canal protegido; não os inserir na documentação ou em arquivos versionados.
- Confirmar que a remoção do hostname padrão não alterou a configuração do stack existente; o template atualizado apenas requer o valor explicitamente em deployments futuros.
- Avaliar privilégio mínimo para acesso DSQL.
- Confirmar orçamento, métricas e retenção de logs desejada.
- Confirmar que o estado do Scheduler corresponde à aprovação operacional.
- Conferir os parâmetros e o diff do CloudFormation antes de aprovar qualquer change set.
