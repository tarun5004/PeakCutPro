param serverName string
@description('Exact outbound IPv4 addresses used by the Container Apps environment.')
@maxLength(128)
param allowedAddresses array

resource server 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' existing = {
  name: serverName
}

resource firewall 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = [for address in allowedAddresses: {
  parent: server
  name: 'aca-${replace(address, '.', '-')}'
  properties: {
    startIpAddress: address
    endIpAddress: address
  }
}]
