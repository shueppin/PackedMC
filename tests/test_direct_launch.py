"""
Tests for pressing play with the direct launch (interface/instance_page.py), through the real MainWindow.
"""
import threading

import pytest
from PyQt6.QtCore import Qt

from interface import instance_page
from minecraft_api.auth import AccountNotOwnMinecraft, AuthError

from . import fake_file_paths as paths
from .helpers import directory_listing, make_data_file_contents, make_instance_dict, make_mod_dict, read_data_file, write_text

ACCOUNT = {'id': 'uuid-1', 'name': 'Steve', 'access_token': 'mc-token'}


@pytest.fixture
def window(make_main_window):
    return make_main_window(make_data_file_contents(
        instances={
            'Latest Release': make_instance_dict(is_default=True),
            'Survival': make_instance_dict(type='Release', version='1.20.1'),
            'Modded': make_instance_dict(type='Fabric', version='1.21.4', mods={'Sodium': ['', '', 0]}),
        },
        mods={'Sodium': make_mod_dict('https://modrinth.com/mod/sodium', loaders=['Fabric'])},
        last_played_instance='Latest Release',
        settings={'launch_minecraft_direct': True, 'last_time_launched_directly': True},
    ))


@pytest.fixture
def pages(window):
    return window.instance_page_class


@pytest.fixture
def logged_in(monkeypatch):
    monkeypatch.setattr(instance_page, 'get_account', lambda: ACCOUNT)


@pytest.fixture
def closing(pages, window, monkeypatch, subprocesses):
    """ Records, for every attempt to close PackedMC, how many programs had been started at that moment (instead of exiting). """
    window.data.settings.close_packedmc = True
    calls = []
    monkeypatch.setattr(pages, '_close_packedmc_if_selected', lambda: calls.append(len(subprocesses.calls)))
    return calls


def test_playing_starts_the_game_without_the_official_launcher(window, pages, logged_in, game_library, subprocesses, running_processes, dialogs):
    running_processes.append('MinecraftLauncher.exe')  # Does not matter for the direct launch
    write_text(paths.MINECRAFT_DIRECTORY / 'options.txt', 'fov:90')

    pages.play_instance('Survival')

    assert subprocesses.commands() == ['java 1.20.1']
    assert game_library.commands[0][2]['username'] == 'Steve'
    assert not paths.MINECRAFT_LAUNCHER_PROFILES_PATH.exists()
    assert (paths.PACKEDMC_OPTIONS_FILES_DIRECTORY / 'Latest Release.txt').read_text() == 'fov:90'
    assert read_data_file()['last_played_instance'] == 'Survival'
    assert read_data_file()['settings']['last_time_launched_directly'] is True
    assert pages.direct_launch_task is None
    assert not dialogs.messages


def test_playing_fabric_installs_the_loader_and_the_mods(pages, logged_in, subprocesses):
    pages.play_instance('Modded')

    assert subprocesses.commands() == ['java fabric-loader-0.16.9-1.21.4']
    assert 'sodium-fabric-0.6.0-1.21.4.jar' in directory_listing(paths.MINECRAFT_DIRECTORY / 'mods')


@pytest.mark.parametrize('error, text', [
    (AccountNotOwnMinecraft('internal'), 'This Microsoft account does not own Minecraft Java Edition.'),
    (AuthError('Xbox said no.'), 'Xbox said no.'),
    (RuntimeError('disk full'), 'Launching failed: disk full'),
])
def test_errors_are_shown_and_play_can_be_pressed_again(pages, monkeypatch, subprocesses, dialogs, caplog, error, text):
    def fail():
        raise error

    monkeypatch.setattr(instance_page, 'get_account', fail)

    pages.play_instance('Survival')

    assert (dialogs.last.kind, dialogs.last.title, dialogs.last.text) == ('warning', 'Could not play', text)
    assert subprocesses.calls == []
    assert pages.direct_launch_task is None
    # Only unexpected errors are logged with their traceback
    assert ('Could not launch the game' in caplog.text) == (not isinstance(error, AuthError))


def test_the_window_is_not_blocked_and_a_second_play_is_refused(pages, monkeypatch, real_threads, qtbot, subprocesses, dialogs):
    login_finished = threading.Event()
    monkeypatch.setattr(instance_page, 'get_account', lambda: login_finished.wait(10) and ACCOUNT)

    try:
        pages.play_instance('Survival')  # Returns although the user has not logged in yet
        pages.play_instance('Survival')

        assert dialogs.last.title == 'Launch in progress'
        assert subprocesses.calls == []
    finally:
        login_finished.set()

    qtbot.waitUntil(lambda: pages.direct_launch_task is None, timeout=5000)
    assert subprocesses.commands() == ['java 1.20.1']


def test_the_game_waits_for_the_mods(pages, logged_in, monkeypatch, subprocesses):
    class UnfinishedModDownload:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            pass

    monkeypatch.setattr(instance_page, 'ModUpdateTask', UnfinishedModDownload)

    pages.play_instance('Modded')

    assert subprocesses.calls == []


def test_packedmc_closes_only_after_a_release_was_started(pages, logged_in, closing):
    pages.play_instance('Survival')

    assert closing == [1]


def test_packedmc_closes_after_a_fabric_instance_was_started(pages, logged_in, closing):
    pages.play_instance('Modded')

    assert closing == [1]


def test_offline_launch_dialog_can_confirm(pages, monkeypatch, real_threads, qtbot, subprocesses):
    offline_account = {'id': 'uuid-1', 'name': 'Steve', 'offline': True}
    monkeypatch.setattr(instance_page, 'get_account', lambda: offline_account)

    pages.play_instance('Survival')

    task = pages.direct_launch_task
    qtbot.waitUntil(task.progress_dialog.isVisible, timeout=5000)
    qtbot.waitUntil(task.progress_dialog.offline_prompt.isVisible, timeout=5000)
    qtbot.mouseClick(task.progress_dialog.launch_offline_button, Qt.MouseButton.LeftButton)

    qtbot.waitUntil(lambda: pages.direct_launch_task is None, timeout=5000)
    assert subprocesses.commands() == ['java 1.20.1']


def test_offline_launch_dialog_can_cancel(pages, monkeypatch, real_threads, qtbot, subprocesses, closing):
    offline_account = {'id': 'uuid-1', 'name': 'Steve', 'offline': True}
    monkeypatch.setattr(instance_page, 'get_account', lambda: offline_account)

    pages.play_instance('Survival')

    task = pages.direct_launch_task
    qtbot.waitUntil(task.progress_dialog.isVisible, timeout=5000)
    qtbot.waitUntil(task.progress_dialog.offline_prompt.isVisible, timeout=5000)
    qtbot.mouseClick(task.progress_dialog.cancel_launch_button, Qt.MouseButton.LeftButton)

    qtbot.waitUntil(lambda: pages.direct_launch_task is None, timeout=5000)
    assert subprocesses.calls == []
    assert closing == []
