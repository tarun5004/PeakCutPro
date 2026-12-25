"""Temporary pilot launcher for Azure subscriptions that restrict registry builds."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zipfile import ZipFile


def download_source(target):
    endpoint = os.getenv('IDENTITY_ENDPOINT')
    if endpoint:
        api_version = '2019-08-01'
        headers = {'X-IDENTITY-HEADER': os.environ['IDENTITY_HEADER']}
    else:
        endpoint = 'http://169.254.169.254/metadata/identity/oauth2/token'
        api_version = '2018-02-01'
        headers = {'Metadata': 'true'}
    identity_query = urlencode({'api-version': api_version, 'resource': 'https://storage.azure.com/',
                                'client_id': os.environ['AZURE_CLIENT_ID']})
    token_request = Request(endpoint + '?' + identity_query, headers=headers)
    with urlopen(token_request, timeout=20) as response:
        token = json.load(response)['access_token']
    account = os.environ['PEAKCUT_STORAGE_ACCOUNT']
    digest = os.environ['PEAKCUT_BOOTSTRAP_DIGEST']
    source_url = f'https://{account}.blob.core.windows.net/artifacts/{digest}.zip'
    download = Request(source_url, headers={'Authorization': f'Bearer {token}', 'x-ms-version': '2021-12-02'})
    with urlopen(download, timeout=45) as response:
        content = response.read(10 * 1024**2 + 1)
    if len(content) > 10 * 1024**2 or hashlib.sha256(content).hexdigest() != digest:
        raise RuntimeError('The cloud worker bundle could not be verified.')
    target.write_bytes(content)


def main():
    work = Path('/tmp/peakcut-cloud-runtime')
    work.mkdir(mode=0o755)
    data = Path('/tmp/peakcut-runtime-data')
    data.mkdir(mode=0o755)
    os.chown(data, 10001, 10001)
    os.environ['PEAKCUT_DATA'] = str(data)
    os.environ['PEAKCUT_MODELS'] = '/tmp/peakcut-models'
    os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
    bundle = work / 'source.zip'
    download_source(bundle)
    with ZipFile(bundle) as source:
        source.extractall(work)
    subprocess.run(['apt-get', 'update', '-qq'], check=True, timeout=100)
    subprocess.run(['apt-get', 'install', '-y', '-qq', '--no-install-recommends', 'ffmpeg', 'fonts-noto-core'],
                   check=True, timeout=160)
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-cache-dir', '-q', '-r', 'requirements.txt',
                    '-r', 'requirements-asr.txt', 'azure-identity==1.25.2', 'azure-storage-blob==12.26.0',
                    'azure-storage-queue==12.14.1', 'azure-data-tables==12.7.0'], cwd=work, check=True, timeout=230)
    subprocess.run([sys.executable, '-m', 'studio.speech', 'prepare', '--model', 'tiny', '--revision',
                    'd90ca5fe260221311c53c58e660288d3deb8d356'], cwd=work, check=True, timeout=150)
    for environment in ('PYTHONUNBUFFERED', 'HF_HUB_OFFLINE'):
        os.environ[environment] = '1'
    os.chdir(work)
    os.setgroups([])
    os.setgid(10001)
    os.setuid(10001)
    os.execv(sys.executable, [sys.executable, '-m', 'cloud_worker'])


if __name__ == '__main__':
    main()
