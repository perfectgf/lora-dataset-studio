"""Plugin changes share LDS authentication and keep the host CSRF guard."""
import pytest

from app.plugins.store import service


@pytest.mark.parametrize('peer', ['127.0.0.1', '192.0.2.8'])
def test_plugin_plan_uses_lds_session_without_a_second_token(app, monkeypatch, peer):
    monkeypatch.setenv('LDS_REQUIRE_LOCAL_TOKEN', '1')
    monkeypatch.setenv('LDS_ACCESS_TOKEN', 'test-lds-session')
    monkeypatch.setenv('LDS_PLUGIN_ADMIN_TOKEN', 'obsolete-plugin-token-' * 3)
    app.config['WTF_CSRF_ENABLED'] = True
    calls = []
    monkeypatch.setattr(service, 'preview_plan',
                        lambda *args, **kwargs: calls.append(args) or {'plan_id': 'fixture'})
    source = {'REMOTE_ADDR': peer}
    headers = {'Host': 'lds.example.test', 'Origin': 'http://lds.example.test',
               'X-Forwarded-For': '192.0.2.8'}
    client = app.test_client()

    # The former plugin credential cannot authenticate to LDS.
    denied = client.get('/api/plugins/store/catalog', environ_overrides=source,
                        headers={**headers, 'X-LDS-Plugin-Admin': 'obsolete-plugin-token-' * 3})
    assert denied.status_code == 403
    headers['X-LDS-Token'] = 'test-lds-session'
    response = client.post('/api/plugins/store/plan', json={'id': 'sample.feature'},
                           environ_overrides=source, headers=headers)
    assert response.status_code == 400  # Correct session, missing CSRF.
    assert calls == []
    token = client.get('/api/csrf-token', environ_overrides=source, headers=headers).json['csrf_token']

    # Subsequent requests use the signed LDS session, including behind a proxy.
    headers.pop('X-LDS-Token')
    headers['X-CSRFToken'] = token
    response = client.post('/api/plugins/store/plan', json={'id': 'sample.feature'},
                           environ_overrides=source, headers=headers)
    assert response.status_code == 200, response.json
    assert response.json['plan_id'] == 'fixture' and len(calls) == 1
