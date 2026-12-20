"""
Tests for installing and starting the game without the official launcher (minecraft_api/launch)
and for finding installed Fabric versions (minecraft_api/fabric.py).
"""
import shutil
import subprocess
import sys

import pytest
import requests

from minecraft_api import fabric
from minecraft_api.launch import install, launch_instance, save_options_file_direct, start
from utils.data_file_helper import AdvancedArgumentsData, SingleInstanceData

from . import fake_file_paths as paths
from .helpers import directory_listing, write_text

ACCOUNT = {'id': 'uuid-1', 'name': 'Steve', 'access_token': 'mc-token'}
FABRIC_1214 = 'fabric-loader-0.16.9-1.21.4'


def add_versions(*names):
    for name in names:
        (paths.VERSIONS_DIRECTORY / name).mkdir()


def make_instance(type='Release', version='1.21.4', **arguments) -> SingleInstanceData:
    return SingleInstanceData(type=type, version=version, advanced_arguments=AdvancedArgumentsData(**arguments))


# ======================================================================================== find_installed_fabric_version
def test_the_newest_loader_is_chosen_by_number():
    add_versions('fabric-loader-0.16.9-1.21.4', 'fabric-loader-0.16.10-1.21.4', 'fabric-loader-0.17.0-1.20.1', '1.21.4')

    assert fabric.find_installed_fabric_version('1.21.4') == 'fabric-loader-0.16.10-1.21.4'


def test_no_matching_fabric_version_gives_none():
    add_versions('1.21.4', 'fabric-loader-0.16.9-1.20.1')

    assert fabric.find_installed_fabric_version('1.21.4') is None


def test_an_installed_fabric_pre_release_is_found():
    add_versions('fabric-loader-0.16.9-26.4-rc-1')

    assert fabric.find_installed_fabric_version('26.4-rc-1') == 'fabric-loader-0.16.9-26.4-rc-1'


# ===================================================================================================== ensure_installed
@pytest.mark.parametrize('instance_type', ['Release', 'Snapshot'])
def test_a_vanilla_version_is_installed_as_is(game_library, fake_internet, instance_type):
    assert install.ensure_installed(instance_type, '1.20.1') == '1.20.1'
    assert game_library.installed == [('1.20.1', str(paths.MINECRAFT_DIRECTORY))]
    fake_internet.assert_no_requests()


def test_latest_means_the_newest_release(game_library):
    assert install.ensure_installed('Release', 'latest') == '1.21.4'


def test_a_failed_install_is_not_treated_as_success(monkeypatch):
    def fail_install(*args, **kwargs):
        raise OSError('offline and files are missing')

    monkeypatch.setattr(install.mll.install, 'install_minecraft_version', fail_install)

    with pytest.raises(OSError, match='offline and files are missing'):
        install.ensure_installed('Release', '1.20.1')


def test_install_progress_callbacks_are_forwarded(monkeypatch):
    statuses = []
    maximums = []
    progress = []

    def install_version(version, directory, callback):
        callback['setStatus']('Downloading libraries')
        callback['setMax'](12)
        callback['setProgress'](7)

    monkeypatch.setattr(install.mll.install, 'install_minecraft_version', install_version)

    assert install.ensure_installed(
        'Release',
        '1.20.1',
        statuses.append,
        maximums.append,
        progress.append,
    ) == '1.20.1'
    assert statuses == ['Downloading libraries']
    assert maximums == [12]
    assert progress == [7]


def test_offline_runtime_download_uses_an_installed_runtime(monkeypatch):
    def fail_runtime_install(*args, **kwargs):
        def install_jvm_runtime(jvm_version):
            raise requests.exceptions.ConnectionError('offline')

        install_jvm_runtime('java-runtime-gamma')

    monkeypatch.setattr(install.mll.install, 'install_minecraft_version', fail_runtime_install)
    monkeypatch.setattr(install.mll.runtime, 'get_executable_path', lambda version, directory: 'java.exe')

    assert install.ensure_installed('Release', '1.20.1') == '1.20.1'


def test_offline_runtime_download_still_fails_without_an_installed_runtime(monkeypatch):
    def fail_runtime_install(*args, **kwargs):
        def install_jvm_runtime(jvm_version):
            raise requests.exceptions.ConnectionError('offline')

        install_jvm_runtime('java-runtime-gamma')

    monkeypatch.setattr(install.mll.install, 'install_minecraft_version', fail_runtime_install)
    monkeypatch.setattr(install.mll.runtime, 'get_executable_path', lambda version, directory: None)

    with pytest.raises(install.UnableToInstallVersion):
        install.ensure_installed('Release', '1.20.1')


def test_offline_non_runtime_download_error_is_not_ignored(monkeypatch):
    def fail_install(*args, **kwargs):
        raise requests.exceptions.ConnectionError('offline')

    monkeypatch.setattr(install.mll.install, 'install_minecraft_version', fail_install)
    monkeypatch.setattr(install.mll.runtime, 'get_executable_path', lambda version, directory: 'java.exe')

    with pytest.raises(install.UnableToInstallVersion):
        install.ensure_installed('Release', '1.20.1')


def test_an_installed_fabric_version_is_reused(game_library, fake_internet):
    add_versions(FABRIC_1214)

    assert install.ensure_installed('Fabric', '1.21.4') == FABRIC_1214
    assert game_library.installed == [(FABRIC_1214, str(paths.MINECRAFT_DIRECTORY))]
    fake_internet.assert_no_requests()


def test_a_missing_fabric_version_is_installed_first(game_library):
    assert install.ensure_installed('Fabric', 'latest') == FABRIC_1214
    assert directory_listing(paths.VERSIONS_DIRECTORY / FABRIC_1214) == [f'{FABRIC_1214}.jar', f'{FABRIC_1214}.json']
    assert game_library.installed == [(FABRIC_1214, str(paths.MINECRAFT_DIRECTORY))]


def test_an_unsupported_fabric_version_installs_nothing(game_library, fake_internet):
    with pytest.raises(fabric.VersionException):
        install.ensure_installed('Fabric', '1.0.0-unknown')
    assert game_library.installed == []


def test_fabric_can_be_installed_on_a_machine_without_a_versions_directory():
    shutil.rmtree(paths.VERSIONS_DIRECTORY)

    assert install.ensure_installed('Fabric', '1.21.4') == FABRIC_1214


# ====================================================================================================== launch_instance
def test_launching_passes_account_directory_and_java_arguments(game_library, subprocesses, monkeypatch):
    monkeypatch.setattr(start, 'PACKEDMC_VERSION', "1.0.3")

    instance = make_instance(start_heap_size=2, max_heap_size=6, other_arguments='-XX:+UseG1GC "-Dname=two words"')

    launch_instance(instance, ACCOUNT)

    [(version, directory, options)] = game_library.commands
    assert (version, directory) == ('1.21.4', str(paths.MINECRAFT_DIRECTORY))
    assert options == {
        'username': 'Steve', 'uuid': 'uuid-1', 'token': 'mc-token',
        'gameDirectory': instance.minecraft_directory,
        'launcherName': 'PackedMC', 'launcherVersion': '1.0.3',
        'jvmArguments': ['-Xms2G', '-Xmx6G', '-XX:+UseG1GC', '-Dname=two words'],
    }
    [call] = subprocesses.calls
    assert call.args == (['java', '1.21.4'],)
    assert call.kwargs['cwd'] == instance.minecraft_directory


def test_offline_account_cannot_join_multiplayer_servers(game_library, subprocesses):
    launch_instance(make_instance(), {'id': 'uuid-1', 'name': 'Steve', 'offline': True})

    options = game_library.commands[0][2]
    assert options['username'] == 'Steve'
    assert options['uuid'] == start._offline_uuid('Steve')
    assert options['token'] == ''
    assert options['disableMultiplayer'] is True
    assert 'access_token' not in options


def test_offline_launch_is_canceled_when_confirmation_is_rejected(game_library, subprocesses):
    confirmations = []

    result = launch_instance(
        make_instance(),
        {'id': 'uuid-1', 'name': 'Steve', 'offline': True},
        confirm_offline_launch_function=lambda: confirmations.append(True) or False,
    )

    assert result == 0
    assert confirmations == [True]
    assert game_library.commands == []
    assert subprocesses.calls == []


def test_launch_passes_installation_callbacks_to_ensure_installed(monkeypatch):
    callbacks = []

    def fake_ensure(instance_type, version, status, maximum, progress):
        callbacks.extend((status, maximum, progress))
        status('Checking files')
        maximum(20)
        progress(5)
        return '1.21.4'

    monkeypatch.setattr(start, 'ensure_installed', fake_ensure)

    statuses = []
    maximums = []
    progress = []
    launch_instance(
        make_instance(),
        ACCOUNT,
        installation_status_function=statuses.append,
        installation_max_progress_function=maximums.append,
        installation_progress_function=progress.append,
    )

    assert len(callbacks) == 3
    assert statuses == ['Checking files']
    assert maximums == [20]
    assert progress == [5]


@pytest.mark.parametrize('platform, flags', [('win32', 0x08000000), ('linux', 0)])
def test_no_console_window_is_opened_on_windows(monkeypatch, subprocesses, platform, flags):
    monkeypatch.setattr(sys, 'platform', platform)
    monkeypatch.setattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000, raising=False)  # Only exists on Windows

    start.launch_instance(make_instance(), ACCOUNT)

    assert subprocesses.calls[0].kwargs['creationflags'] == flags


def test_windows_paths_in_java_arguments_are_kept(game_library):
    launch_instance(make_instance(other_arguments=r'-Djava.io.tmpdir=C:\Temp'), ACCOUNT)

    assert r'-Djava.io.tmpdir=C:\Temp' in game_library.commands[0][2]['jvmArguments']


# ============================================================================================= save_options_file_direct
@pytest.mark.parametrize('use_default, file_name', [(False, 'Survival.txt'), (True, 'Latest Release.txt')])
def test_the_options_of_the_last_played_instance_are_saved(use_default, file_name):
    write_text(paths.MINECRAFT_DIRECTORY / 'options.txt', 'fov:90')
    instance = SingleInstanceData(use_default_options_file=use_default)

    save_options_file_direct('Survival', instance, 'Latest Release')

    assert directory_listing(paths.PACKEDMC_OPTIONS_FILES_DIRECTORY) == [file_name]
    assert (paths.PACKEDMC_OPTIONS_FILES_DIRECTORY / file_name).read_text() == 'fov:90'


def test_a_missing_options_file_only_logs_a_warning(caplog):
    save_options_file_direct('Survival', SingleInstanceData(), 'Latest Release')

    assert directory_listing(paths.PACKEDMC_OPTIONS_FILES_DIRECTORY) == []
    assert 'Options file not found' in caplog.text
