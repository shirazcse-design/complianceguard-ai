// Example parameters for the PROPOSED deployment. Placeholders only; no secrets belong here.
using './main.bicep'

param namePrefix = 'cgdemo'
param apiImage = 'ghcr.io/<owner>/complianceguard-api:<tag>'
param uiImage = 'ghcr.io/<owner>/complianceguard-ui:<tag>'
param foundryProjectEndpoint = '<existing-foundry-project-endpoint>'
param authClientId = '<entra-app-registration-client-id>'
