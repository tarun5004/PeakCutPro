@description('The pre-existing storage account for PeakCutPro.')
param accountName string

@description('The pre-existing private Azure Container Registry.')
param registryName string

@description('The private worker image, pinned by its registry manifest digest.')
param workerImage string

@description('Optional digest of the private startup bundle for subscriptions that block ACR Tasks.')
param bootstrapDigest string = ''

@description('The pre-existing Container Apps environment.')
param environmentName string = 'peakcutpro-env'
@description('Resource group of the Container Apps environment.')
param environmentResourceGroup string = resourceGroup().name
@description('Azure region of the Container Apps environment.')
param workerLocation string = resourceGroup().location

@description('Optional Entra object ID of the owner who submits and reads pilot jobs with Azure CLI.')
param pilotOwnerId string = ''

resource account 'Microsoft.Storage/storageAccounts@2025-06-01' existing = {
  name: accountName
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: registryName
}

resource environment 'Microsoft.App/managedEnvironments@2025-01-01' existing = {
  name: environmentName
  scope: resourceGroup(environmentResourceGroup)
}

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'peakcutpro-worker'
  location: resourceGroup().location
}

var acrPull = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var blobContributor = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
var queueContributor = '974c5e8b-45b9-4653-ba55-5f855dd0fb88'
var tableContributor = '0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3'
var tableReader = '76199698-9eea-4c19-bc75-cec21354c6b6'

resource registryAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: registry
  name: guid(registry.id, identity.id, acrPull)
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPull)
  }
}

resource workerAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for role in [blobContributor, queueContributor, tableContributor]: {
  scope: account
  name: guid(account.id, identity.id, role)
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role)
  }
}]

resource pilotAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for role in [blobContributor, queueContributor, tableReader]: if (!empty(pilotOwnerId)) {
  scope: account
  name: guid(account.id, pilotOwnerId, role)
  properties: {
    principalId: pilotOwnerId
    principalType: 'User'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role)
  }
}]

resource job 'Microsoft.App/jobs@2025-01-01' = {
  name: 'peakcutpro-worker'
  location: workerLocation
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${identity.id}': {}
    }
  }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: empty(bootstrapDigest) ? 'Event' : 'Manual'
      replicaTimeout: 900
      replicaRetryLimit: 0
      registries: [
        {
          server: registry.properties.loginServer
          identity: identity.id
        }
      ]
      manualTriggerConfig: empty(bootstrapDigest) ? null : { parallelism: 1, replicaCompletionCount: 1 }
      eventTriggerConfig: !empty(bootstrapDigest) ? null : {
        parallelism: 1
        replicaCompletionCount: 1
        scale: {
          minExecutions: 0
          maxExecutions: 1
          pollingInterval: 30
          rules: [
            {
              name: 'has-video'
              type: 'azure-queue'
              identity: identity.id
              metadata: {
                accountName: account.name
                queueName: 'media-jobs'
                queueLength: '1'
                queueLengthStrategy: 'visibleonly'
              }
            }
          ]
        }
      }
    }
    template: {
      containers: [
        {
          name: 'worker'
          image: workerImage
          command: empty(bootstrapDigest) ? null : ['python', '-c', loadTextContent('bootstrap.py')]
          env: [
            { name: 'PEAKCUT_STORAGE_ACCOUNT', value: account.name }
            { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
            { name: 'PEAKCUT_BOOTSTRAP_DIGEST', value: bootstrapDigest }
          ]
          resources: { cpu: 2, memory: '4Gi' }
        }
      ]
    }
  }
  dependsOn: [registryAccess, workerAccess]
}
