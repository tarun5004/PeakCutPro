@description('Name of the PeakCutPro Static Web App.')
@minLength(2)
@maxLength(60)
param siteName string = 'peakcutpro-personal'

@description('Azure region for the Static Web Apps resource. The site is served globally.')
param location string = 'eastasia'

resource frontend 'Microsoft.Web/staticSites@2024-11-01' = {
  name: siteName
  location: location
  tags: {
    application: 'PeakCutPro'
  }
  sku: {
    name: 'Free'
    tier: 'Free'
  }
  properties: {
    stagingEnvironmentPolicy: 'Disabled'
  }
}

output frontendOrigin string = 'https://${frontend.properties.defaultHostname}'
