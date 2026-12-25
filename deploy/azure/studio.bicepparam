using './studio.bicep'

param environmentId = readEnvironmentVariable('PEAKCUT_DEPLOY_ENVIRONMENT_ID')
param location = readEnvironmentVariable('PEAKCUT_DEPLOY_LOCATION')
param hostname = readEnvironmentVariable('PEAKCUT_DEPLOY_HOSTNAME')
param image = readEnvironmentVariable('PEAKCUT_DEPLOY_IMAGE')
param registryServer = readEnvironmentVariable('PEAKCUT_DEPLOY_REGISTRY')
param registryIdentityId = readEnvironmentVariable('PEAKCUT_DEPLOY_REGISTRY_IDENTITY')
param runtimeClientId = readEnvironmentVariable('PEAKCUT_DEPLOY_RUNTIME_CLIENT')
param runtimeStorageAccount = readEnvironmentVariable('PEAKCUT_DEPLOY_RUNTIME_STORAGE')
param databaseResourceId = readEnvironmentVariable('PEAKCUT_DEPLOY_DATABASE_ID')
param authClientId = readEnvironmentVariable('PEAKCUT_DEPLOY_ENTRA_APP')
param ownerObjectId = readEnvironmentVariable('PEAKCUT_DEPLOY_OWNER_ID')
param authClientSecret = readEnvironmentVariable('PEAKCUT_DEPLOY_ENTRA_SECRET')
param databaseUrl = readEnvironmentVariable('PEAKCUT_DEPLOY_DATABASE_URL')
param publicIngress = readEnvironmentVariable('PEAKCUT_DEPLOY_PUBLIC', 'false') == 'true'
