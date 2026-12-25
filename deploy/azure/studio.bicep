@description('Resource ID of an existing Workload Profiles Container Apps environment.')
param environmentId string
param location string
param hostname string
@description('Private Studio container image pinned by digest.')
param image string
param registryServer string
param registryIdentityId string
param runtimeClientId string
param runtimeStorageAccount string
param databaseResourceId string
param authClientId string
param ownerObjectId string
@secure()
param authClientSecret string
@secure()
param databaseUrl string
@description('Enable only after the owner-only authentication configuration has been provisioned.')
param publicIngress bool = false

var port = 8765
var volumeMount = [{ volumeName: 'data', mountPath: '/data' }]
var runtimeEnvironment = [
  { name: 'AZURE_CLIENT_ID', value: runtimeClientId }
  { name: 'PEAKCUT_AZURE_STORAGE_ACCOUNT', value: runtimeStorageAccount }
  { name: 'PEAKCUT_AZURE_DB_ID', value: databaseResourceId }
]

resource app 'Microsoft.App/containerApps@2025-01-01' = {
  name: 'peakcutpro-studio'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${registryIdentityId}': {} }
  }
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: publicIngress
        allowInsecure: false
        targetPort: port
        transport: 'auto'
      }
      registries: [{ server: registryServer, identity: registryIdentityId }]
      secrets: [
        { name: 'database-url', value: databaseUrl }
        { name: 'entra-client-secret', value: authClientSecret }
      ]
    }
    template: {
      scale: {
        minReplicas: 0
        maxReplicas: 1
        cooldownPeriod: 120
        rules: [
          { name: 'studio-http', http: { metadata: { concurrentRequests: '1' } } }
          {
            name: 'studio-active-work'
            custom: {
              type: 'azure-queue'
              identity: registryIdentityId
              metadata: {
                accountName: runtimeStorageAccount
                queueName: 'studio-activity'
                queueLength: '1'
                queueLengthStrategy: 'visibleonly'
              }
            }
          }
        ]
      }
      volumes: [
        {
          name: 'data'
          storageType: 'AzureFile'
          storageName: 'peakcut-files'
          mountOptions: 'uid=10001,gid=10001,file_mode=0600,dir_mode=0700'
        }
      ]
      initContainers: [
        {
          name: 'wake-database'
          image: image
          command: ['python', '-m', 'studio.azure_runtime', 'wake']
          env: runtimeEnvironment
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
        }
        {
          name: 'prepare-whisper'
          image: image
          command: ['python', '-m', 'studio.speech', 'prepare', '--model', 'tiny', '--revision', 'd90ca5fe260221311c53c58e660288d3deb8d356']
          resources: { cpu: json('1.0'), memory: '2Gi' }
          volumeMounts: volumeMount
        }
      ]
      containers: [
        {
          name: 'studio'
          image: image
          resources: { cpu: json('2.0'), memory: '4Gi' }
          volumeMounts: volumeMount
          env: concat(runtimeEnvironment, [
            { name: 'PEAKCUT_PUBLIC_URL', value: 'https://${hostname}' }
            { name: 'PEAKCUT_ACCOUNTS', value: '0' }
            { name: 'PEAKCUT_UPDATE_CHECK', value: '0' }
            { name: 'PEAKCUT_JOB_WORKERS', value: '1' }
            { name: 'PEAKCUT_LIVE_RENDER_WORKERS', value: '1' }
            { name: 'PEAKCUT_MAX_LIVE', value: '1' }
            { name: 'DATABASE_URL', secretRef: 'database-url' }
          ])
          probes: [{ type: 'Readiness', httpGet: { path: '/readyz', port: port }, periodSeconds: 15 }]
        }
      ]
    }
  }
}

resource auth 'Microsoft.App/containerApps/authConfigs@2025-01-01' = {
  name: 'current'
  parent: app
  properties: {
    platform: { enabled: true }
    globalValidation: {
      unauthenticatedClientAction: 'RedirectToLoginPage'
      redirectToProvider: 'azureactivedirectory'
    }
    identityProviders: {
      azureActiveDirectory: {
        enabled: true
        registration: {
          clientId: authClientId
          clientSecretSettingName: 'entra-client-secret'
          openIdIssuer: uri(environment().authentication.loginEndpoint, '${tenant().tenantId}/v2.0')
        }
        validation: {
          allowedAudiences: [authClientId]
          defaultAuthorizationPolicy: {
            allowedPrincipals: { identities: [ownerObjectId] }
          }
        }
      }
    }
  }
}
