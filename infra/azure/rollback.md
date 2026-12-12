# Azure Container Apps Deployment & Rollback Runbook

## Prerequisites
- Azure CLI (`az`) installed and authenticated (`az login`)
- Authorized Azure Subscription with permissions to create Resource Groups, ACR, Azure Database for PostgreSQL Flexible Server (with `pgvector` extension allow-listed), Key Vault, and Container Apps
- Microsoft Entra ID App Registration (`ENTRA_CLIENT_ID`, `ENTRA_TENANT_ID`)

## 1. Provision PostgreSQL with pgvector & Key Vault Secrets
```bash
az postgres flexible-server parameter set \
  --resource-group <rg-name> \
  --server-name <pg-server> \
  --name azure.extensions \
  --value VECTOR,PGCRYPTO
```

## 2. Build & Push Container Images
```bash
az acr build --registry <acr-name> --image cti-backend:v0.1.0 -f Dockerfile .
az acr build --registry <acr-name> --image cti-frontend:v0.1.0 -f frontend/Dockerfile frontend/
```

## 3. Deploy Bicep Template
```bash
az deployment group create \
  --resource-group <rg-name> \
  --template-file infra/azure/container-apps.bicep \
  --parameters envName=prod acrServer=<acr-name>.azurecr.io \
               backendImage=<acr-name>.azurecr.io/cti-backend:v0.1.0 \
               frontendImage=<acr-name>.azurecr.io/cti-frontend:v0.1.0 \
               postgresHost=<pg-server>.postgres.database.azure.com \
               databaseUrl="<keyvault-secret-value>" \
               entraTenantId="<tenant-id>" \
               entraClientId="<client-id>"
```

## 4. Revision Traffic Split & Instant Rollback
Because `activeRevisionsMode: 'Multiple'` is configured in `container-apps.bicep`, every deployment creates an immutable revision:

```bash
# List revisions
az containerapp revision list --name cti-backend-prod --resource-group <rg-name> -o table

# Shift 100% traffic immediately back to prior healthy revision
az containerapp ingress traffic set \
  --name cti-backend-prod \
  --resource-group <rg-name> \
  --revision-weight <previous-healthy-revision>=100

# Deactivate defective revision
az containerapp revision deactivate \
  --name cti-backend-prod \
  --resource-group <rg-name> \
  --revision <bad-revision>
```

## 5. Local Deployment Blocker Notice
In the local execution environment where this project was verified, neither `az` CLI nor Azure subscription credentials were present. Accordingly, Azure cloud provisioning was **not** executed and no fabricated live URL is claimed. Local multi-container Docker Compose execution was verified end-to-end instead.
