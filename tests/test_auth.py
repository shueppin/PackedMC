"""
Tests for the Microsoft -> Xbox Live -> XSTS -> Minecraft login (minecraft_api/auth).
"""
import msal
import pytest
import requests

from minecraft_api.auth import AccountNotOwnMinecraft, AuthError, get_account, logout, microsoft, minecraft_services, token_cache
from minecraft_api.auth import account_cache, login
from minecraft_api.auth.config import MICROSOFT_CACHE_FILE, SCOPES

from . import fake_file_paths as paths

XBL_URL = 'https://user.auth.xboxlive.com/user/authenticate'
XSTS_URL = 'https://xsts.auth.xboxlive.com/xsts/authorize'
LOGIN_URL = 'https://api.minecraftservices.com/authentication/login_with_xbox'
PROFILE_URL = 'https://api.minecraftservices.com/minecraft/profile'
CHAIN = [XBL_URL, XSTS_URL, LOGIN_URL, PROFILE_URL]


@pytest.fixture
def services(fake_internet):
    """ All four services answer successfully. """
    fake_internet.add_route(XBL_URL, json={'Token': 'xbl-token'})
    fake_internet.add_route(XSTS_URL, json={'Token': 'xsts-token', 'DisplayClaims': {'xui': [{'uhs': 'hash'}]}})
    fake_internet.add_route(LOGIN_URL, json={'access_token': 'mc-token'})
    fake_internet.add_route(PROFILE_URL, json={'id': 'uuid-1', 'name': 'Steve', 'skins': []})
    return fake_internet


# ============================================================================================================ Microsoft
def test_a_cached_login_is_used_without_the_browser(microsoft_app):
    microsoft_app.accounts = [{'username': 'first'}, {'username': 'second'}]
    microsoft_app.silent_result = {'access_token': 'silent-token'}

    assert microsoft.get_microsoft_token() == 'silent-token'
    assert microsoft_app.calls == [('silent', {'scopes': SCOPES, 'account': {'username': 'first'}})]


@pytest.mark.parametrize('silent_result', [None, {'error': 'invalid_grant'}], ids=['nothing', 'error'])
def test_a_failed_silent_login_opens_the_browser(microsoft_app, silent_result):
    microsoft_app.accounts = [{'username': 'first'}]
    microsoft_app.silent_result = silent_result
    microsoft_app.interactive_result = {'access_token': 'new-token'}

    assert microsoft.get_microsoft_token() == 'new-token'
    assert [name for name, _ in microsoft_app.calls] == ['silent', 'interactive']


def test_without_an_account_the_user_is_asked_to_choose_one(microsoft_app):
    microsoft_app.interactive_result = {'access_token': 'new-token'}

    assert microsoft.get_microsoft_token(timeout=12) == 'new-token'
    assert microsoft_app.calls == [('interactive', {'scopes': SCOPES, 'prompt': 'select_account', 'timeout': 12})]


@pytest.mark.parametrize('error', [
    requests.ConnectionError('offline'),
    ValueError('Unable to get authority configuration because discovery is unavailable'),
])
def test_offline_authority_discovery_raises_auth_network_error(monkeypatch, error):
    monkeypatch.setattr(microsoft, '_app', None)

    def fail_to_create_app(*args, **kwargs):
        raise error

    monkeypatch.setattr(microsoft.msal, 'PublicClientApplication', fail_to_create_app)

    with pytest.raises(microsoft.AuthNetworkError, match='Could not reach Microsoft authentication'):
        microsoft.get_microsoft_token()


@pytest.mark.parametrize('result, message', [
    ({'error': 'access_denied', 'error_description': 'The user said no.'}, 'The user said no.'),
    ({'error': 'access_denied'}, 'access_denied'),
    ({}, 'Microsoft login failed.'),
])
def test_a_failed_browser_login_raises_a_readable_error(microsoft_app, result, message):
    microsoft_app.interactive_result = result

    with pytest.raises(AuthError) as error:
        microsoft.get_microsoft_token()
    assert str(error.value) == message


def test_logout_removes_every_account(microsoft_app):
    microsoft_app.accounts = [{'username': 'first'}, {'username': 'second'}]

    logout()

    assert microsoft_app.accounts == []


# ==================================================================================================== Xbox and Minecraft
def test_get_account_runs_the_whole_chain(microsoft_app, services):
    microsoft_app.interactive_result = {'access_token': 'ms-token'}

    assert get_account() == {'id': 'uuid-1', 'name': 'Steve', 'access_token': 'mc-token'}

    assert [request.url for request in services.requests] == CHAIN
    xbl, xsts, login, profile = services.requests
    assert b'"RpsTicket": "d=ms-token"' in xbl.body
    assert b'"UserTokens": ["xbl-token"]' in xsts.body
    assert b'"identityToken": "XBL3.0 x=hash;xsts-token"' in login.body
    assert profile.header('Authorization') == 'Bearer mc-token'
    assert all(request.timeout == 30 for request in services.requests)


def test_offline_login_uses_the_encrypted_cached_minecraft_account(microsoft_app, services, monkeypatch):
    microsoft_app.interactive_result = {'access_token': 'ms-token'}
    get_account()
    monkeypatch.setattr(account_cache, '_CACHED_ACCOUNT', None)

    services.go_offline()

    assert get_account() == {'id': 'uuid-1', 'name': 'Steve', 'offline': True}
    cached_account = account_cache.get_cached_minecraft_account()
    assert cached_account == {'id': 'uuid-1', 'name': 'Steve', 'offline': True}
    persistence = token_cache.build_encrypted_persistence(str(MICROSOFT_CACHE_FILE.with_name('minecraft_account.bin')))
    assert 'access_token' not in persistence.load()


def test_offline_microsoft_login_uses_the_cached_minecraft_account(monkeypatch):
    account = {'id': 'uuid-1', 'name': 'Steve', 'offline': True}
    monkeypatch.setattr(login, 'get_cached_minecraft_account', lambda: account)

    def offline():
        raise microsoft.AuthNetworkError('Microsoft is offline')

    monkeypatch.setattr(login, 'get_microsoft_token', offline)

    assert get_account() == {'id': 'uuid-1', 'name': 'Steve', 'offline': True}


def test_offline_login_without_a_previously_cached_verified_profile_fails(monkeypatch):
    monkeypatch.setattr(account_cache, '_CACHED_ACCOUNT', None)

    def offline():
        raise microsoft.AuthNetworkError('Microsoft is offline')

    monkeypatch.setattr(login, 'get_microsoft_token', offline)

    with pytest.raises(microsoft.AuthNetworkError, match='Microsoft is offline'):
        get_account()


def test_account_that_does_not_own_minecraft_is_never_cached(microsoft_app, services, monkeypatch):
    microsoft_app.interactive_result = {'access_token': 'ms-token'}
    services.add_route(PROFILE_URL, status=404)
    monkeypatch.setattr(account_cache, '_CACHED_ACCOUNT', None)

    with pytest.raises(AccountNotOwnMinecraft):
        get_account()

    assert account_cache.get_cached_minecraft_account() is None


@pytest.mark.parametrize('url, status, message', [
    (XBL_URL, 400, r'Xbox Live login failed \(400\)'),
    (XSTS_URL, 500, r'Xbox authorization failed \(500\)'),
    (LOGIN_URL, 403, 'rejected the app registration'),
    (LOGIN_URL, 500, r'Minecraft login failed \(500\)'),
    (PROFILE_URL, 500, r'Could not load the Minecraft profile \(500\)'),
])
def test_a_failing_service_stops_the_chain(services, url, status, message):
    services.add_route(url, status=status)

    with pytest.raises(AuthError, match=message):
        minecraft_services.get_minecraft_account('ms-token')
    assert services.urls() == CHAIN[:CHAIN.index(url) + 1]


@pytest.mark.parametrize('code, message', list(minecraft_services._XSTS_ERRORS.items()) + [(123, 'XSTS XErr 123')])
def test_xsts_error_codes_are_explained(services, code, message):
    services.add_route(XSTS_URL, status=401, json={'XErr': code})

    with pytest.raises(AuthError) as error:
        minecraft_services.get_minecraft_account('ms-token')
    assert message in str(error.value)


def test_an_account_without_minecraft_is_recognised(services):
    services.add_route(PROFILE_URL, status=404)

    with pytest.raises(AccountNotOwnMinecraft):
        minecraft_services.get_minecraft_account('ms-token')


@pytest.mark.parametrize('url', CHAIN)
def test_network_errors_become_auth_errors(services, url):
    services.add_route(url, raises=requests.exceptions.ReadTimeout('too slow'))

    with pytest.raises(AuthError, match='too slow'):
        minecraft_services.get_minecraft_account('ms-token')


def test_an_xsts_denial_without_a_body_is_an_auth_error(services):
    services.add_route(XSTS_URL, status=401)

    with pytest.raises(AuthError, match='Xbox authorization was denied'):
        minecraft_services.get_minecraft_account('ms-token')


# =========================================================================================================== token cache
def test_the_token_cache_is_encrypted_on_disk(monkeypatch):
    persistence, cache = object(), object()
    locations = []
    monkeypatch.setattr(token_cache, 'build_encrypted_persistence', lambda location: locations.append(location) or persistence)
    monkeypatch.setattr(token_cache, 'PersistedTokenCache', lambda given: cache if given is persistence else None)

    assert token_cache.build_token_cache() is cache
    assert locations == [str(MICROSOFT_CACHE_FILE)]
    assert MICROSOFT_CACHE_FILE.parent == paths.PACKEDMC_MINECRAFT_DATA_DIRECTORY


def test_without_encryption_tokens_stay_in_memory(monkeypatch, caplog):
    def no_encryption(location):
        raise OSError('no keyring')

    monkeypatch.setattr(token_cache, 'build_encrypted_persistence', no_encryption)

    cache = token_cache.build_token_cache()

    assert type(cache) is msal.SerializableTokenCache
    assert 'no keyring' in caplog.text
    assert not MICROSOFT_CACHE_FILE.exists()  # Never plain text
