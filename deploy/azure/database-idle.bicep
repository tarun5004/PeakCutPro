param environmentId string
param location string
param image string
param registryServer string
param runtimeIdentityId string
param runtimeClientId string
param runtimeStorageAccount string
param databaseResourceId string

resource job 'Microsoft.App/jobs@2025-01-01' = {
  name: 'peakcutpro-database-idle'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${runtimeIdentityId}': {} }
  }
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 450
      replicaRetryLimit: 0
      registries: [{ server: registryServer, identity: runtimeIdentityId }]
      scheduleTriggerConfig: {
        cronExpression: '*/30 * * * *'
        parallelism: 1
        replicaCompletionCount: 1
      }
    }
    template: {
      containers: [
        {
          name: 'idle-check'
          image: image
          command: ['python', '-m', 'azure_runtime', 'park']
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            { name: 'AZURE_CLIENT_ID', value: runtimeClientId }
            { name: 'PEAKCUT_AZURE_STORAGE_ACCOUNT', value: runtimeStorageAccount }
            { name: 'PEAKCUT_AZURE_DB_ID', value: databaseResourceId }
            { name: 'PEAKCUT_AZURE_APP_ID', value: resourceId('Microsoft.App/containerApps', 'peakcutpro-studio') }
          ]
        }
      ]
    }
  }
}
