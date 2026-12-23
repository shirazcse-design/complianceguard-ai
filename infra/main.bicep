// ComplianceGuard AI: PROPOSED demo deployment (Phase 9). NOT DEPLOYED.
// Creates nothing until a human runs the runbook in docs/deployment-proposal.md after a cost
// review. Synthetic data only. Scale-to-zero Container Apps (API + review UI), a user-assigned
// managed identity (Entra ID; no API keys), Key Vault for the few app secrets, Log Analytics.

targetScope = 'resourceGroup'

@description('Azure region; keep it in the same region as the existing Foundry project.')
param location string = resourceGroup().location

@description('Short lowercase prefix for resource names.')
@minLength(3)
@maxLength(12)
param namePrefix string = 'cgdemo'

@description('Container image for the API (e.g. ghcr.io/<owner>/complianceguard-api:<tag>).')
param apiImage string

@description('Container image for the review UI.')
param uiImage string

@description('Existing Foundry project endpoint (not a secret; access is via managed identity).')
param foundryProjectEndpoint string

param foundryLargeDeployment string = 'cg-large-model'
param foundrySmallDeployment string = 'cg-small-model'

@description('Entra ID app registration (client) ID used by Container Apps built-in authentication.')
param authClientId string

@description('Entra ID tenant ID for built-in authentication.')
param authTenantId string = subscription().tenantId

@description('Log Analytics daily ingestion cap in GB (cost guard).')
param logDailyCapGb string = '0.2'

var tags = {
  project: 'complianceguard-ai'
  environment: 'demo'
  data: 'synthetic-only'
  costCap: '50-usd-per-month'
}

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${namePrefix}-logs'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: json(logDailyCapGb) }
  }
}

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${namePrefix}-id'
  location: location
  tags: tags
}

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: '${namePrefix}-kv-${uniqueString(resourceGroup().id)}'
  location: location
  tags: tags
  properties: {
    tenantId: subscription().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    enablePurgeProtection: true
    publicNetworkAccess: 'Enabled'
  }
}

// Key Vault Secrets User for the app identity (read secrets only).
resource vaultSecretsUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(vault.id, identity.id, 'kv-secrets-user')
  scope: vault
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6')
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${namePrefix}-env'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
    workloadProfiles: [ { name: 'Consumption', workloadProfileType: 'Consumption' } ]
  }
}

// Secrets are Key Vault references resolved with the managed identity; values never appear here.
var kvSecrets = [
  { name: 'cg-dev-auth-secret', keyVaultUrl: '${vault.properties.vaultUri}secrets/cg-dev-auth-secret', identity: identity.id }
  { name: 'langfuse-public-key', keyVaultUrl: '${vault.properties.vaultUri}secrets/langfuse-public-key', identity: identity.id }
  { name: 'langfuse-secret-key', keyVaultUrl: '${vault.properties.vaultUri}secrets/langfuse-secret-key', identity: identity.id }
]

var commonEnv = [
  // The demo uses signed dev tokens, which the app only allows in development/test. Built-in
  // Entra ID authentication below is mandatory in front of both apps (see the proposal).
  { name: 'CG_ENVIRONMENT', value: 'development' }
  { name: 'CG_DEV_AUTH_SECRET', secretRef: 'cg-dev-auth-secret' }
  { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
  { name: 'AZURE_AI_PROJECT_ENDPOINT', value: foundryProjectEndpoint }
  { name: 'FOUNDRY_LARGE_MODEL_DEPLOYMENT', value: foundryLargeDeployment }
  { name: 'FOUNDRY_SMALL_MODEL_DEPLOYMENT', value: foundrySmallDeployment }
  { name: 'LANGFUSE_PUBLIC_KEY', secretRef: 'langfuse-public-key' }
  { name: 'LANGFUSE_SECRET_KEY', secretRef: 'langfuse-secret-key' }
  { name: 'CG_APP_DB_PATH', value: '/tmp/app.db' }
]

resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${namePrefix}-api'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identity.id}': {} } }
  dependsOn: [ vaultSecretsUser ]
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      ingress: { external: false, targetPort: 8000, transport: 'http', allowInsecure: false }
      secrets: kvSecrets
    }
    template: {
      containers: [
        {
          name: 'api'
          image: apiImage
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: commonEnv
          probes: [ { type: 'Liveness', httpGet: { path: '/health', port: 8000 }, periodSeconds: 30 } ]
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 1 }
    }
  }
}

resource ui 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${namePrefix}-ui'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identity.id}': {} } }
  dependsOn: [ vaultSecretsUser ]
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      ingress: { external: true, targetPort: 8501, transport: 'http', allowInsecure: false }
      secrets: kvSecrets
    }
    template: {
      containers: [
        {
          name: 'ui'
          image: uiImage
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: concat(commonEnv, [ { name: 'CG_API_BASE_URL', value: 'https://${api.properties.configuration.ingress.fqdn}' } ])
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 1 }
    }
  }
}

// Built-in authentication (Easy Auth): every request to the UI must sign in with Entra ID.
resource uiAuth 'Microsoft.App/containerApps/authConfigs@2024-03-01' = {
  parent: ui
  name: 'current'
  properties: {
    platform: { enabled: true }
    globalValidation: { unauthenticatedClientAction: 'RedirectToLoginPage' }
    identityProviders: {
      azureActiveDirectory: {
        enabled: true
        registration: {
          clientId: authClientId
          openIdIssuer: '${environment().authentication.loginEndpoint}${authTenantId}/v2.0'
        }
      }
    }
  }
}

output uiUrl string = 'https://${ui.properties.configuration.ingress.fqdn}'
output identityPrincipalId string = identity.properties.principalId
output keyVaultName string = vault.name
