@description('Storage account for the private media pilot.')
param accountName string

@description('Public base runtime image pinned by digest.')
param image string

@description('SHA-256 of the private PeakCutPro source bundle.')
param bootstrapDigest string

param name string = 'peakcutpro-pilot'

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: 'peakcutpro-worker'
}

resource pilot 'Microsoft.ContainerInstance/containerGroups@2023-05-01' = {
  name: name
  location: resourceGroup().location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${identity.id}': {}
    }
  }
  properties: {
    osType: 'Linux'
    restartPolicy: 'Never'
    containers: [
      {
        name: 'worker'
        properties: {
          image: image
          command: ['timeout', '--signal=TERM', '--kill-after=15s', '900s', 'python', '-c', loadTextContent('bootstrap.py')]
          environmentVariables: [
            { name: 'PEAKCUT_STORAGE_ACCOUNT', value: accountName }
            { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
            { name: 'PEAKCUT_BOOTSTRAP_DIGEST', value: bootstrapDigest }
            { name: 'PYTHONUNBUFFERED', value: '1' }
          ]
          resources: { requests: { cpu: 2, memoryInGB: 4 } }
        }
      }
    ]
  }
}
