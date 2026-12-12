// Azure Container Apps Production Deployment Template (Bicep)
// Independent deployment specification for Clinical Trial Intelligence.
// Deploy ONLY to an authorized Azure subscription with managed secrets in Key Vault
// and Microsoft Entra ID OIDC configured. Do NOT execute without explicit authorization.

targetScope = 'resourceGroup'

@description('Azure region for deployment')
param location string = resourceGroup().location

@description('Environment prefix (staging, prod)')
@allowed(['staging', 'prod'])
param envName string = 'prod'

@description('Container Registry login server (e.g. myacr.azurecr.io)')
param acrServer string

@description('Immutable digest-pinned backend image (e.g. myacr.azurecr.io/cti-backend@sha256:...)')
param backendImage string

@description('Immutable digest-pinned frontend image (e.g. myacr.azurecr.io/cti-frontend@sha256:...)')
param frontendImage string

@description('PostgreSQL Flexible Server FQDN (pgvector allow-listed, TLS required)')
param postgresHost string

@description('PostgreSQL database name')
param postgresDb string = 'clinical_trials'

@secure()
@description('PostgreSQL TLS connection URL (must include ?sslmode=require; source from Key Vault)')
param databaseUrl string

@secure()
@description('HMAC secret for tamper-evident PostgreSQL audit hash chain (source from Key Vault)')
param auditHmacSecret string

@description('Microsoft Entra ID Tenant ID')
param entraTenantId string

@description('Microsoft Entra ID API Client ID / Audience')
param entraClientId string

@description('Comma-separated allowed CORS origins for the frontend')
param corsOrigins string

@description('Retrieval strategy selected from independent benchmark (hybrid_adaptive or hybrid_rrf)')
@allowed(['hybrid_adaptive', 'hybrid_rrf', 'hybrid_rerank'])
param defaultRetrievalMode string = 'hybrid_adaptive'

@description('Optional Azure Key Vault URI for secret references')
param keyVaultUri string = ''

@description('Optional Azure Immutable Blob Storage account URL for external WORM audit log export')
param wormAuditStorageUri string = ''

resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2022-10-01' = {
  name: 'cti-logs-${envName}'
  location: location
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 90
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: 'cti-insights-${envName}'
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalytics.id
  }
}

resource acaEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cti-env-${envName}'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: logAnalytics.listKeys().primarySharedKey
      }
    }
  }
}

resource backendApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'cti-backend-${envName}'
  location: location
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    managedEnvironmentId: acaEnv.id
    configuration: {
      activeRevisionsMode: 'Multiple'
      ingress: {
        external: true
        allowInsecure: false
        targetPort: 8000
        transport: 'http'
      }
      secrets: [
        {
          name: 'database-url'
          value: databaseUrl
        }
        {
          name: 'audit-hmac-secret'
          value: auditHmacSecret
        }
      ]
      registries: [
        {
          server: acrServer
          identity: 'system'
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'backend'
          image: backendImage
          resources: {
            cpu: json('2.0')
            memory: '4Gi'
          }
          env: [
            { name: 'APP_ENV', value: envName == 'prod' ? 'production' : 'staging' }
            { name: 'POSTGRES_HOST', value: postgresHost }
            { name: 'POSTGRES_DB', value: postgresDb }
            { name: 'DATABASE_URL', secretRef: 'database-url' }
            { name: 'AUDIT_HMAC_SECRET', secretRef: 'audit-hmac-secret' }
            { name: 'AUTH_MODE', value: 'entra_id' }
            { name: 'ENABLE_DEV_AUTH', value: 'false' }
            { name: 'ENTRA_TENANT_ID', value: entraTenantId }
            { name: 'ENTRA_CLIENT_ID', value: entraClientId }
            { name: 'ENTRA_ISSUER', value: 'https://login.microsoftonline.com/${entraTenantId}/v2.0' }
            { name: 'ENTRA_JWKS_URI', value: 'https://login.microsoftonline.com/${entraTenantId}/discovery/v2.0/keys' }
            { name: 'CORS_ORIGINS', value: corsOrigins }
            { name: 'EMBEDDING_PROVIDER', value: 'medcpt' }
            { name: 'REQUIRE_EMBEDDING_SERVICE', value: 'true' }
            { name: 'DEFAULT_RETRIEVAL_MODE', value: defaultRetrievalMode }
            { name: 'RATE_LIMIT_REQUESTS_PER_MINUTE', value: '120' }
            { name: 'SIMULATE_EMBEDDING_FAILURE', value: 'false' }
            { name: 'SIMULATE_AUDIT_DB_FAILURE', value: 'false' }
            { name: 'OTEL_SERVICE_NAME', value: 'clinical-trial-intelligence-api' }
            { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsights.properties.ConnectionString }
            { name: 'AZURE_KEY_VAULT_URI', value: keyVaultUri }
            { name: 'WORM_AUDIT_STORAGE_URI', value: wormAuditStorageUri }
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: {
                path: '/health/live'
                port: 8000
              }
              initialDelaySeconds: 15
              periodSeconds: 30
            }
            {
              type: 'Readiness'
              httpGet: {
                path: '/health/ready'
                port: 8000
              }
              initialDelaySeconds: 45
              periodSeconds: 15
            }
          ]
        }
      ]
      scale: {
        minReplicas: 2
        maxReplicas: 6
      }
    }
  }
}

resource frontendApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'cti-frontend-${envName}'
  location: location
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    managedEnvironmentId: acaEnv.id
    configuration: {
      activeRevisionsMode: 'Multiple'
      ingress: {
        external: true
        allowInsecure: false
        targetPort: 3000
        transport: 'http'
      }
      registries: [
        {
          server: acrServer
          identity: 'system'
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'frontend'
          image: frontendImage
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            {
              name: 'INTERNAL_API_BASE_URL'
              value: 'https://${backendApp.properties.configuration.ingress.fqdn}'
            }
            {
              name: 'NEXT_PUBLIC_API_BASE_URL'
              value: 'https://${backendApp.properties.configuration.ingress.fqdn}'
            }
          ]
        }
      ]
      scale: {
        minReplicas: 2
        maxReplicas: 4
      }
    }
  }
}

output backendFqdn string = backendApp.properties.configuration.ingress.fqdn
output frontendFqdn string = frontendApp.properties.configuration.ingress.fqdn
output backendPrincipalId string = backendApp.identity.principalId
output frontendPrincipalId string = frontendApp.identity.principalId
output appInsightsName string = appInsights.name
