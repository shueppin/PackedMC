import os
import requests
from pathlib import Path

from .minecraft import LATEST_RELEASE
from utils.file_paths import VERSIONS_DIRECTORY


FABRIC_VERSIONS_URL = 'https://meta.fabricmc.net/v2/versions/loader'
JSON_FILE_URL = 'https://meta.fabricmc.net/v2/versions/loader/{minecraft_version}/{fabric_version}/profile/json'
JAR_FILE_URL = 'https://maven.fabricmc.net/net/fabricmc/fabric-loader/{fabric_version}/fabric-loader-{fabric_version}.jar'


class VersionException(Exception):
    def __init__(self, message):
        super().__init__(message)


def get_newest_available_fabric_version() -> str:  # Get the newest stable fabric version
    response = requests.get(FABRIC_VERSIONS_URL)
    for version_json in response.json():
        if version_json['stable']:
            return version_json['version']

    raise VersionException('No newest fabric version found')


def download_json_file(minecraft_version: str, fabric_version: str):
    json_file_url = JSON_FILE_URL.format(minecraft_version=minecraft_version, fabric_version=fabric_version)
    json_response = requests.get(json_file_url)

    if not json_response.ok:
        raise VersionException(f'No Fabric JSON found for Minecraft {minecraft_version}')

    json_file_content = json_response.content

    if str(json_file_content.decode()) == f'no mappings version found for {minecraft_version}':
        raise VersionException(f'No Fabric Version found for Minecraft {minecraft_version}')

    return json_file_content


def download_jar_file(fabric_version: str):
    jar_file_url = JAR_FILE_URL.format(fabric_version=fabric_version)
    jar_response = requests.get(jar_file_url)

    if not jar_response.ok:
        raise VersionException(f'No Fabric JAR found for {fabric_version}')

    jar_file_content = jar_response.content

    if not jar_response:
        raise VersionException(f'No Fabric Version found for "{fabric_version}"')

    return jar_file_content


def install_fabric_version(minecraft_version='', fabric_version='') -> str:
    """ Install the fabric in the version directory and return the full name of the installed version. """
    if not minecraft_version:
        minecraft_version = LATEST_RELEASE

    if not fabric_version:
        fabric_version = get_newest_available_fabric_version()

    # Get the content
    jar_file_content = download_jar_file(fabric_version)
    json_file_content = download_json_file(minecraft_version, fabric_version)

    # Save the content
    full_version_id = f'fabric-loader-{fabric_version}-{minecraft_version}'
    directory_path = VERSIONS_DIRECTORY / full_version_id

    # Ensure the versions directory exists
    os.makedirs(VERSIONS_DIRECTORY, exist_ok=True)

    try:
        os.mkdir(directory_path)
    except FileExistsError:
        pass

    jar_file_path = directory_path / (full_version_id + '.jar')
    json_file_path = directory_path / (full_version_id + '.json')

    try:
        with open(jar_file_path, 'wb') as file:
            file.write(jar_file_content)
    except FileExistsError:
        pass

    try:
        with open(json_file_path, 'wb') as file:
            file.write(json_file_content)
    except FileExistsError:
        pass

    return full_version_id


def _return_fabric_version_keys(name):
    # This returns the fabric version keys, so they can be sorted, and are not compared as strings.
    parts = name.split('-')  # ['fabric', 'loader', '0.16.10', '1.21.4']
    return tuple(int(p) for p in parts[2].split('.') if p.isdigit())


def find_installed_fabric_version(wanted_minecraft_version: str) -> str | None:
    """ Returns the newest installed fabric version for the given minecraft version, or None if not found. """
    if not VERSIONS_DIRECTORY.exists():
        return None

    fabric_names = []
    correct_version_fabric_names = []

    for name in os.listdir(VERSIONS_DIRECTORY):
        if name.startswith("fabric-loader"):
            fabric_names.append(name)

    for fabric_name in fabric_names:
        minecraft_version_parts = fabric_name.split("-")[3:]  # This removes "fabric-loader-{fabric_version}-", leaving only the minecraft version
        minecraft_version = "-".join(minecraft_version_parts)
        if minecraft_version == wanted_minecraft_version:
            correct_version_fabric_names.append(fabric_name)

    if correct_version_fabric_names:
        return max(correct_version_fabric_names, key=_return_fabric_version_keys)

    return None
